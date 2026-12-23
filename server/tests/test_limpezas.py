import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_comparacao as suporte
import database
import gerenciamento
import http_agentes
import limpezas
import suporte_login


class LimpezasTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        for campo, valor in [('DATA_DIR', self.pasta), ('DB_PATH', self.pasta / 'teste.db')]:
            ajuste = patch.object(database, campo, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)
        database.iniciar_banco()
        self.inventario = suporte.inventario()
        database.salvar_inventario(self.inventario)
        suporte_login.configurar(self, self.pasta)
        self.headers = [(b'host', b'127.0.0.1:8000'), (b'x-inventory-ui', b'1')]
        self.headers = suporte_login.login(self.headers)
        self.path = '/api/computadores/TI/limpezas'

    def api(self, path, metodo='GET', dados=None, headers=None, **kwargs):
        cabecalhos = list(self.headers if headers is None else headers)
        if dados is not None:
            cabecalhos.append((b'content-type', b'application/json'))
        return asyncio.run(suporte.requisitar(path, metodo, dados=dados, headers=cabecalhos, **kwargs))

    def registro(self, **campos):
        return {'data_limpeza': '2026-01-10', 'observacao': 'Limpeza interna', 'versao': 0, **campos}

    def test_nao_inventa_datas_e_nao_expoe_na_lan(self):
        self.assertEqual(self.api('/api/limpezas')[1]['registros'], [])
        self.assertEqual(self.api(self.path)[1]['historico'], [])
        self.assertEqual(self.api('/api/limpezas', app=http_agentes.app)[0], 404)
        self.assertEqual(self.api(self.path, 'POST', self.registro(), app=http_agentes.app)[0], 404)

    def test_sessao_e_csrf_obrigatorios(self):
        self.assertEqual(self.api('/api/limpezas', headers=[])[0], 403)
        self.assertEqual(self.api(self.path, 'POST', self.registro(), headers=self.headers[:-1])[0], 403)
        self.assertEqual(self.api(self.path, 'POST', self.registro(), headers=self.headers + [(b'origin', b'https://externo.test')])[0], 403)
        self.assertEqual(self.api('/api/limpezas', client='192.168.0.50')[0], 403)
        self.assertEqual(limpezas.listar(), [])

    def test_grava_corrige_preserva_historico_e_inventario(self):
        status, criado = self.api(self.path, 'POST', self.registro())
        self.assertEqual(status, 200)
        status, corrigido = self.api(self.path, 'POST', self.registro(versao=criado['id'], data_limpeza='2025-12-20', observacao='Correção da data'))
        self.assertEqual(status, 200)
        self.assertEqual(self.api('/api/limpezas')[1]['registros'][0]['id'], corrigido['id'])
        self.assertEqual(self.api(self.path)[1]['historico'], [corrigido, criado])
        self.assertEqual(database.obter_computador('TI'), self.inventario)
        self.assertEqual(len(database.listar_historico('TI')), 1)
        database.iniciar_banco()
        self.assertEqual(len(self.api(self.path)[1]['historico']), 2)

    def test_repeticao_identica_nao_duplica(self):
        _, criado = self.api(self.path, 'POST', self.registro())
        _, repetido = self.api(self.path, 'POST', self.registro(versao=criado['id']))
        self.assertEqual(criado, repetido)
        self.assertEqual(len(limpezas.historico('ti')), 1)

    def test_datas_invalidas_futuras_e_campos_invalidos(self):
        for dados in [self.registro(data_limpeza='2026-02-30'), self.registro(data_limpeza='10/01/2026'),
                      self.registro(data_limpeza=(limpezas.hoje() + timedelta(days=1)).isoformat()),
                      self.registro(observacao='x' * 301), self.registro(versao=True),
                      self.registro(versao=-1), self.registro(versao='0'), self.registro(campo_extra='teste')]:
            self.assertEqual(self.api(self.path, 'POST', dados)[0], 422, dados)
        self.assertEqual(limpezas.listar(), [])

    def test_conflito_entre_abas_nao_sobrescreve(self):
        _, antes = self.api(self.path, 'POST', self.registro())
        self.assertEqual(self.api(self.path, 'POST', self.registro(observacao='Aba antiga'))[0], 409)
        self.assertEqual(limpezas.listar(), [antes])

    def test_registra_pc_ad_sem_coleta_e_rejeita_nome_desconhecido(self):
        (self.pasta / 'computadores-ad.json').write_text(json.dumps({'computadores': [{'nome': 'PC-SEM-COLETA'}]}), encoding='utf-8')
        self.assertEqual(self.api('/api/computadores/pc-sem-coleta/limpezas', 'POST', self.registro())[0], 200)
        self.assertEqual(self.api('/api/computadores/INEXISTENTE/limpezas', 'POST', self.registro())[0], 404)
        self.assertEqual(self.api('/api/computadores/INEXISTENTE/limpezas')[0], 404)
        self.assertEqual(limpezas.listar()[0]['computador'], 'PC-SEM-COLETA')
        with database.conectar() as db:
            self.assertEqual(db.execute('select count(*) from computadores').fetchone()[0], 1)

    def test_gravacoes_concorrentes_validam_versao(self):
        def gravar(_):
            try:
                limpezas.salvar('TI', limpezas.Registro(**self.registro()))
                return 200
            except RuntimeError:
                return 409
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(gravar, range(2))), [200, 409])
        self.assertEqual(len(limpezas.historico('TI')), 1)

    def test_dados_de_outro_pc_nao_sao_alterados(self):
        outro = suporte.inventario()
        outro['computador']['nome'] = 'OUTRO'
        database.salvar_inventario(outro)
        self.api(self.path, 'POST', self.registro())
        self.assertEqual(limpezas.historico('OUTRO'), [])
        self.assertEqual(database.obter_computador('OUTRO'), outro)
