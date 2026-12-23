from copy import deepcopy
import asyncio
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import test_comparacao as suporte
import database


class RedeInventarioTests(unittest.TestCase):
    def test_persiste_rede_sem_tratar_troca_de_ip_como_hardware(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            with patch.object(database,'DATA_DIR',raiz), patch.object(database,'DB_PATH',raiz/'teste.db'):
                database.iniciar_banco()
                antes = suporte.inventario()
                antes['rede'] = {'estado':'coletado','adaptadores':[{'nome':'Ethernet','descricao':'Adaptador teste','tipo':'Ethernet','mac':'02:00:00:00:00:01','ipv4':['192.0.2.10'],'ipv6':['2001:db8::1']}]}
                database.salvar_inventario(antes)
                depois = deepcopy(antes)
                depois['rede']['adaptadores'][0]['ipv4'] = ['192.0.2.11']
                database.salvar_inventario(depois)
                self.assertEqual(database.obter_computador('TI')['rede'],depois['rede'])
                self.assertFalse(database.comparar_inventarios('TI')['houve_alteracoes'])
                status,dados = asyncio.run(suporte.requisitar('/api/computadores/TI'))
                self.assertEqual(status,200); self.assertEqual(dados['rede'],depois['rede'])
                self.assertEqual(len(database.listar_historico('TI')),2)
                # Coletas antigas continuam aceitas; ausencia de rede nao e falha.
                database.salvar_inventario(suporte.inventario())
                self.assertNotIn('rede',database.obter_computador('TI'))
