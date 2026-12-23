import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import executar_servidor


class ContainerTests(unittest.TestCase):
    def test_container_separa_bind_de_endereco_publico(self):
        entrada = {'host': '192.168.0.109', 'porta': 8001}
        with patch.dict(os.environ, {'LANO_CONTAINER': '1'}):
            configs = executar_servidor.configuracoes(None, entrada)
        self.assertEqual((configs[0].host, configs[0].port), ('127.0.0.1', 8000))
        self.assertEqual((configs[1].host, configs[1].port), ('0.0.0.0', 8001))
        self.assertEqual(entrada['host'], '192.168.0.109')
        self.assertFalse(configs[0].proxy_headers)
        self.assertFalse(configs[1].proxy_headers)

    def test_execucao_windows_mantem_interfaces_originais(self):
        with patch.dict(os.environ, {'LANO_CONTAINER': ''}):
            configs = executar_servidor.configuracoes(None, {'host': '192.168.0.109', 'porta': 8001})
        self.assertEqual(configs[1].host, '192.168.0.109')
