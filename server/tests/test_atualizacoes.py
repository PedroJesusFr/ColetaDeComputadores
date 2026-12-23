import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

import test_comparacao as suporte
import agentes
import atualizacoes
import database
import executar_servidor
import gerenciamento
import http_agentes
import main
import controle_agentes
import avisos_agentes
import suporte_login


class AtualizacaoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for obj, campo, valor in ((database, "DB_PATH", self.pasta / "inventory.db"), (database, "DATA_DIR", self.pasta)):
            ajuste = patch.object(obj, campo, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)
        database.iniciar_banco()
        database.salvar_inventario(suporte.inventario())
        self.cred = agentes.gerar_credencial("TI")
        agentes.registrar_credencial(self.cred)
        self.ui_headers = [(b"host", b"127.0.0.1:8000"), (b"x-inventory-ui", b"1")]
        suporte_login.configurar(self, self.pasta)

    def sessao(self):
        return suporte_login.login(self.ui_headers)

    def enviar(self, path, dados, cred=None, nonce=None):
        return asyncio.run(self.enviar_async(path, dados, cred, nonce))

    async def enviar_async(self, path, dados, cred=None, nonce=None):
        cred = cred or self.cred
        corpo = json.dumps(dados).encode()
        timestamp, nonce = str(int(time.time())), nonce or uuid.uuid4().hex
        mensagem = "\n".join(("LANO-REQUEST-V1", "POST", path, cred["agenteId"], timestamp, nonce, hashlib.sha256(corpo).hexdigest()))
        assinatura = hmac.new(hashlib.sha256(cred["chave"].encode()).digest(), mensagem.encode(), hashlib.sha256).hexdigest()
        headers = [(b"content-type", b"application/json"), (b"x-inventory-agent-id", cred["agenteId"].encode()),
                   (b"x-inventory-timestamp", timestamp.encode()), (b"x-inventory-nonce", nonce.encode()),
                   (b"x-inventory-signature", assinatura.encode())]
        status, resposta, recebidos = await suporte.requisitar(path, "POST", headers=headers, corpo=corpo,
            app=http_agentes.app, client="192.168.0.50", incluir_headers=True)
        if status == 201:
            mensagem_resp = "\n".join(("LANO-RESPONSE-V1", assinatura, nonce, "201", hashlib.sha256(resposta).hexdigest()))
            esperado = hmac.new(hashlib.sha256(cred["chave"].encode()).digest(), mensagem_resp.encode(), hashlib.sha256).hexdigest().encode()
            self.assertEqual(recebidos[b"x-inventory-response-signature"], esperado)
        return status, json.loads(resposta)

    def test_espera_renova_conexao_sem_coletar_e_assina_resposta(self):
        with patch.object(controle_agentes, 'TEMPO_ESPERA', 0.03):
            status, dados = self.enviar('/api/agentes/aguardar', {'versao': 3})
        self.assertEqual(status, 201)
        self.assertIsNone(dados['solicitacao'])
        self.assertEqual(len(database.listar_historico('TI')), 1)
        self.assertTrue(atualizacoes.consultar('TI')['agente']['espera_continua'])
        self.assertEqual(avisos_agentes._esperas, {})

    async def esperar_inscricao(self):
        for _ in range(200):
            with database.conectar() as db:
                if db.execute("SELECT 1 FROM agente_contatos WHERE computador='TI'").fetchone():
                    return
            await asyncio.sleep(0.01)
        self.fail('Conexao nao se inscreveu')

    def test_clique_acorda_conexao_e_isola_computador(self):
        outro = suporte.inventario()
        outro['computador']['nome'] = 'OUTRO'
        database.salvar_inventario(outro)
        agentes.registrar_credencial(agentes.gerar_credencial('OUTRO'))
        async def executar():
            tarefa = asyncio.create_task(self.enviar_async('/api/agentes/aguardar', {'versao': 3}))
            try:
                await self.esperar_inscricao()
                await asyncio.to_thread(atualizacoes.criar, 'OUTRO')
                await asyncio.sleep(0.03)
                self.assertFalse(tarefa.done())
                criado = await asyncio.to_thread(atualizacoes.criar, 'TI')
                status, dados = await asyncio.wait_for(tarefa, 5)
                self.assertEqual(status, 201)
                self.assertEqual(dados['solicitacao']['id'], criado['id'])
            finally:
                tarefa.cancel()
                await asyncio.gather(tarefa, return_exceptions=True)
        asyncio.run(executar())
        self.assertEqual(avisos_agentes._esperas, {})

    def test_espera_bloqueia_repeticao_e_reconfere_revogacao(self):
        async def executar():
            nonce = uuid.uuid4().hex
            tarefa = asyncio.create_task(self.enviar_async('/api/agentes/aguardar', {'versao': 3}, nonce=nonce))
            try:
                await self.esperar_inscricao()
                status, _ = await self.enviar_async('/api/agentes/aguardar', {'versao': 3}, nonce=nonce)
                self.assertEqual(status, 409)
                agentes.revogar_agente('TI')
                avisos_agentes.avisar('TI')
                status, _ = await asyncio.wait_for(tarefa, 5)
                self.assertEqual(status, 401)
            finally:
                tarefa.cancel()
                await asyncio.gather(tarefa, return_exceptions=True)
        asyncio.run(executar())

    def test_espera_cancelada_limpa_inscricao(self):
        async def executar():
            tarefa = asyncio.create_task(self.enviar_async('/api/agentes/aguardar', {'versao': 3}))
            await self.esperar_inscricao()
            tarefa.cancel()
            await asyncio.gather(tarefa, return_exceptions=True)
        asyncio.run(executar())
        self.assertEqual(avisos_agentes._esperas, {})

    def retirar(self, cred=None):
        status, resultado = self.enviar("/api/agentes/consultar", {"versao": 2}, cred)
        self.assertEqual(status, 201)
        return resultado["solicitacao"]

    def coleta(self, identificador):
        dados = suporte.inventario()
        dados["coletadoEm"] = "2026-12-04T11:00:00-03:00"
        dados["solicitacaoId"] = identificador
        return dados

    def test_sessao_local_protege_solicitacoes_com_cookie_e_csrf(self):
        path = "/api/computadores/TI/atualizacao"
        self.assertEqual(asyncio.run(suporte.requisitar(path, "POST", headers=self.ui_headers))[0], 401)
        headers = self.sessao()
        status, criado = asyncio.run(suporte.requisitar(path, "POST", headers=headers))
        self.assertEqual(status, 202)
        self.assertEqual(criado["estado"], "pendente")
        self.assertEqual(asyncio.run(suporte.requisitar(path, headers=headers))[1]["solicitacao"]["id"], criado["id"])
        self.assertEqual(asyncio.run(suporte.requisitar(path, "POST", headers=headers[:-1]))[0], 403)

    def test_origem_host_e_cliente_externos_sao_bloqueados(self):
        for extra, cliente in (([(b"origin", b"https://site-externo.test")], "127.0.0.1"),
                               ([(b"sec-fetch-site", b"cross-site")], "127.0.0.1"), ([], "192.168.0.50")):
            status, _ = asyncio.run(suporte.requisitar("/api/gerenciamento/sessao", headers=self.ui_headers + extra, client=cliente))
            self.assertEqual(status, 403)
        headers = [(b"host", b"site-externo.test"), (b"x-inventory-ui", b"1")]
        self.assertEqual(asyncio.run(suporte.requisitar("/api/gerenciamento/sessao", headers=headers))[0], 403)

    def test_nao_expoe_gerenciamento_na_entrada_dos_agentes(self):
        for path in ("/api/gerenciamento/sessao", "/api/computadores/TI/atualizacao"):
            self.assertEqual(asyncio.run(suporte.requisitar(path, app=http_agentes.app))[0], 404)

    def test_sessao_expirada_e_rejeitada(self):
        headers = self.sessao()
        with database.conectar() as db:
            db.execute('UPDATE sessoes_dashboard SET expira_em=0')
        self.assertEqual(asyncio.run(suporte.requisitar("/api/computadores/TI/atualizacao", "POST", headers=headers))[0], 401)

    def test_abas_do_dashboard_reutilizam_sessao_valida(self):
        headers = self.sessao()
        status, corpo, _ = asyncio.run(suporte.requisitar("/api/gerenciamento/sessao", headers=headers, incluir_headers=True))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(corpo)["csrf"].encode(), dict(headers)[b"x-csrf-token"])

    def test_cliques_concorrentes_criam_um_unico_pedido(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = list(executor.map(lambda _: atualizacoes.criar("TI")["id"], range(4)))
        self.assertEqual(len(set(ids)), 1)

    def test_agente_offline_mantem_pedido_pendente(self):
        criado = atualizacoes.criar("TI")
        status = atualizacoes.consultar("TI")
        self.assertFalse(status["agente"]["conectado"])
        self.assertFalse(status["agente"]["suporta_solicitacoes"])
        self.assertEqual(status["solicitacao"]["id"], criado["id"])
        self.assertEqual(status["solicitacao"]["estado"], "pendente")

    def test_fluxo_completo_e_conclusao_atomica_com_historico(self):
        criado = atualizacoes.criar("TI")
        recebido = self.retirar()
        self.assertEqual(recebido, {"id": criado["id"], "acao": "coletar_inventario"})
        self.assertIsNone(self.retirar())
        status = atualizacoes.consultar("TI")
        self.assertTrue(status["agente"]["conectado"])
        self.assertTrue(status["agente"]["suporta_solicitacoes"])
        self.assertEqual(status["solicitacao"]["estado"], "em_execucao")
        self.assertEqual(self.enviar("/api/inventarios", self.coleta(criado["id"]))[0], 201)
        concluido = atualizacoes.consultar("TI")["solicitacao"]
        self.assertEqual(concluido["estado"], "concluido")
        self.assertEqual(database.obter_inventario_historico("TI", concluido["historico_id"])["solicitacaoId"], criado["id"])
        self.assertEqual(len(database.listar_historico("TI")), 2)

    def test_agente_nao_retira_nem_finaliza_pedido_de_outro(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        outro = agentes.gerar_credencial("OUTRO")
        agentes.registrar_credencial(outro)
        self.assertIsNone(self.retirar(outro))
        self.assertEqual(self.enviar("/api/agentes/resultado", {"solicitacaoId": pedido["id"], "erro": "falha_coleta"}, outro)[0], 403)
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "em_execucao")

    def test_envio_semanal_nao_conclui_solicitacao_manual(self):
        atualizacoes.criar("TI")
        self.retirar()
        self.assertEqual(self.enviar("/api/inventarios", suporte.inventario())[0], 201)
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "em_execucao")

    def test_reenvio_apos_confirmacao_perdida_nao_duplica_coleta_manual(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        dados = self.coleta(pedido["id"])
        self.assertEqual(self.enviar("/api/inventarios", dados)[0], 201)
        self.assertEqual(self.enviar("/api/inventarios", dados)[0], 201)
        self.assertEqual(len(database.listar_historico("TI")), 2)
        dados["memoria"]["totalGB"] = 64
        self.assertEqual(self.enviar("/api/inventarios", dados)[0], 409)

    def test_resultado_de_falha_e_nova_tentativa(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        self.assertEqual(self.enviar("/api/agentes/resultado", {"solicitacaoId": pedido["id"], "erro": "falha_coleta"})[0], 201)
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "falhou")
        self.assertNotEqual(atualizacoes.criar("TI")["id"], pedido["id"])

    def test_falha_tardia_nao_sobrescreve_coleta_concluida(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        self.enviar("/api/inventarios", self.coleta(pedido["id"]))
        self.enviar("/api/agentes/resultado", {"solicitacaoId": pedido["id"], "erro": "falha_coleta"})
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "concluido")

    def test_expiracao_nao_dispara_coletas_automaticas_em_loop(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        with database.conectar() as db:
            db.execute("UPDATE solicitacoes_coleta SET expira_em=0 WHERE id=?", (pedido["id"],))
        self.assertIsNone(self.retirar())
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "falhou")

    def test_coleta_atrasada_nao_conclui_um_novo_pedido(self):
        antigo = atualizacoes.criar("TI")
        self.retirar()
        with database.conectar() as db:
            db.execute("UPDATE solicitacoes_coleta SET expira_em=0 WHERE id=?", (antigo["id"],))
        novo = atualizacoes.criar("TI")
        self.assertEqual(self.enviar("/api/inventarios", self.coleta(antigo["id"]))[0], 201)
        status = atualizacoes.consultar("TI")["solicitacao"]
        self.assertEqual(status["id"], novo["id"])
        self.assertEqual(status["estado"], "pendente")

    def test_rollback_nao_deixa_solicitacao_concluida_sem_inventario(self):
        pedido = atualizacoes.criar("TI")
        self.retirar()
        with database.conectar() as db:
            db.execute("CREATE TRIGGER falhar_update BEFORE UPDATE ON computadores BEGIN SELECT RAISE(ABORT, 'falha simulada'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.enviar("/api/inventarios", self.coleta(pedido["id"]))
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "em_execucao")
        self.assertEqual(len(database.listar_historico("TI")), 1)
        with database.conectar() as db:
            db.execute("DROP TRIGGER falhar_update")
        self.assertEqual(self.enviar("/api/inventarios", self.coleta(pedido["id"]))[0], 201)

    def test_assinatura_repetida_e_comando_arbitrario_sao_rejeitados(self):
        nonce = uuid.uuid4().hex
        self.assertEqual(self.enviar("/api/agentes/consultar", {"versao": 2}, nonce=nonce)[0], 201)
        self.assertEqual(self.enviar("/api/agentes/consultar", {"versao": 2}, nonce=nonce)[0], 409)
        self.assertEqual(self.enviar("/api/agentes/consultar", {"versao": 2, "comando": "powershell"})[0], 422)
        self.assertEqual(asyncio.run(suporte.requisitar("/api/agentes/consultar", "POST", dados={"versao": 2}, app=http_agentes.app))[0], 401)

    def test_revogacao_e_pedido_sem_agente(self):
        atualizacoes.criar("TI")
        agentes.revogar_agente("TI")
        self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "falhou")
        with self.assertRaises(ValueError):
            atualizacoes.criar("TI")
        with self.assertRaises(LookupError):
            atualizacoes.criar("INEXISTENTE")

    @unittest.skipUnless(os.name == "nt", "Fluxo real do agente Windows PowerShell")
    def test_runner_powershell_retira_coleta_e_finaliza(self):
        pedido = atualizacoes.criar("TI")
        raiz = self.pasta / "agente"
        (raiz / "collector").mkdir(parents=True)
        (raiz / "config").mkdir()
        for nome in ("executar-agente.ps1", "enviar-inventario.ps1", "autenticacao-agente.ps1", "assinatura-agente.ps1", "transporte-agente.ps1", "fila-agente.ps1", "solicitacoes-agente.ps1", "escutar-agente.ps1"):
            shutil.copyfile(Path(__file__).resolve().parents[2] / "collector" / nome, raiz / "collector" / nome)
        (raiz / "config/agent-credentials.json").write_text(json.dumps(self.cred), encoding="utf-8")
        modelo = self.pasta / "modelo.json"
        modelo.write_text(json.dumps(suporte.inventario()), encoding="utf-8")
        (raiz / "collector/coletar-inventario.ps1").write_text(r"""
            $dados = Get-Content -LiteralPath $env:LANO_TEST_MODELO -Raw | ConvertFrom-Json
            $dados.coletadoEm = (Get-Date).ToString('o')
            $pasta = Join-Path (Split-Path $PSScriptRoot -Parent) 'data'
            New-Item -ItemType Directory -Path $pasta -Force | Out-Null
            $dados | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $pasta ($env:COMPUTERNAME + '.json')) -Encoding UTF8
        """, encoding="utf-8")
        coletor_original = (raiz / 'collector/coletar-inventario.ps1').read_bytes()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
        (raiz / "config/agent-settings.json").write_text(json.dumps({"servidor": {"url": f"http://127.0.0.1:{porta}/api/inventarios"}, "agente": {"timeoutSegundos": 5}}))
        config = executar_servidor.configuracoes(None, {"host": "127.0.0.1", "porta": porta})[-1]
        servidor = executar_servidor.Servidor(config)
        thread = threading.Thread(target=lambda: servidor.run(sockets=[sock]), daemon=True)
        thread.start()
        try:
            limite = time.monotonic() + 5
            while not servidor.started and time.monotonic() < limite:
                time.sleep(0.01)
            self.assertTrue(servidor.started)
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                                    str(raiz / "collector/executar-agente.ps1"), "-Modo", "Consultar"],
                                    env={**os.environ, "LANO_TEST_MODELO": str(modelo)}, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace") + result.stdout.decode(errors="replace"))
            self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "concluido")
            self.assertEqual(database.obter_computador("TI")["solicitacaoId"], pedido["id"])
            novo = atualizacoes.criar("TI")
            (raiz / "collector/coletar-inventario.ps1").write_text("throw 'Falha de coleta simulada'", encoding="utf-8")
            falha = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                str(raiz / "collector/executar-agente.ps1"), "-Modo", "Consultar"], capture_output=True, timeout=20)
            self.assertNotEqual(falha.returncode, 0)
            self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["id"], novo["id"])
            self.assertEqual(atualizacoes.consultar("TI")["solicitacao"]["estado"], "falhou")
            # O mesmo processo fica ocioso sem coletar e recebe dois cliques posteriores.
            (raiz / 'collector/coletar-inventario.ps1').write_bytes(coletor_original)
            with patch.object(controle_agentes, 'TEMPO_ESPERA', 0.2):
                worker = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', str(raiz / 'collector/escutar-agente.ps1')],
                    env={**os.environ, 'LANO_TEST_MODELO': str(modelo)}, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                try:
                    limite = time.monotonic() + 8
                    while time.monotonic() < limite:
                        if atualizacoes.consultar('TI')['agente']['espera_continua']:
                            break
                        time.sleep(0.02)
                    self.assertTrue(atualizacoes.consultar('TI')['agente']['espera_continua'])
                    time.sleep(0.4)
                    self.assertEqual(len(database.listar_historico('TI')), 2)
                    # A espera nao segura a trava da coleta semanal/reenvio.
                    with (raiz / 'data/agente.lock').open('a'):
                        pass
                    for _ in range(2):
                        pedido = atualizacoes.criar('TI')
                        limite = time.monotonic() + 8
                        while time.monotonic() < limite:
                            if atualizacoes.consultar('TI')['solicitacao']['estado'] == 'concluido':
                                break
                            time.sleep(0.02)
                        self.assertEqual(atualizacoes.consultar('TI')['solicitacao']['estado'], 'concluido')
                        self.assertEqual(database.obter_computador('TI')['solicitacaoId'], pedido['id'])
                        self.assertIsNone(worker.poll())
                    # Uma indisponibilidade temporaria nao encerra o agente residente.
                    async def indisponivel(request):
                        raise controle_agentes.HTTPException(status_code=503)
                    with patch.object(controle_agentes, 'autorizar', side_effect=indisponivel) as falhar:
                        limite = time.monotonic() + 3
                        while not falhar.called and time.monotonic() < limite:
                            time.sleep(0.02)
                        self.assertTrue(falhar.called)
                        time.sleep(0.1)
                    pedido = atualizacoes.criar('TI')
                    limite = time.monotonic() + 10
                    while time.monotonic() < limite:
                        if atualizacoes.consultar('TI')['solicitacao']['estado'] == 'concluido':
                            break
                        time.sleep(0.02)
                    self.assertEqual(atualizacoes.consultar('TI')['solicitacao']['estado'], 'concluido')
                    self.assertIsNone(worker.poll())
                    # Falha de hardware tambem e reportada sem encerrar a escuta.
                    (raiz / 'collector/coletar-inventario.ps1').write_text("throw 'Falha simulada'", encoding='utf-8')
                    atualizacoes.criar('TI')
                    limite = time.monotonic() + 8
                    while time.monotonic() < limite:
                        if atualizacoes.consultar('TI')['solicitacao']['estado'] == 'falhou':
                            break
                        time.sleep(0.02)
                    self.assertEqual(atualizacoes.consultar('TI')['solicitacao']['estado'], 'falhou')
                    self.assertIsNone(worker.poll())
                finally:
                    worker.kill()
                    worker.wait(timeout=5)
        finally:
            servidor.should_exit = True
            thread.join(5)
            sock.close()
            self.assertFalse(thread.is_alive())
