import json
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import test_comparacao as suporte
import agentes
import database
import preparar_pacote_agente as pacote


class PacoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for campo, valor in (("DB_PATH", self.pasta / "inventory.db"), ("DATA_DIR", self.pasta)):
            ajuste = patch.object(database, campo, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)
        database.iniciar_banco()

    def test_pacote_individual_cadastra_nome_sem_expor_projeto(self):
        destino = pacote.preparar("pc", self.pasta / "pacote", "http://192.168.0.109:8001/api/inventarios")
        credencial = json.loads((destino / "config/agent-credentials.json").read_text())
        self.assertEqual(credencial["computador"], "PC")
        self.assertEqual(agentes.autenticar_agente(credencial["agenteId"], credencial["chave"]), "PC")
        self.assertFalse((destino / "config/agent-key.txt").exists())
        self.assertFalse((destino / "server").exists())
        self.assertFalse((destino / "data").exists())
        arquivo_zip = pacote.compactar(destino)
        with zipfile.ZipFile(arquivo_zip) as arquivo:
            self.assertIn("collector/instalar-agente.ps1", arquivo.namelist())
            self.assertIn("collector/desinstalar-agente.ps1", arquivo.namelist())
            self.assertEqual(json.loads(arquivo.read("config/agent-credentials.json"))["computador"], "PC")
            self.assertFalse(any(nome.endswith('.db') for nome in arquivo.namelist()))
            metadados = json.loads(arquivo.read('PACOTE.json'))
            self.assertEqual(metadados['computador'], 'PC')
            self.assertEqual(metadados['versao'], 4)
            self.assertGreaterEqual(metadados['versaoCodigo'], 4)
            self.assertNotIn('chave', metadados)
        if os.name == 'nt':
            validacao = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',
                str(destino / 'collector/instalar-agente.ps1'), '-ValidarSomente'],
                env={**os.environ, 'COMPUTERNAME': 'PC'}, capture_output=True, timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(validacao.returncode, 0, validacao.stderr.decode(errors='replace'))

    def test_pasta_existente_e_cadastro_duplicado_sao_preservados(self):
        destino = self.pasta / "existente"
        destino.mkdir()
        (destino / "arquivo.txt").write_text("preservar")
        with self.assertRaises(FileExistsError):
            pacote.preparar("PC", destino, "http://192.168.0.109:8001/api/inventarios")
        self.assertEqual((destino / "arquivo.txt").read_text(), "preservar")
        self.assertEqual(agentes.listar_agentes(), [])
        pacote.preparar("PC", self.pasta / "novo", "http://192.168.0.109:8001/api/inventarios")
        antes = agentes.listar_agentes()
        with self.assertRaises(ValueError):
            pacote.preparar("PC", self.pasta / "duplicado", "http://192.168.0.109:8001/api/inventarios")
        self.assertEqual(agentes.listar_agentes(), antes)
        self.assertFalse((self.pasta / "duplicado").exists())

    def test_endereco_invalido_nao_cria_pacote_nem_credencial(self):
        for url in ("https://servidor/api/inventarios", "http://usuario:segredo@servidor/api/inventarios", "http://servidor/outra-rota"):
            with self.assertRaises(ValueError):
                pacote.preparar("PC", self.pasta / "invalido", url)
        self.assertFalse((self.pasta / "invalido").exists())
        self.assertEqual(agentes.listar_agentes(), [])

    def test_atualizacao_reutiliza_credencial_sem_rotacionar(self):
        original = pacote.preparar("PC", self.pasta / "original", "http://192.168.0.109:8001/api/inventarios")
        antes = agentes.listar_agentes()
        novo = pacote.preparar("PC", self.pasta / "atualizado", "http://192.168.0.109:8001/api/inventarios",
                              original / "config/agent-credentials.json")
        self.assertEqual((original / "config/agent-credentials.json").read_bytes(), (novo / "config/agent-credentials.json").read_bytes())
        self.assertEqual(agentes.listar_agentes(), antes)
        self.assertTrue((novo / "collector/solicitacoes-agente.ps1").exists())
