"""Instalador unico com autorizacao temporaria e credenciais individuais cifradas."""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
import uuid
import zipfile
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
from fastapi import HTTPException

import database
from agentes import gerar_credencial, normalizar_computador
from autenticacao_dashboard import auditar
from gerenciar_agentes import criar_arquivo_protegido
from preparar_pacote_agente import ARQUIVOS
import software_agentes


def agora():
    return datetime.now(timezone.utc).isoformat()


def caminho(lote):
    if not re.fullmatch('[0-9a-f]{32}', lote):
        raise ValueError('Lote invalido')
    return database.DATA_DIR / 'pacotes/instaladores-unicos' / lote / 'Lanobrasil-Instalador.zip'


def url_servidor():
    config = json.loads((database.BASE_DIR / 'config/server-settings.json').read_text(encoding='utf-8-sig'))['httpAgentes']
    if config.get('urlPublica'):
        valor = urlsplit(config['urlPublica'])
        if (not config['habilitado'] or valor.scheme != 'http' or not valor.hostname
            or valor.hostname in ['localhost','127.0.0.1','0.0.0.0','::','::1']
            or valor.username or valor.password or valor.query or valor.fragment
            or valor.path != '/api/inventarios'):
            raise ValueError('Endereco publico dos agentes invalido')
        if valor.port is not None and not 1 <= valor.port <= 65535:
            raise ValueError('Porta publica invalida')
        return config['urlPublica']
    host = config['host']
    if not config['habilitado'] or host in ['127.0.0.1','localhost','0.0.0.0','::','::1']:
        raise ValueError('Configure primeiro a entrada LAN dos agentes.')
    url = f"http://{host}:{int(config['porta'])}/api/inventarios"
    valor = urlsplit(url)
    if not valor.hostname or valor.username or valor.password:
        raise ValueError('Endereco de agentes invalido')
    return url


def listar():
    with database.conectar() as db:
        return [dict(row) for row in db.execute('''SELECT id,titulo,limite,usados,expira_em,revogado,criado_em,sha256_zip
            FROM lotes_instalacao ORDER BY criado_em DESC''')]


def criar(titulo, limite, horas, usuario):
    if type(limite) is not int or not 1 <= limite <= 200 or type(horas) is not int or not 1 <= horas <= 24:
        raise ValueError('Limite ou validade invalido')
    url = url_servidor()
    identificador = uuid.uuid4().hex
    segredo = secrets.token_urlsafe(32)
    versao = software_agentes.publicar()['versao']
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        for arquivo in ARQUIVOS:
            z.writestr('collector/' + arquivo, (database.BASE_DIR / 'collector' / arquivo).read_bytes())
        z.writestr('instalar.ps1', (database.BASE_DIR / 'collector/instalar-unico.ps1').read_bytes())
        z.writestr('PACOTE.json', json.dumps({'versao': 4, 'versaoCodigo': versao, 'funcao': 'instalador-unico'}))
        z.writestr('config/instalacao-lote.json', json.dumps({'loteId': identificador, 'segredo': segredo, 'servidor': url}))
        z.writestr('LEIA-ME.txt', ('Extraia inteiro. Abra PowerShell COMO ADMINISTRADOR na pasta extraida e execute:\n'
            'powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\instalar.ps1\n\n'
            'O mesmo ZIP pode ser usado nos computadores autorizados neste lote.\n'
            'Cada computador recebe uma credencial propria. Nao exige Python nem dominio.\n'
            'Este ZIP autoriza cadastros temporariamente: compartilhe apenas com os instaladores autorizados.\n'
            'Ao terminar, revogue o lote no dashboard; agentes ja cadastrados continuam ativos.\n'
            f'Limite: {limite} novos computadores. Validade: {horas} horas.\n').encode())
    conteudo = buffer.getvalue()
    if len(conteudo) > 2097152:
        raise ValueError('Instalador excede 2 MB')
    destino = caminho(identificador)
    destino.parent.mkdir(parents=True, exist_ok=False)
    with os.fdopen(criar_arquivo_protegido(destino), 'wb') as f:
        f.write(conteudo)
    with database.conectar() as db:
        db.execute('''INSERT INTO lotes_instalacao(id,chave_hash,titulo,limite,expira_em,criado_em,criado_por,sha256_zip)
            VALUES (?,?,?,?,?,?,?,?)''', (identificador, hashlib.sha256(segredo.encode()).hexdigest(), titulo.strip(), limite,
            int(time.time()) + horas * 3600, agora(), usuario['id'], hashlib.sha256(conteudo).hexdigest()))
        auditar(db, usuario['id'], 'criar_lote_instalacao', identificador)
    return next(item for item in listar() if item['id'] == identificador)


def revogar(identificador, usuario):
    with database.conectar() as db:
        if not db.execute('SELECT 1 FROM lotes_instalacao WHERE id=?', (identificador,)).fetchone():
            raise LookupError()
        db.execute('UPDATE lotes_instalacao SET revogado=1 WHERE id=?', (identificador,))
        auditar(db, usuario['id'], 'revogar_lote_instalacao', identificador)


def baixar(identificador):
    with database.conectar() as db:
        row = db.execute('SELECT * FROM lotes_instalacao WHERE id=?', (identificador,)).fetchone()
        if not row or row['revogado'] or row['expira_em'] <= int(time.time()):
            raise LookupError()
        conteudo = caminho(identificador).read_bytes()
        if hashlib.sha256(conteudo).hexdigest() != row['sha256_zip']:
            raise ValueError('ZIP invalido')
    return {'nome': 'Lanobrasil-Instalador.zip', 'conteudo': base64.b64encode(conteudo).decode()}


