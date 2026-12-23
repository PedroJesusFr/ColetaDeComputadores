import asyncio
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import test_comparacao as suporte
import agentes
import database
import executar_servidor
import https_app
import main
import preparar_https


class HttpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # CA e chaves efemeras, confiadas somente pelo SSLContext deste teste.
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.raiz = Path(cls.temp.name)
        cls.openssl = preparar_https.localizar_openssl()
        cls.ca_key = cls.raiz / "test-ca-key.pem"
        cls.ca = cls.raiz / "test-ca.pem"
        preparar_https.salvar_novo(cls.ca_key, preparar_https.executar_openssl(
            cls.openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"))
        config = cls.raiz / "request.cnf"
        config.write_text("[req]\ndistinguished_name=dn\n[dn]\n", encoding="ascii")
        preparar_https.salvar_novo(cls.ca, preparar_https.executar_openssl(
            cls.openssl, "req", "-new", "-x509", "-key", cls.ca_key, "-days", "2",
            "-config", config, "-subj", "/CN=Inventory-Test-Only",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign"))
        cls.chave, cls.csr = preparar_https.preparar("localhost", cls.raiz / "server", cls.openssl)
        cls.certificado = cls.raiz / "server.pem"
        cls.expirado = cls.raiz / "expired.pem"
        for certificado, validade, serial in (
            (cls.certificado, ["-days", "2"], "1"),
            (cls.expirado, ["-not_before", "20200101000000Z", "-not_after", "20210101000000Z"], "2"),
        ):
            preparar_https.salvar_novo(certificado, preparar_https.executar_openssl(
                cls.openssl, "x509", "-req", "-in", cls.csr, "-CA", cls.ca, "-CAkey", cls.ca_key,
                "-set_serial", serial, *validade, "-copy_extensions", "copy"))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for objeto, campo, valor in ((database, "DB_PATH", self.pasta / "inventory.db"),
                                     (database, "DATA_DIR", self.pasta),
                                     (main, "COMPUTADOR_LOCAL", "TI"),
                                     (main, "CHAVE_API", "chave-ficticia-dos-testes")):
            alteracao = patch.object(objeto, campo, valor)
            alteracao.start()
            self.addCleanup(alteracao.stop)
        database.iniciar_banco()
        self.credencial = agentes.gerar_credencial("TI")
        agentes.registrar_credencial(self.credencial)
        self.headers = [(b"content-type", b"application/json"),
                        (b"x-inventory-agent-id", self.credencial["agenteId"].encode()),
                        (b"x-inventory-key", self.credencial["chave"].encode())]

    def requisitar(self, path="/api/inventarios", method="POST", scheme="https", headers=None, nome="TI"):
        dados = suporte.inventario() if method == "POST" else None
        if dados:
            dados["computador"]["nome"] = nome
        return asyncio.run(suporte.requisitar(path, method, dados,
            self.headers if headers is None else headers, client="192.168.0.50",
            scheme=scheme, app=https_app.app))

    def iniciar_tls(self, certificado=None):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
        tls = {"host": "127.0.0.1", "porta": porta,
               "certificado": str(certificado or self.certificado), "chavePrivada": str(self.chave)}
        config = executar_servidor.configuracoes(tls)[1]
        config.access_log = False
        config.log_level = "critical"
        servidor = executar_servidor.Servidor(config)
        erros = []

        def executar():
            try:
                servidor.run(sockets=[sock])
            except BaseException as erro:
                erros.append(erro)

        thread = threading.Thread(target=executar, daemon=True)

        def parar():
            servidor.should_exit = True
            thread.join(5)
            sock.close()
            self.assertFalse(thread.is_alive(), "Listener temporario nao encerrou")
            self.assertEqual(erros, [])

        thread.start()
        self.addCleanup(parar)
        limite = time.monotonic() + 5
        while not servidor.started and thread.is_alive() and time.monotonic() < limite:
            time.sleep(0.01)
        self.assertTrue(servidor.started, "Listener temporario nao iniciou")
        return porta, config

    def test_agente_remoto_https_envia_somente_o_proprio_inventario(self):
        self.assertEqual(self.requisitar()[0], 201)
        self.assertEqual(self.requisitar(nome="OUTRO")[0], 403)
        self.assertEqual(len(database.listar_historico("TI")), 1)
        self.assertIsNone(database.obter_computador("OUTRO"))

    def test_https_rejeita_chave_compartilhada_e_sem_credencial(self):
        for headers in ([], [(b"x-inventory-key", b"chave-ficticia-dos-testes")]):
            self.assertEqual(self.requisitar(headers=headers)[0], 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_listener_rejeita_http_inclusive_saude(self):
        self.assertEqual(self.requisitar(scheme="http")[0], 403)
        self.assertEqual(self.requisitar("/health", "GET", "http")[0], 403)

    def test_encaminhamento_nao_simula_https(self):
        headers = self.headers + [(b"x-forwarded-proto", b"https")]
        self.assertEqual(self.requisitar(scheme="http", headers=headers)[0], 403)
        self.assertEqual(self.requisitar(headers=headers)[0], 403)

    def test_https_nao_expoe_consultas_docs_ou_cadastro(self):
        self.assertEqual(self.requisitar("/health", "GET")[0], 200)
        for path in ("/api/computadores", "/api/computadores/TI", "/api/computadores-ad",
                     "/docs", "/openapi.json", "/api/agentes"):
            with self.subTest(path=path):
                self.assertEqual(self.requisitar(path, "GET")[0], 404)

    def test_configuracao_sem_https_preserva_http_local(self):
        self.assertIsNone(executar_servidor.carregar_https(self.pasta / "inexistente.json"))
        configs = executar_servidor.configuracoes(None)
        self.assertEqual(len(configs), 1)
        self.assertEqual((configs[0].host, configs[0].port, configs[0].proxy_headers), ("127.0.0.1", 8000, False))

    def test_configuracao_invalida_nao_degrada_para_http(self):
        arquivo = self.pasta / "settings.json"
        valido = {"habilitado": True, "host": "127.0.0.1", "porta": 8443,
                  "certificado": str(self.certificado), "chavePrivada": str(self.chave)}
        for alteracao in ({"habilitado": "true"}, {"porta": 8000}, {"porta": 0},
                          {"certificado": "arquivo-inexistente"}, {"host": "nome-invalido"}):
            arquivo.write_text(json.dumps({"https": {**valido, **alteracao}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                executar_servidor.carregar_https(arquivo)
        arquivo.write_text(json.dumps({"https": {**valido, "chavePrivada": str(self.ca_key)}}), encoding="utf-8")
        with self.assertRaises(ssl.SSLError):
            executar_servidor.carregar_https(arquivo)

    def test_csr_contem_nome_uso_servidor_e_chave_nao_e_sobrescrita(self):
        texto = preparar_https.executar_openssl(self.openssl, "req", "-in", self.csr, "-text", "-noout")
        self.assertIn(b"DNS:localhost", texto)
        self.assertIn(b"TLS Web Server Authentication", texto)
        original = self.chave.read_bytes()
        with self.assertRaises(FileExistsError):
            preparar_https.preparar("localhost", self.chave.parent, self.openssl)
        self.assertEqual(self.chave.read_bytes(), original)
        with self.assertRaises(ValueError):
            preparar_https.preparar("nome/indevido", self.pasta / "invalido", self.openssl)

    def test_handshake_real_com_cadeia_e_nome_validados_e_post_autenticado(self):
        porta, config = self.iniciar_tls()
        self.assertEqual(config.ssl.minimum_version, ssl.TLSVersion.TLSv1_2)
        contexto = ssl.create_default_context(cafile=str(self.ca))
        contexto.maximum_version = ssl.TLSVersion.TLSv1_2
        with urllib.request.urlopen(f"https://localhost:{porta}/health", context=contexto, timeout=5) as resposta:
            self.assertEqual(resposta.status, 200)
        dados = json.dumps(suporte.inventario()).encode()
        headers = {"Content-Type": "application/json", "X-Inventory-Agent-Id": self.credencial["agenteId"],
                   "X-Inventory-Key": self.credencial["chave"]}
        request = urllib.request.Request(f"https://localhost:{porta}/api/inventarios", data=dados, headers=headers)
        with urllib.request.urlopen(request, context=contexto, timeout=5) as resposta:
            self.assertEqual(resposta.status, 201)
        self.assertEqual(len(database.listar_historico("TI")), 1)

    def test_cadeia_nao_confiavel_e_nome_incorreto_sao_rejeitados(self):
        porta, _ = self.iniciar_tls()
        for host, contexto in (("localhost", ssl.create_default_context()),
                               ("127.0.0.1", ssl.create_default_context(cafile=str(self.ca)))):
            with self.subTest(host=host):
                with self.assertRaises(urllib.error.URLError) as erro:
                    urllib.request.urlopen(f"https://{host}:{porta}/health", context=contexto, timeout=5)
                self.assertIsInstance(erro.exception.reason, ssl.SSLCertVerificationError)

    def test_certificado_expirado_e_rejeitado(self):
        porta, _ = self.iniciar_tls(self.expirado)
        contexto = ssl.create_default_context(cafile=str(self.ca))
        with self.assertRaises(urllib.error.URLError) as erro:
            urllib.request.urlopen(f"https://localhost:{porta}/health", context=contexto, timeout=5)
        self.assertIsInstance(erro.exception.reason, ssl.SSLCertVerificationError)
        self.assertEqual(erro.exception.reason.verify_code, 10)

    def test_dois_listeners_reais_compartilham_ciclo_de_vida(self):
        configs = executar_servidor.configuracoes({"host": "127.0.0.1", "porta": 0,
            "certificado": str(self.certificado), "chavePrivada": str(self.chave)})
        configs[0].port = 0
        original = executar_servidor.Servidor
        instancias = []

        def criar(config):
            servidor = original(config)
            instancias.append(servidor)
            return servidor

        async def verificar():
            tarefa = asyncio.create_task(executar_servidor.servir({}))
            try:
                limite = time.monotonic() + 5
                while (len(instancias) < 2 or not all(s.started for s in instancias)) and time.monotonic() < limite:
                    await asyncio.sleep(0.01)
                self.assertEqual(len(instancias), 2)
                self.assertTrue(all(s.started for s in instancias))
                portas = [s.servers[0].sockets[0].getsockname()[1] for s in instancias]

                def consultar():
                    with urllib.request.urlopen(f"http://127.0.0.1:{portas[0]}/", timeout=5) as resposta:
                        self.assertEqual(resposta.status, 200)
                    contexto = ssl.create_default_context(cafile=str(self.ca))
                    with urllib.request.urlopen(f"https://localhost:{portas[1]}/health", context=contexto, timeout=5) as resposta:
                        self.assertEqual(resposta.status, 200)

                await asyncio.to_thread(consultar)
            finally:
                for servidor in instancias:
                    servidor.should_exit = True
                await asyncio.wait_for(tarefa, timeout=5)

        with patch.object(executar_servidor, "configuracoes", return_value=configs), patch.object(executar_servidor, "Servidor", side_effect=criar):
            asyncio.run(verificar())
        self.assertTrue(all(servidor.should_exit for servidor in instancias))

    @unittest.skipUnless(os.name == "nt", "Validacao nativa do Windows PowerShell")
    def test_powershell_rejeita_certificado_sem_confianca(self):
        porta, _ = self.iniciar_tls()
        comando = """
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            try {
                Invoke-RestMethod -Uri $env:LANO_TLS_TEST_URL -TimeoutSec 5 -ErrorAction Stop | Out-Null
                exit 1
            } catch [Net.WebException] {
                if ($_.Exception.Status -in @([Net.WebExceptionStatus]::TrustFailure, [Net.WebExceptionStatus]::SecureChannelFailure)) { exit 0 }
                exit 2
            }
        """
        resultado = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando],
                                  env={**os.environ, "LANO_TLS_TEST_URL": f"https://localhost:{porta}/health"},
                                  capture_output=True, timeout=15)
        self.assertEqual(resultado.returncode, 0, "PowerShell nao rejeitou o certificado como esperado")

    def test_supervisor_encerra_ambos_quando_um_listener_falha(self):
        instancias = []

        class Falso:
            def __init__(self, config):
                self.started = True
                self.should_exit = False
                self.falha = config
                instancias.append(self)

            async def serve(self):
                if self.falha:
                    raise RuntimeError("Falha simulada de listener")
                while not self.should_exit:
                    await asyncio.sleep(0.001)

        with patch.object(executar_servidor, "configuracoes", return_value=[False, True]), patch.object(executar_servidor, "Servidor", Falso):
            with self.assertRaisesRegex(RuntimeError, "Falha simulada"):
                asyncio.run(asyncio.wait_for(executar_servidor.servir({}), timeout=2))
        self.assertTrue(all(instancia.should_exit for instancia in instancias))


if __name__ == "__main__":
    unittest.main()
