import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import jwt
import test_comparacao as suporte
import suporte_login
import autenticacao_dashboard as auth
import database
import gerenciar_usuarios
import http_agentes
import usuarios
import agentes


class AutenticacaoTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(); self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        for campo, valor in [('DATA_DIR', self.pasta), ('DB_PATH', self.pasta / 'teste.db')]:
            ajuste = patch.object(database, campo, valor); ajuste.start(); self.addCleanup(ajuste.stop)
        database.iniciar_banco(); database.salvar_inventario(suporte.inventario())
        agentes.registrar_credencial(agentes.gerar_credencial('TI'))
        suporte_login.configurar(self, self.pasta, criar=False)
        usuarios.criar('admin-test', suporte_login.SENHA, 'administrador')
        self.headers = [(b'host', b'127.0.0.1:8000'), (b'x-inventory-ui', b'1')]

    def api(self, path, method='GET', dados=None, headers=None, **kwargs):
        h = list(self.headers if headers is None else headers)
        if dados is not None: h.append((b'content-type', b'application/json'))
        return asyncio.run(suporte.requisitar(path, method, dados=dados, headers=h, **kwargs))

    def login(self, nome='admin-test'):
        return suporte_login.login(self.headers, nome)

    def substituir_token(self, headers, token):
        return [(nome, valor) for nome, valor in headers if nome != b'cookie'] + [(b'cookie', (auth.COOKIE + '=' + token).encode())]

    def claims(self, headers):
        token = dict(headers)[b'cookie'].split(b'=', 1)[1].decode()
        return jwt.decode(token, auth.chave(), algorithms=['HS256'], issuer=auth.EMISSOR, audience=auth.AUDIENCIA)

    def test_sessao_nao_e_mais_criada_sem_login_e_cookie_antigo_nao_autoriza(self):
        self.assertEqual(self.api('/api/gerenciamento/sessao')[0], 401)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST')[0], 401)
        h = self.headers + [(b'cookie', b'lano_inventory_ui=sessao-antiga'), (b'x-csrf-token', b'qualquer')]
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)[0], 401)
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM solicitacoes_coleta').fetchone()[0], 0)

    def test_login_cookie_httponly_e_jwt_nao_exposto_no_json(self):
        status, corpo, recebidos = self.api('/api/auth/entrar', 'POST', {'usuario': 'admin-test', 'senha': suporte_login.SENHA}, incluir_headers=True)
        self.assertEqual(status, 200)
        self.assertIn(b'HttpOnly', recebidos[b'set-cookie']); self.assertIn(b'SameSite=strict', recebidos[b'set-cookie'])
        self.assertIn(b'Max-Age=900', recebidos[b'set-cookie']); self.assertIn(b'no-store', recebidos[b'cache-control'])
        dados = json.loads(corpo)
        self.assertEqual(dados['usuario']['perfil'], 'administrador')
        self.assertNotIn('token', dados); self.assertNotIn('senha', dados['usuario'])
        self.assertNotIn('senha_hash', dados['usuario'])

    def test_consulta_nao_pode_coletar_nem_editar_ou_atualizar_agente(self):
        usuarios.criar('leitor', suporte_login.SENHA, 'consulta')
        h = self.login('leitor')
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', headers=h)[0], 200)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)[0], 403)
        self.assertEqual(self.api('/api/computadores/TI/limpezas', 'POST', {'data_limpeza': '2026-01-01', 'versao': 0}, headers=h)[0], 403)
        self.assertEqual(self.api('/api/gerenciamento/agentes/publicar', 'POST', headers=h)[0], 403)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao-agente', 'POST', {'versao': 4}, headers=h)[0], 403)

    def test_operador_coleta_e_auditoria_guarda_solicitante(self):
        id_operador = usuarios.criar('operador', suporte_login.SENHA, 'operador')
        h = self.login('operador')
        status, pedido = self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)
        self.assertEqual(status, 202)
        self.assertEqual(self.api('/api/gerenciamento/agentes/publicar', 'POST', headers=h)[0], 403)
        with database.conectar() as db:
            evento = db.execute("SELECT * FROM auditoria_dashboard WHERE acao='solicitar_coleta'").fetchone()
            self.assertEqual(evento['usuario_id'], id_operador); self.assertEqual(evento['alvo'], pedido['id'])

    def test_token_adulterado_none_algoritmo_errado_ou_claims_errados_sao_rejeitados(self):
        h = self.login(); claims = self.claims(h)
        tokens = [jwt.encode(claims, '', algorithm='none'), jwt.encode(claims, auth.chave(), algorithm='HS512'),
            jwt.encode({k: v for k, v in claims.items() if k != 'exp'}, auth.chave(), algorithm='HS256'),
            jwt.encode({**claims, 'iss': 'outro'}, auth.chave(), algorithm='HS256'),
            jwt.encode({**claims, 'aud': 'outro'}, auth.chave(), algorithm='HS256'),
            jwt.encode({**claims, 'ver': claims['ver'] + 1}, auth.chave(), algorithm='HS256'),
            jwt.encode({**claims, 'exp': int(time.time()) - 1, 'iat': int(time.time()) - 1000, 'nbf': int(time.time()) - 1000}, auth.chave(), algorithm='HS256')]
        for token in tokens:
            self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=self.substituir_token(h, token))[0], 401)

    def test_csrf_cookie_duplicado_e_origem_externa_sao_bloqueados(self):
        h = self.login()
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h[:-1])[0], 403)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h + [(b'origin', b'https://site.test')])[0], 403)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h + [next(x for x in h if x[0] == b'cookie')])[0], 401)
        self.assertEqual(self.api('/api/auth/entrar', 'POST', {'usuario': 'admin-test','senha': suporte_login.SENHA}, headers=self.headers, client='192.168.0.50')[0], 403)

    def test_logout_revoga_token_mesmo_copiado_e_nao_revoga_outra_sessao(self):
        h = self.login(); outra = self.login()
        self.assertEqual(self.api('/api/auth/sair', 'POST', headers=h)[0], 200)
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)[0], 401)
        self.assertEqual(self.api('/api/gerenciamento/sessao', headers=outra)[0], 200)

    def test_mudanca_de_perfil_bloqueio_e_senha_revogam_sessoes(self):
        usuarios.criar('operador', suporte_login.SENHA, 'operador')
        for alteracao in [{'perfil': 'consulta'}, {'senha': 'Nova-senha-de-testes-321!'}, {'ativo': False}]:
            usuarios.alterar('operador', ativo=True, senha=suporte_login.SENHA, perfil='operador')
            h = self.login('operador')
            usuarios.alterar('operador', **alteracao)
            self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)[0], 401)

    def test_tentativas_invalidas_limitadas_e_resposta_generica(self):
        for _ in range(5):
            status, dados = self.api('/api/auth/entrar', 'POST', {'usuario': 'nao-existe','senha': 'senha incorreta'})
            self.assertEqual(status, 401); self.assertEqual(dados['detail'], 'Usuario ou senha incorretos.')
        self.assertEqual(self.api('/api/auth/entrar', 'POST', {'usuario': 'nao-existe','senha': 'senha incorreta'})[0], 429)
        self.assertEqual(self.api('/api/auth/entrar', 'POST', {'usuario': 'admin-test','senha': 'senha incorreta'})[1]['detail'], dados['detail'])

    def test_hashes_argon2_e_ultimo_administrador_preservado(self):
        with database.conectar() as db:
            senha = db.execute("SELECT senha_hash FROM usuarios_dashboard WHERE nome='admin-test'").fetchone()[0]
        self.assertTrue(senha.startswith('$argon2id$')); self.assertNotEqual(senha, suporte_login.SENHA)
        with self.assertRaises(ValueError): usuarios.alterar('admin-test', ativo=False)
        with self.assertRaises(ValueError): usuarios.alterar('admin-test', perfil='consulta')

    def test_rotacao_da_chave_jwt_revoga_tokens_sem_usar_chave_do_agente(self):
        h = self.login()
        Path(auth.CHAVE_PATH).write_bytes(b'outra-chave-de-testes-aleatoria-mais-de-32-bytes')
        self.assertEqual(self.api('/api/computadores/TI/atualizacao', 'POST', headers=h)[0], 401)
        self.assertEqual(self.api('/api/gerenciamento/sessao', headers=self.login())[0], 200)

    def test_endpoints_humanos_nao_expostos_no_listener_dos_agentes(self):
        for path in ['/api/auth/entrar','/api/auth/sair','/api/gerenciamento/sessao','/api/computadores/TI/atualizacao']:
            self.assertEqual(self.api(path, 'POST' if path != '/api/gerenciamento/sessao' else 'GET', app=http_agentes.app)[0], 404)

    def test_primeiro_acesso_protegido_sem_senha_padrao_e_sem_sobrescrita(self):
        with database.conectar() as db: db.execute('DELETE FROM usuarios_dashboard')
        saida = self.pasta / 'primeiro-acesso.json'
        gerenciar_usuarios.inicializar(saida)
        conteudo = saida.read_bytes()
        dados = json.loads(conteudo)
        self.assertEqual(dados['usuario'], 'admin'); self.assertGreaterEqual(len(dados['senha']), 24)
        self.assertEqual(self.api('/api/auth/entrar', 'POST', {'usuario': 'admin', 'senha': dados['senha']})[0], 200)
        with self.assertRaises(ValueError): gerenciar_usuarios.inicializar(saida)
        self.assertEqual(saida.read_bytes(), conteudo)

    def test_validacao_de_login_nao_devolve_senha_no_erro(self):
        senha = 'segredo-nao-deve-ser-ecoado-' * 10
        status, dados = self.api('/api/auth/entrar', 'POST', {'usuario': 'admin-test', 'senha': senha})
        self.assertEqual(status, 422)
        self.assertNotIn(senha, json.dumps(dados))
        self.assertNotIn('input', dados)
