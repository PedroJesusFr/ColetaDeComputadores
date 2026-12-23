import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_comparacao as suporte
import suporte_login
import apelidos
import database
import http_agentes
import usuarios
import agentes


class ApelidosTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(); self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        for campo, valor in [('DATA_DIR', self.pasta), ('DB_PATH', self.pasta / 'teste.db')]:
            ajuste = patch.object(database, campo, valor); ajuste.start(); self.addCleanup(ajuste.stop)
        database.iniciar_banco()
        self.inventario = suporte.inventario()
        database.salvar_inventario(self.inventario)
        suporte_login.configurar(self, self.pasta)
        self.ui = [(b'host', b'127.0.0.1:8000'), (b'x-inventory-ui', b'1')]
        self.headers = suporte_login.login(self.ui)
        self.path = '/api/computadores/TI/apelido'

    def api(self, path, metodo='GET', dados=None, headers=None, **kwargs):
        h = list(self.headers if headers is None else headers)
        if dados is not None: h.append((b'content-type', b'application/json'))
        return asyncio.run(suporte.requisitar(path, metodo, dados=dados, headers=h, **kwargs))

    def test_salva_persiste_e_nao_altera_inventario_ou_identidade(self):
        self.assertEqual(self.api('/api/apelidos')[1]['apelidos'], [])
        status, salvo = self.api(self.path, 'POST', {'apelido': '  Recepção — João  ', 'versao': 0})
        self.assertEqual(status, 200); self.assertEqual(salvo['apelido'], 'Recepção — João')
        self.assertEqual(salvo['computador'], 'TI')
        self.assertEqual(database.obter_computador('TI'), self.inventario)
        self.assertEqual(len(database.listar_historico('TI')), 1)
        database.salvar_inventario(self.inventario)
        database.iniciar_banco()
        self.assertEqual(self.api('/api/apelidos')[1]['apelidos'], [salvo])
        agentes.registrar_credencial(agentes.gerar_credencial('TI'))
        status, pedido = self.api('/api/computadores/TI/atualizacao', 'POST')
        self.assertEqual(status, 202); self.assertEqual(pedido['computador'], 'TI')
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT nome FROM computadores').fetchone()[0], 'TI')
            evento = db.execute("SELECT acao,alvo,usuario_id FROM auditoria_dashboard WHERE acao='alterar_apelido'").fetchone()
            self.assertEqual(evento['alvo'], 'TI'); self.assertTrue(evento['usuario_id'])

    def test_edita_remove_sem_perder_versao_e_evitar_sobrescrita(self):
        _, inicial = self.api(self.path, 'POST', {'apelido': 'Financeiro', 'versao': 0})
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'Outra aba', 'versao': 0})[0], 409)
        _, removido = self.api(self.path, 'POST', {'apelido': '', 'versao': inicial['versao']})
        self.assertEqual(removido['apelido'], ''); self.assertEqual(removido['versao'], 2)
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'Antigo', 'versao': 0})[0], 409)
        self.assertEqual(self.api(self.path, 'POST', {'apelido': '', 'versao': 2})[1]['versao'], 2)

    def test_autorizacao_jwt_csrf_e_perfis(self):
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'A', 'versao': 0}, headers=self.ui)[0], 401)
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'A', 'versao': 0}, headers=self.headers[:-1])[0], 403)
        usuarios.criar('leitor', suporte_login.SENHA, 'consulta')
        h = suporte_login.login(self.ui, 'leitor')
        self.assertEqual(self.api('/api/apelidos', headers=h)[0], 200)
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'A', 'versao': 0}, headers=h)[0], 403)
        usuarios.criar('operador', suporte_login.SENHA, 'operador')
        h = suporte_login.login(self.ui, 'operador')
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'A', 'versao': 0}, headers=h)[0], 200)

    def test_validacao_de_conteudo_versao_e_nome_real(self):
        for registro in [{'apelido': 'x' * 81, 'versao': 0}, {'apelido': 'a\nb', 'versao': 0},
                         {'apelido': 'a\u200bb', 'versao': 0}, {'apelido': True, 'versao': 0},
                         {'apelido': 'A', 'versao': True}, {'apelido': 'A', 'versao': -1},
                         {'apelido': 'A', 'versao': '0'}, {'apelido': 'A', 'versao': 0, 'nome': 'NOVO'}]:
            self.assertEqual(self.api(self.path, 'POST', registro)[0], 422)
        self.assertEqual(self.api('/api/computadores/INEXISTENTE/apelido', 'POST', {'apelido': 'A', 'versao': 0})[0], 404)
        self.assertEqual(apelidos.listar(), [])

    def test_computador_do_ad_sem_coleta_pode_ter_apelido(self):
        (self.pasta / 'computadores-ad.json').write_text(json.dumps({'computadores': [{'nome': 'NOTE-01'}]}), encoding='utf-8')
        status, salvo = self.api('/api/computadores/note-01/apelido', 'POST', {'apelido': 'Notebook de vendas', 'versao': 0})
        self.assertEqual(status, 200); self.assertEqual(salvo['computador'], 'NOTE-01')
        self.assertIsNone(database.obter_computador('NOTE-01'))

    def test_apelidos_iguais_nao_misturam_computadores(self):
        (self.pasta / 'computadores-ad.json').write_text(json.dumps({'computadores': [{'nome': 'OUTRO'}]}), encoding='utf-8')
        self.api(self.path, 'POST', {'apelido': 'Financeiro', 'versao': 0})
        self.api('/api/computadores/OUTRO/apelido', 'POST', {'apelido': 'Financeiro', 'versao': 0})
        self.assertEqual({r['computador'] for r in apelidos.listar()}, {'TI', 'OUTRO'})

    def test_concorrencia_e_nao_exposicao_na_lan(self):
        def salvar(_):
            return self.api(self.path, 'POST', {'apelido': 'Sala TI', 'versao': 0})[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(salvar, range(2))), [200, 409])
        self.assertEqual(self.api('/api/apelidos', app=http_agentes.app)[0], 404)
        self.assertEqual(self.api(self.path, 'POST', {'apelido': 'A', 'versao': 1}, app=http_agentes.app)[0], 404)
