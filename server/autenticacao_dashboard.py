"""JWT de curta duracao em cookie, revogacao persistente e permissoes no banco."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from pathlib import Path
from datetime import datetime, timezone

from fastapi import HTTPException, Request
import jwt
from pwdlib.exceptions import UnknownHashError

import database
import usuarios

CHAVE_PATH = database.BASE_DIR / 'config/auth-jwt.key'
INSTANCIA = os.environ.get('LANO_INSTANCE_ID', '')
if INSTANCIA and not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,47}', INSTANCIA):
    raise RuntimeError('Identificador de instancia invalido')
COOKIE = 'lano_dashboard_jwt' if not INSTANCIA else 'inventory_' + INSTANCIA.replace('-', '_')
EMISSOR = 'lanobrasil-inventory'
AUDIENCIA = 'lanobrasil-dashboard'
DURACAO = 15 * 60
TRAVA_LOGIN = threading.Lock()
HASH_FICTICIO = usuarios.SENHAS.hash(secrets.token_urlsafe(24))


def chave():
    try:
        valor = Path(CHAVE_PATH).read_bytes().strip()
    except OSError:
        raise HTTPException(status_code=503, detail='O administrador precisa inicializar o acesso ao dashboard.')
    if len(valor) < 32:
        raise HTTPException(status_code=503, detail='Chave de autenticacao indisponivel.')
    return valor


def hash_id(valor):
    return hashlib.sha256(valor.encode()).hexdigest()


def csrf(jti):
    return hmac.new(chave(), ('csrf-dashboard-v1:' + jti).encode(), hashlib.sha256).hexdigest()


def auditar(db, usuario_id, acao, alvo=None):
    db.execute('INSERT INTO auditoria_dashboard(usuario_id,acao,alvo,registrado_em) VALUES (?,?,?,?)',
               (usuario_id, acao, alvo, datetime.now(timezone.utc).isoformat()))


def entrar(nome, senha):
    # Uma unica instancia de servidor limita tentativas concorrentes sem gravar senhas.
    with TRAVA_LOGIN:
        nome = usuarios.nome_valido(nome)
        agora = int(time.time())
        chaves = [hash_id('global-local'), hash_id('usuario:' + nome)]
        with database.conectar() as db:
            db.execute('DELETE FROM limites_login WHERE inicio<?', (agora - 300,))
            for identificador, limite in zip(chaves, [30, 5]):
                tentativa = db.execute('SELECT falhas FROM limites_login WHERE chave=?', (identificador,)).fetchone()
                if tentativa and tentativa['falhas'] >= limite:
                    raise HTTPException(status_code=429, detail='Muitas tentativas. Aguarde cinco minutos.', headers={'Retry-After': '300'})
            usuario = db.execute('SELECT * FROM usuarios_dashboard WHERE nome=?', (nome,)).fetchone()
        try:
            correta = usuarios.SENHAS.verify(senha, usuario['senha_hash'] if usuario else HASH_FICTICIO)
        except (ValueError, UnknownHashError):
            correta = False
        if not correta or not usuario or not usuario['ativo']:
            with database.conectar() as db:
                for identificador in chaves:
                    db.execute('''INSERT INTO limites_login VALUES (?,1,?) ON CONFLICT(chave)
                        DO UPDATE SET falhas=falhas+1''', (identificador, agora))
                auditar(db, None, 'login_recusado')
            raise HTTPException(status_code=401, detail='Usuario ou senha incorretos.')
        jti = secrets.token_urlsafe(32)
        claims = {'sub': usuario['id'], 'jti': jti, 'ver': usuario['versao'], 'iat': agora,
                  'nbf': agora, 'exp': agora + DURACAO, 'iss': EMISSOR, 'aud': AUDIENCIA}
        token = jwt.encode(claims, chave(), algorithm='HS256')
        with database.conectar() as db:
            db.execute('BEGIN IMMEDIATE')
            atual = db.execute('SELECT * FROM usuarios_dashboard WHERE id=?', (usuario['id'],)).fetchone()
            if not atual or not atual['ativo'] or atual['versao'] != usuario['versao']:
                raise HTTPException(status_code=401, detail='Usuario ou senha incorretos.')
            db.execute('DELETE FROM sessoes_dashboard WHERE expira_em<?', (agora,))
            db.execute('INSERT INTO sessoes_dashboard(id_hash,usuario_id,expira_em) VALUES (?,?,?)',
                       (hash_id(jti), usuario['id'], claims['exp']))
            db.execute('DELETE FROM limites_login WHERE chave=?', (chaves[1],))
            auditar(db, usuario['id'], 'login')
        return token, claims, usuarios.publico(usuario)


def autenticar(request: Request, *, conferir_csrf=True):
    tokens = request.headers.getlist('cookie')
    if sum(c.count(COOKIE + '=') for c in tokens) != 1:
        raise HTTPException(status_code=401, detail='Entre com sua conta para continuar.')
    token = request.cookies.get(COOKIE, '')
    if len(token) > 4096:
        raise HTTPException(status_code=401, detail='Sessao invalida ou expirada.')
    try:
        cabecalho = jwt.get_unverified_header(token)
        if set(cabecalho) != {'alg', 'typ'} or cabecalho != {'alg': 'HS256', 'typ': 'JWT'}:
            raise jwt.InvalidTokenError()
        claims = jwt.decode(token, chave(), algorithms=['HS256'], issuer=EMISSOR, audience=AUDIENCIA,
            options={'require': ['sub','jti','ver','iat','nbf','exp','iss','aud'], 'strict_aud': True})
        if (any(type(claims[c]) is not int for c in ['ver','iat','nbf','exp']) or
            not 0 < claims['exp'] - claims['iat'] <= DURACAO or claims['nbf'] != claims['iat'] or
            not isinstance(claims['jti'], str) or not 32 <= len(claims['jti']) <= 128):
            raise jwt.InvalidTokenError()
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail='Sessao invalida ou expirada.')
    with database.conectar() as db:
        usuario = db.execute('''SELECT u.* FROM usuarios_dashboard u JOIN sessoes_dashboard s ON s.usuario_id=u.id
            WHERE s.id_hash=? AND s.revogada=0 AND s.expira_em=? AND u.id=? AND u.ativo=1 AND u.versao=?''',
            (hash_id(claims['jti']), claims['exp'], claims['sub'], claims['ver'])).fetchone()
    if not usuario:
        raise HTTPException(status_code=401, detail='Sessao revogada. Entre novamente.')
    if conferir_csrf:
        recebido = request.headers.get('x-csrf-token', '')
        if len(request.headers.getlist('x-csrf-token')) != 1 or not secrets.compare_digest(recebido.encode(), csrf(claims['jti']).encode()):
            raise HTTPException(status_code=403, detail='Confirmacao da sessao invalida. Entre novamente.', headers={'X-Auth-Reason': 'csrf'})
    return usuarios.publico(usuario), claims


def autorizar(request, permissao=None):
    usuario, claims = autenticar(request)
    if permissao and permissao not in usuario['permissoes']:
        raise HTTPException(status_code=403, detail='Sua conta nao tem permissao para esta acao.')
    return usuario, claims


def sair(usuario, claims):
    with database.conectar() as db:
        db.execute('UPDATE sessoes_dashboard SET revogada=1 WHERE id_hash=?', (hash_id(claims['jti']),))
        auditar(db, usuario['id'], 'logout')
