"""Contas locais do dashboard; administracao por CLI no servidor TI."""
from datetime import datetime, timezone
import re
import uuid

from pwdlib import PasswordHash

from database import conectar

SENHAS = PasswordHash.recommended()
PERMISSOES = {
    'consulta': [],
    'operador': ['coletar', 'editar_limpeza', 'editar_apelido'],
    'administrador': ['coletar', 'editar_limpeza', 'editar_apelido', 'administrar_agentes'],
}


def nome_valido(nome):
    if not isinstance(nome, str):
        raise ValueError('Usuario invalido')
    nome = nome.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{1,63}', nome):
        raise ValueError('Use de 2 a 64 caracteres: letras sem acento, numeros, ponto, _ ou -')
    return nome


def senha_valida(senha):
    if not isinstance(senha, str) or not 12 <= len(senha) <= 128:
        raise ValueError('A senha precisa ter de 12 a 128 caracteres')


def criar(nome, senha, perfil):
    nome = nome_valido(nome)
    senha_valida(senha)
    if perfil not in PERMISSOES:
        raise ValueError('Perfil invalido')
    senha_hash = SENHAS.hash(senha)
    with conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM usuarios_dashboard WHERE nome=?', (nome,)).fetchone():
            raise ValueError('Usuario ja cadastrado')
        identificador = uuid.uuid4().hex
        db.execute('INSERT INTO usuarios_dashboard(id,nome,senha_hash,perfil,criado_em) VALUES (?,?,?,?,?)',
                   (identificador, nome, senha_hash, perfil, datetime.now(timezone.utc).isoformat()))
    return identificador


def alterar(nome, *, senha=None, perfil=None, ativo=None):
    nome = nome_valido(nome)
    if senha is not None:
        senha_valida(senha)
        senha_hash = SENHAS.hash(senha)
    if perfil is not None and perfil not in PERMISSOES:
        raise ValueError('Perfil invalido')
    with conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        usuario = db.execute('SELECT * FROM usuarios_dashboard WHERE nome=?', (nome,)).fetchone()
        if not usuario:
            raise ValueError('Usuario nao cadastrado')
        novo_perfil = perfil if perfil is not None else usuario['perfil']
        novo_ativo = int(ativo) if ativo is not None else usuario['ativo']
        if usuario['perfil'] == 'administrador' and usuario['ativo'] and (novo_perfil != 'administrador' or not novo_ativo):
            quantidade = db.execute("SELECT COUNT(*) FROM usuarios_dashboard WHERE ativo=1 AND perfil='administrador'").fetchone()[0]
            if quantidade <= 1:
                raise ValueError('Nao e permitido remover o ultimo administrador ativo')
        db.execute('UPDATE usuarios_dashboard SET senha_hash=?,perfil=?,ativo=?,versao=versao+1 WHERE id=?',
            (senha_hash if senha is not None else usuario['senha_hash'], novo_perfil, novo_ativo, usuario['id']))
        db.execute('UPDATE sessoes_dashboard SET revogada=1 WHERE usuario_id=?', (usuario['id'],))


def publico(usuario):
    return {'id': usuario['id'], 'nome': usuario['nome'], 'perfil': usuario['perfil'],
            'permissoes': PERMISSOES[usuario['perfil']]}
