import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

import test_comparacao as suporte
import agentes
import database
import executar_servidor
import http_agentes
import main


class HttpAssinadoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for objeto, campo, valor in ((database, "DB_PATH", self.pasta / "inventory.db"),
                                     (database, "DATA_DIR", self.pasta),
                                     (main, "COMPUTADOR_LOCAL", "TI")):
            ajuste = patch.object(objeto, campo, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)
        database.iniciar_banco()
        self.credencial = agentes.gerar_credencial("TI")
        agentes.registrar_credencial(self.credencial)
        self.corpo = json.dumps(suporte.inventario(), ensure_ascii=False).encode()
        self.chave = hashlib.sha256(self.credencial["chave"].encode("ascii")).digest()

    def headers(self, corpo=None, timestamp=None, nonce=None, credencial=None):
        credencial = credencial or self.credencial
        timestamp = str(int(time.time()) if timestamp is None else timestamp)
        nonce = nonce or uuid.uuid4().hex
        chave = hashlib.sha256(credencial["chave"].encode("ascii")).digest()
        mensagem = "\n".join(["LANO-REQUEST-V1", "POST", "/api/inventarios", credencial["agenteId"],
                              timestamp, nonce, hashlib.sha256(self.corpo if corpo is None else corpo).hexdigest()])
        assinatura = hmac.new(chave, mensagem.encode("ascii"), hashlib.sha256).hexdigest()
        return [(b"content-type", b"application/json"),
                (b"x-inventory-agent-id", credencial["agenteId"].encode()),
                (b"x-inventory-timestamp", timestamp.encode()), (b"x-inventory-nonce", nonce.encode()),
                (b"x-inventory-signature", assinatura.encode())]

    def enviar(self, headers=None, corpo=None, query=b""):
        return asyncio.run(suporte.requisitar("/api/inventarios", "POST", headers=self.headers() if headers is None else headers,
            corpo=self.corpo if corpo is None else corpo, client="192.168.0.50", app=http_agentes.app,
            incluir_headers=True, query=query))

    def test_http_remoto_assinado_e_confirmacao_autenticada(self):
        headers = self.headers()
        status, corpo, recebidos = self.enviar(headers)
        self.assertEqual(status, 201)
        enviados = dict(headers)
        mensagem = "\n".join(["LANO-RESPONSE-V1", enviados[b"x-inventory-signature"].decode(),
                              enviados[b"x-inventory-nonce"].decode(), "201", hashlib.sha256(corpo).hexdigest()])
        esperado = hmac.new(self.chave, mensagem.encode("ascii"), hashlib.sha256).hexdigest().encode()
        self.assertEqual(recebidos[b"x-inventory-response-signature"], esperado)
        self.assertEqual(len(database.listar_historico("TI")), 1)

    def test_corpo_alterado_sem_assinar_e_rejeitado(self):
        headers = self.headers()
        self.assertEqual(self.enviar(headers, self.corpo + b" ")[0], 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_assinatura_incorreta_e_chave_de_outro_agente(self):
        outro = agentes.gerar_credencial("OUTRO")
        falso = {**self.credencial, "chave": outro["chave"]}
        self.assertEqual(self.enviar(self.headers(credencial=falso))[0], 401)
        headers = [(nome, b"0" * 64 if nome == b"x-inventory-signature" else valor) for nome, valor in self.headers()]
        self.assertEqual(self.enviar(headers)[0], 401)

    def test_nome_de_outro_computador_e_rejeitado(self):
        dados = suporte.inventario()
        dados["computador"]["nome"] = "OUTRO"
        corpo = json.dumps(dados).encode()
        self.assertEqual(self.enviar(self.headers(corpo=corpo), corpo)[0], 403)
        self.assertEqual(database.listar_computadores(), [])

    def test_repeticao_nao_duplica_historico(self):
        headers = self.headers()
        self.assertEqual(self.enviar(headers)[0], 201)
        self.assertEqual(self.enviar(headers)[0], 409)
        self.assertEqual(len(database.listar_historico("TI")), 1)

    def test_nonce_persistido_em_nova_conexao(self):
        headers = self.headers()
        self.assertEqual(self.enviar(headers)[0], 201)
        with database.conectar() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM agente_nonces").fetchone()[0], 1)
        database.iniciar_banco()
        self.assertEqual(self.enviar(headers)[0], 409)

    def test_repeticoes_concorrentes_gravam_uma_unica_coleta(self):
        headers = self.headers()
        with ThreadPoolExecutor(max_workers=4) as executor:
            resultados = list(executor.map(lambda _: self.enviar(headers)[0], range(4)))
        self.assertEqual(sorted(resultados), [201, 409, 409, 409])
        self.assertEqual(len(database.listar_historico("TI")), 1)

    def test_horario_antigo_ou_futuro_e_rejeitado(self):
        agora = int(time.time())
        with patch.object(time, "time", return_value=agora):
            for diferenca in (-301, 301):
                self.assertEqual(self.enviar(self.headers(timestamp=agora + diferenca))[0], 401)
            self.assertEqual(self.enviar(self.headers(timestamp=agora - 299))[0], 201)

    def test_limpeza_de_nonce_expirado_nao_permite_replay_antigo(self):
        agora = int(time.time())
        with patch.object(time, "time", return_value=agora):
            antigo = self.headers(timestamp=agora)
            self.assertEqual(self.enviar(antigo)[0], 201)
        with patch.object(time, "time", return_value=agora + 601):
            self.assertEqual(self.enviar(antigo)[0], 401)
            self.assertEqual(self.enviar()[0], 201)
        with database.conectar() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM agente_nonces").fetchone()[0], 1)

    def test_falha_na_gravacao_nao_consume_nonce(self):
        headers = self.headers()
        with database.conectar() as db:
            db.execute("CREATE TRIGGER falha_teste BEFORE INSERT ON historico_inventarios BEGIN SELECT RAISE(ABORT, 'falha simulada'); END")
        with self.assertRaises(Exception):
            self.enviar(headers)
        with database.conectar() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM agente_nonces").fetchone()[0], 0)
            db.execute("DROP TRIGGER falha_teste")
        self.assertEqual(self.enviar(headers)[0], 201)

    def test_revogacao_e_rotacao_invalidam_assinatura(self):
        headers = self.headers()
        agentes.revogar_agente("TI")
        self.assertEqual(self.enviar(headers)[0], 401)
        nova = agentes.gerar_credencial("TI")
        agentes.registrar_credencial(nova, substituir=True)
        self.assertEqual(self.enviar(headers)[0], 401)
        self.assertEqual(self.enviar(self.headers(credencial=nova))[0], 201)

    def test_revogacao_apos_autenticacao_e_antes_da_gravacao(self):
        salvar = main.salvar_inventario

        def revogar_e_salvar(*args, **kwargs):
            agentes.revogar_agente("TI")
            return salvar(*args, **kwargs)

        with patch.object(main, "salvar_inventario", side_effect=revogar_e_salvar):
            self.assertEqual(self.enviar()[0], 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_headers_incompletos_duplicados_e_query_nao_sao_aceitos(self):
        headers = self.headers()
        self.assertEqual(self.enviar(headers[:-1])[0], 401)
        self.assertEqual(self.enviar(headers + [headers[-1]])[0], 401)
        self.assertEqual(self.enviar(headers, query=b"x=1")[0], 401)
        self.assertEqual(self.enviar(headers + [(b"x-forwarded-for", b"127.0.0.1")])[0], 403)

    def test_listener_nao_aceita_chave_em_texto_nem_sem_autenticacao(self):
        self.assertEqual(self.enviar([])[0], 401)
        self.assertEqual(self.enviar(self.headers() + [(b"x-inventory-key", self.credencial["chave"].encode())])[0], 401)

    def test_listener_nao_expoe_consultas_e_gerenciamento(self):
        for path, status in (("/health", 200), ("/api/computadores", 404), ("/api/computadores/TI", 404),
                             ("/docs", 404), ("/openapi.json", 404), ("/api/agentes", 404)):
            self.assertEqual(asyncio.run(suporte.requisitar(path, app=http_agentes.app))[0], status)

    def test_json_invalido_tamanho_e_bom_utf8(self):
        self.assertEqual(self.enviar(self.headers(corpo=b"{"), b"{")[0], 400)
        grande = b" " * (256 * 1024 + 1)
        self.assertEqual(self.enviar(self.headers(corpo=grande), grande)[0], 413)
        com_bom = b"\xef\xbb\xbf" + self.corpo
        self.assertEqual(self.enviar(self.headers(corpo=com_bom), com_bom)[0], 201)

    def test_configuracao_de_http_separada_da_api_local(self):
        arquivo = self.pasta / "server-settings.json"
        arquivo.write_text(json.dumps({"httpAgentes": {"habilitado": True, "host": "127.0.0.1", "porta": 8001}}))
        http = executar_servidor.carregar_http_agentes(arquivo)
        configs = executar_servidor.configuracoes(None, http)
        self.assertEqual([(c.host, c.port, c.app) for c in configs],
                         [("127.0.0.1", 8000, "main:app"), ("127.0.0.1", 8001, "http_agentes:app")])
        arquivo.write_text(json.dumps({"httpAgentes": {"habilitado": True, "porta": 8000}}))
        with self.assertRaises(ValueError):
            executar_servidor.carregar_http_agentes(arquivo)

    @unittest.skipUnless(os.name == "nt", "Interoperabilidade Windows PowerShell 5.1")
    def test_powershell_envia_http_e_valida_confirmacao_real(self):
        config_pasta = self.pasta / "config"
        config_pasta.mkdir()
        (config_pasta / "agent-credentials.json").write_text(json.dumps(self.credencial), encoding="utf-8")
        corpo_arquivo = self.pasta / "inventario.json"
        corpo_arquivo.write_bytes(b"\xef\xbb\xbf" + self.corpo)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
        config = executar_servidor.configuracoes(None, {"host": "127.0.0.1", "porta": porta})[-1]
        servidor = executar_servidor.Servidor(config)
        thread = threading.Thread(target=lambda: servidor.run(sockets=[sock]), daemon=True)
        thread.start()
        try:
            limite = time.monotonic() + 5
            while not servidor.started and thread.is_alive() and time.monotonic() < limite:
                time.sleep(0.01)
            self.assertTrue(servidor.started)
            codigo = r"""
                $ErrorActionPreference = 'Stop'
                . (Join-Path $env:LANO_TEST_COLLECTOR 'autenticacao-agente.ps1')
                . (Join-Path $env:LANO_TEST_COLLECTOR 'assinatura-agente.ps1')
                . (Join-Path $env:LANO_TEST_COLLECTOR 'fila-agente.ps1')
                $conteudo = [IO.File]::ReadAllBytes($env:LANO_TEST_BODY)
                $pedido = Nova-RequisicaoAssinada -PastaProjeto $env:LANO_TEST_ROOT -Computador 'TI' -Conteudo $conteudo
                if ($pedido.Headers.ContainsKey('X-Inventory-Key')) { throw 'Segredo seria transmitido' }
                $resposta = Invoke-WebRequest -UseBasicParsing -Uri $env:LANO_TEST_URL -Method Post -ContentType 'application/json; charset=utf-8' -Body $conteudo -Headers $pedido.Headers -MaximumRedirection 0 -TimeoutSec 5
                $bytes = $resposta.RawContentStream.ToArray()
                Confirmar-RespostaAssinada -Requisicao $pedido -Status $resposta.StatusCode -Conteudo $bytes -Assinatura $resposta.Headers['X-Inventory-Response-Signature']
                $rejeitou = $false
                try { Confirmar-RespostaAssinada -Requisicao $pedido -Status 201 -Conteudo $bytes -Assinatura ('0' * 64) } catch { $rejeitou = $true }
                if (!$rejeitou) { throw 'Confirmacao falsa foi aceita' }
                $fila = Join-Path $env:LANO_TEST_ROOT 'data\pendentes'
                New-Item -ItemType Directory -Path $fila -Force | Out-Null
                [IO.File]::WriteAllBytes((Join-Path $fila 'teste.json'), $conteudo)
                $enviados = Enviar-FilaInventarios -PastaProjeto $env:LANO_TEST_ROOT -Computador 'TI' -UrlApi $env:LANO_TEST_URL -Timeout 5
                if ($enviados -ne 1 -or @(Get-ChildItem -LiteralPath $fila -File).Count -ne 0) { throw 'Fila nao foi confirmada e removida corretamente' }
                Write-Output 'HTTP 201; assinatura da confirmacao validada; confirmacao falsa rejeitada.'
            """
            resultado = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", codigo],
                env={**os.environ, "LANO_TEST_COLLECTOR": str(Path(__file__).resolve().parents[2] / "collector"),
                     "LANO_TEST_ROOT": str(self.pasta), "LANO_TEST_BODY": str(corpo_arquivo),
                     "LANO_TEST_URL": f"http://127.0.0.1:{porta}/api/inventarios"},
                capture_output=True, timeout=15)
            self.assertEqual(resultado.returncode, 0, resultado.stderr.decode(errors="replace"))
            self.assertIn(b"HTTP 201", resultado.stdout)
            self.assertEqual(len(database.listar_historico("TI")), 2)
        finally:
            servidor.should_exit = True
            thread.join(5)
            sock.close()
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
