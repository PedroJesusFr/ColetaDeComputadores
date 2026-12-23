import importlib.util
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import autenticacao_dashboard as auth
import database
import gerenciamento
import instaladores
import usuarios
import test_comparacao as suporte
import suporte_login

modulo = importlib.util.spec_from_file_location('preparar_empresa', database.BASE_DIR / 'docker/preparar_empresa.py')
preparador = importlib.util.module_from_spec(modulo)
modulo.loader.exec_module(preparador)
spec_runtime = importlib.util.spec_from_file_location('runtime_empresa', database.BASE_DIR / 'docker/runtime.py')
runtime = importlib.util.module_from_spec(spec_runtime)
spec_runtime.loader.exec_module(runtime)


class EmpresasTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.raiz = Path(temp.name)
        for pasta in ['data','config']: (self.raiz / pasta).mkdir()
        for obj, campo, valor in [(database, 'BASE_DIR', self.raiz), (database, 'DATA_DIR', self.raiz / 'data'),
            (database, 'DB_PATH', self.raiz / 'data/inventory.db'), (auth, 'CHAVE_PATH', self.raiz / 'config/auth-jwt.key')]:
            ajuste = patch.object(obj, campo, valor); ajuste.start(); self.addCleanup(ajuste.stop)

    def test_inicializa_empresa_limpa_com_segredos_novos(self):
        preparador.preparar('empresa-a','Empresa A','192.0.2.10',18001)
        primeira = json.loads((self.raiz / 'config/primeiro-acesso.json').read_text())
        with database.conectar() as db:
            conta = db.execute('SELECT * FROM usuarios_dashboard').fetchone()
            self.assertTrue(usuarios.SENHAS.verify(primeira['senha'], conta['senha_hash']))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agentes').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM historico_inventarios').fetchone()[0], 0)
        self.assertEqual(instaladores.url_servidor(), 'http://192.0.2.10:18001/api/inventarios')
        config = json.loads((self.raiz / 'config/server-settings.json').read_text())
        self.assertEqual(config['empresa']['nome'], 'Empresa A')
        self.assertFalse(config['activeDirectory']['habilitado'])
        self.assertEqual(json.loads((self.raiz / 'data/computadores-ad.json').read_text())['computadores'], [])
        self.assertGreaterEqual(len((self.raiz / 'config/auth-jwt.key').read_bytes()), 32)

    def test_recusa_sobrescrever_qualquer_instalacao_existente(self):
        preparador.preparar('empresa-a','Empresa A','192.0.2.10',18001)
        antes = {p: p.read_bytes() for p in self.raiz.rglob('*') if p.is_file()}
        with self.assertRaises(ValueError): preparador.preparar('empresa-b','Empresa B','192.0.2.11',18002)
        for caminho, conteudo in antes.items(): self.assertEqual(caminho.read_bytes(), conteudo)

    def test_entrada_invalida_nao_cria_banco_nem_chave(self):
        for args in [('..','Empresa','192.0.2.10',8001), ('empresa','Empresa','127.0.0.1',8001),
            ('empresa','Empresa','0.0.0.0',8001), ('empresa','Empresa','192.0.2.10',0),
            ('empresa','Empresa\nOutra','192.0.2.10',8001)]:
            with self.assertRaises(ValueError): preparador.preparar(*args)
        self.assertFalse(database.DB_PATH.exists())
        self.assertFalse(list((self.raiz / 'config').iterdir()))

    def test_url_publica_rejeita_credenciais_fragmentos_e_outros_protocolos(self):
        for url in ['https://192.0.2.10/api/inventarios','http://usuario:senha@192.0.2.10/api/inventarios',
            'http://192.0.2.10/api/inventarios?chave=x','http://192.0.2.10/api/inventarios#x',
            'http://127.0.0.1/api/inventarios', 'http://192.0.2.10:99999/api/inventarios']:
            (self.raiz / 'config/server-settings.json').write_text(json.dumps({'httpAgentes': {'habilitado':True,'urlPublica':url}}))
            with self.assertRaises(ValueError): instaladores.url_servidor()

    def test_origem_de_outra_empresa_nao_entra_na_lista_local(self):
        with patch.dict(os.environ, {'LANO_INSTANCE_ID':'empresa-a','LANO_DASHBOARD_PORT':'15173','LANO_API_PORT':'18000'}):
            origens = gerenciamento.origens_permitidas()
            self.assertIn('http://127.0.0.1:15173',origens)
            self.assertNotIn('http://127.0.0.1:5173',origens)
            self.assertNotIn('http://127.0.0.1:25173',origens)

    def test_runtime_recusa_banco_de_outra_instalacao(self):
        preparador.preparar('empresa-a','Empresa A','192.0.2.10',18001)
        with patch.dict(os.environ, {'LANO_INSTANCE_ID':'empresa-a'}):
            runtime.validar_instalacao(self.raiz)
            with database.conectar() as db:
                db.execute("UPDATE instalacao_empresa SET instalacao='outra-instalacao'")
            with self.assertRaises(RuntimeError): runtime.validar_instalacao(self.raiz)

    def test_runtime_recusa_configuracao_de_outra_empresa(self):
        preparador.preparar('empresa-a','Empresa A','192.0.2.10',18001)
        with patch.dict(os.environ, {'LANO_INSTANCE_ID':'empresa-b'}):
            with self.assertRaises(RuntimeError): runtime.validar_instalacao(self.raiz)

    def test_empresa_nova_exige_login_para_consultas(self):
        preparador.preparar('empresa-a','Empresa A','192.0.2.10',18001)
        ui = [(b'host', b'127.0.0.1:8000'), (b'x-inventory-ui', b'1')]
        with patch.dict(os.environ, {'LANO_INSTANCE_ID':'empresa-a'}):
            for caminho in ['/api/computadores','/api/computadores-ad','/api/computadores/PC/historico']:
                self.assertEqual(asyncio.run(suporte.requisitar(caminho,headers=ui))[0],401)
            primeira = json.loads((self.raiz / 'config/primeiro-acesso.json').read_text())
            h = suporte_login.login(ui,'admin',primeira['senha'])
            self.assertEqual(asyncio.run(suporte.requisitar('/api/computadores',headers=h))[0],200)