def assinatura(chave, mensagem):
    return hmac.new(chave, mensagem.encode('ascii'), hashlib.sha256).hexdigest()


def registrar(lote_id, timestamp, nonce, assinado, corpo):
    for valor, padrao in [(lote_id, '[0-9a-f]{32}'), (timestamp, '[1-9][0-9]{0,11}'),
                          (nonce, '[0-9a-f]{32}'), (assinado, '[0-9a-f]{64}')]:
        if not isinstance(valor, str) or not re.fullmatch(padrao, valor):
            raise HTTPException(status_code=401, detail='Autorizacao de instalacao invalida.')
    if abs(int(time.time()) - int(timestamp)) > 300:
        raise HTTPException(status_code=401, detail='Confira o relogio do computador e tente novamente.')
    with database.conectar() as db:
        lote = db.execute('SELECT * FROM lotes_instalacao WHERE id=?', (lote_id,)).fetchone()
    if not lote:
        raise HTTPException(status_code=401, detail='Autorizacao de instalacao invalida.')
    chave = bytes.fromhex(lote['chave_hash'])
    mensagem = '\n'.join(['LANO-INSTALL-REQUEST-V1','POST','/api/instalacao/registrar',lote_id,timestamp,nonce,hashlib.sha256(corpo).hexdigest()])
    if not secrets.compare_digest(assinatura(chave, mensagem), assinado):
        raise HTTPException(status_code=401, detail='Assinatura de instalacao invalida.')
    try:
        dados = json.loads(corpo)
        if not isinstance(dados, dict) or set(dados) != {'id','computador','modulo','expoente'}:
            raise ValueError()
        nome = normalizar_computador(dados['computador'])
        if not isinstance(dados['id'], str) or not re.fullmatch('[0-9a-f]{32}', dados['id']):
            raise ValueError()
        if not isinstance(dados['modulo'], str) or len(dados['modulo']) != 512 or dados['expoente'] != 'AQAB':
            raise ValueError()
        modulo = base64.b64decode(dados['modulo'], validate=True)
        n = int.from_bytes(modulo, 'big')
        if len(modulo) != 384 or n.bit_length() != 3072:
            raise ValueError()
        publica = rsa.RSAPublicNumbers(65537, n).public_key()
        fingerprint = hashlib.sha256(modulo).hexdigest()
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise HTTPException(status_code=422, detail='Pedido de cadastro invalido.')
    with database.conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        lote = db.execute('SELECT * FROM lotes_instalacao WHERE id=?', (lote_id,)).fetchone()
        if lote['revogado'] or lote['expira_em'] <= int(time.time()):
            raise HTTPException(status_code=403, detail='Lote expirado ou revogado. Gere outro instalador no TI.')
        db.execute('DELETE FROM nonces_instalacao WHERE expira_em<?', (int(time.time()),))
        try:
            db.execute('INSERT INTO nonces_instalacao VALUES (?,?,?)', (lote_id, nonce, int(timestamp) + 300))
        except database.sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail='Pedido repetido.')
        anterior = db.execute('SELECT * FROM cadastros_instalacao WHERE id=?', (dados['id'],)).fetchone()
        if anterior:
            ativo = db.execute('SELECT 1 FROM agentes WHERE id=? AND computador=? AND revogado_em IS NULL', (anterior['agente_id'], nome)).fetchone()
            if not ativo or anterior['computador'] != nome or anterior['chave_publica_hash'] != fingerprint:
                raise HTTPException(status_code=409, detail='Cadastro anterior nao corresponde a esta instalacao.')
            cifrada = anterior['credencial_cifrada']
        else:
            if db.execute('SELECT 1 FROM agentes WHERE computador=?', (nome,)).fetchone():
                raise HTTPException(status_code=409, detail='Nome ja cadastrado. Use a credencial existente ou solicite recuperacao ao TI; nada foi substituido.')
            if lote['usados'] >= lote['limite']:
                raise HTTPException(status_code=403, detail='Limite de computadores do lote atingido.')
            credencial = gerar_credencial(nome)
            cifrada = base64.b64encode(publica.encrypt(json.dumps(credencial, separators=(',', ':')).encode('ascii'),
                padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))).decode()
            db.execute('INSERT INTO agentes VALUES (?,?,?,?,?,NULL)', (credencial['agenteId'], nome,
                hashlib.sha256(credencial['chave'].encode()).hexdigest(), agora(), agora()))
            db.execute('INSERT INTO cadastros_instalacao VALUES (?,?,?,?,?,?,?)',
                (dados['id'], nome, lote_id, credencial['agenteId'], fingerprint, cifrada, agora()))
            db.execute('UPDATE lotes_instalacao SET usados=usados+1 WHERE id=?', (lote_id,))
            auditar(db, lote['criado_por'], 'cadastrar_agente_por_lote', nome)
    resposta = json.dumps({'computador': nome, 'credencialCifrada': cifrada}, separators=(',', ':')).encode('ascii')
    mac = assinatura(chave, '\n'.join(['LANO-INSTALL-RESPONSE-V1',assinado,nonce,'201',hashlib.sha256(resposta).hexdigest()]))
    return resposta, mac
