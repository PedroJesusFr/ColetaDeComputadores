"""Credenciais inteiramente ficticias, apenas em bancos e arquivos temporarios."""
import asyncio
import json
from unittest.mock import patch

import test_comparacao as suporte
import autenticacao_dashboard as auth
import usuarios

SENHA = 'Apenas-para-testes-123!'


def configurar(teste, pasta, criar=True):
    caminho = pasta / 'jwt-test.key'
    caminho.write_bytes(b'chave-exclusiva-de-testes-nunca-usada-em-producao-' * 2)
    ajuste = patch.object(auth, 'CHAVE_PATH', caminho)
    ajuste.start(); teste.addCleanup(ajuste.stop)
    if criar:
        usuarios.criar('admin-test', SENHA, 'administrador')


def login(headers, nome='admin-test', senha=SENHA):
    status, corpo, recebidos = asyncio.run(suporte.requisitar('/api/auth/entrar', 'POST',
        dados={'usuario': nome, 'senha': senha}, headers=headers + [(b'content-type', b'application/json')], incluir_headers=True))
    if status != 200:
        raise AssertionError(f'Login de teste falhou com HTTP {status}')
    return headers + [(b'cookie', recebidos[b'set-cookie'].split(b';')[0]), (b'x-csrf-token', json.loads(corpo)['csrf'].encode())]
