import asyncio
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_comparacao as suporte
import agentes
import database
import gerenciar_agentes
import main


class AgentesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for objeto, atributo, valor in (
            (database, "DB_PATH", self.pasta / "inventory.db"),
            (database, "DATA_DIR", self.pasta),
            (main, "COMPUTADOR_LOCAL", "TI"),
            (main, "CHAVE_API", "chave-ficticia-dos-testes"),
        ):
            alteracao = patch.object(objeto, atributo, valor)
            alteracao.start()
            self.addCleanup(alteracao.stop)
        database.iniciar_banco()
        self.credencial = agentes.gerar_credencial("TI")

    def enviar(self, credencial=None, nome="TI", client="127.0.0.1", extra=None):
        dados = suporte.inventario()
        dados["computador"]["nome"] = nome
        if credencial is None:
            headers = [(b"x-inventory-key", main.CHAVE_API.encode())]
        else:
            headers = [(b"x-inventory-agent-id", credencial["agenteId"].encode()),
                       (b"x-inventory-key", credencial["chave"].encode())]
        headers.append((b"content-type", b"application/json"))
        headers.extend(extra or [])
        return asyncio.run(suporte.requisitar("/api/inventarios", "POST", dados, headers, client))

    def test_credencial_individual_so_envia_o_proprio_computador(self):
        agentes.registrar_credencial(self.credencial)
        self.assertEqual(self.enviar(self.credencial, " ti ")[0], 201)
        self.assertEqual(self.enviar(self.credencial, "FINANCEIRO")[0], 403)
        self.assertIsNone(database.obter_computador("FINANCEIRO"))
        self.assertEqual(len(database.listar_historico("TI")), 1)

    def test_chave_de_outro_agente_e_rejeitada(self):
        agentes.registrar_credencial(self.credencial)
        outra = agentes.gerar_credencial("ESTACAO")
        agentes.registrar_credencial(outra)
        misturada = {**self.credencial, "chave": outra["chave"]}
        self.assertEqual(self.enviar(misturada)[0], 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_id_errado_nao_faz_fallback_para_chave_compartilhada(self):
        self.credencial["chave"] = main.CHAVE_API
        self.assertEqual(self.enviar(self.credencial)[0], 401)

    def test_id_vazio_nao_faz_fallback(self):
        self.assertEqual(self.enviar(extra=[(b"x-inventory-agent-id", b"")])[0], 401)

    def test_chaves_e_ids_malformados_nao_geram_erro_interno(self):
        agentes.registrar_credencial(self.credencial)
        for campo, valor in (("chave", ""), ("chave", "curta"), ("agenteId", "'; DROP TABLE agentes;--")):
            with self.subTest(campo=campo, valor=valor):
                invalida = {**self.credencial, campo: valor}
                self.assertEqual(self.enviar(invalida)[0], 401)
        self.assertIsNone(agentes.autenticar_agente(self.credencial["agenteId"], "á" * 43))

    def test_revogacao_bloqueia_individual_e_legado(self):
        agentes.registrar_credencial(self.credencial)
        self.assertTrue(agentes.revogar_agente("ti"))
        self.assertFalse(agentes.revogar_agente("TI"))
        self.assertEqual(self.enviar(self.credencial)[0], 401)
        self.assertEqual(self.enviar()[0], 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_rotacao_invalida_antiga_e_reativa_revogado(self):
        agentes.registrar_credencial(self.credencial)
        agentes.revogar_agente("TI")
        nova = agentes.gerar_credencial("TI")
        agentes.registrar_credencial(nova, substituir=True)
        self.assertEqual(self.enviar(self.credencial)[0], 401)
        self.assertEqual(self.enviar(nova)[0], 201)
        self.assertEqual(len(agentes.listar_agentes()), 1)

    def test_banco_e_listagem_nao_expoem_chaves(self):
        agentes.registrar_credencial(self.credencial)
        with database.conectar() as db:
            registro = dict(db.execute("SELECT * FROM agentes").fetchone())
        self.assertEqual(len(registro["chave_hash"]), 64)
        self.assertNotIn(self.credencial["chave"], json.dumps(registro))
        self.assertNotIn("chave_hash", agentes.listar_agentes()[0])

    def test_legado_fica_restrito_ao_computador_local(self):
        self.assertEqual(self.enviar()[0], 201)
        self.assertEqual(self.enviar(nome="ESTACAO")[0], 403)

    def test_legado_nao_contorna_cadastro_individual(self):
        agentes.registrar_credencial(self.credencial)
        self.assertEqual(self.enviar()[0], 401)

    def test_individual_funciona_com_legado_desabilitado(self):
        agentes.registrar_credencial(self.credencial)
        with patch.object(main, "CHAVE_API", None):
            self.assertEqual(self.enviar(self.credencial)[0], 201)
            status, _ = asyncio.run(suporte.requisitar("/api/inventarios", "POST", suporte.inventario(), [
                (b"content-type", b"application/json"), (b"x-inventory-key", b"chave-antiga"),
            ]))
            self.assertEqual(status, 401)

    def test_recebimento_remoto_ainda_bloqueado(self):
        agentes.registrar_credencial(self.credencial)
        for credencial in (None, self.credencial):
            self.assertEqual(self.enviar(credencial, client="192.168.0.50")[0], 403)
            self.assertEqual(self.enviar(credencial, extra=[(b"x-forwarded-for", b"127.0.0.1")])[0], 403)
            self.assertEqual(self.enviar(credencial, extra=[(b"forwarded", b"for=127.0.0.1")])[0], 403)
        self.assertEqual(database.listar_computadores(), [])

    def test_loopback_ipv6_e_aceito(self):
        self.assertEqual(self.enviar(client="::1")[0], 201)

    def test_migracao_nao_altera_cadastros_e_coletas(self):
        agentes.registrar_credencial(self.credencial)
        self.assertEqual(self.enviar(self.credencial)[0], 201)
        antes = agentes.listar_agentes()
        database.iniciar_banco()
        database.iniciar_banco()
        self.assertEqual(agentes.listar_agentes(), antes)
        self.assertEqual(len(database.listar_historico("TI")), 1)
        self.assertEqual(self.enviar(self.credencial)[0], 201)

    def test_cadastro_duplicado_nao_troca_chave(self):
        agentes.registrar_credencial(self.credencial)
        with self.assertRaises(ValueError):
            agentes.registrar_credencial(agentes.gerar_credencial("TI"))
        self.assertEqual(self.enviar(self.credencial)[0], 201)

    def test_exportacao_funciona_sem_imprimir_segredo(self):
        saida = self.pasta / "credencial.json"
        console = io.StringIO()
        with redirect_stdout(console):
            self.assertEqual(gerenciar_agentes.executar(["criar", "TI", "--saida", str(saida)]), 0)
        credencial = json.loads(saida.read_text(encoding="utf-8"))
        self.assertNotIn(credencial["chave"], console.getvalue())
        self.assertEqual(self.enviar(credencial)[0], 201)

    def test_exportacao_nao_sobrescreve_arquivo_nem_cadastra(self):
        saida = self.pasta / "credencial.json"
        saida.write_text("preservar", encoding="utf-8")
        with self.assertRaises(OSError):
            gerenciar_agentes.provisionar("TI", saida)
        self.assertEqual(saida.read_text(encoding="utf-8"), "preservar")
        self.assertEqual(agentes.listar_agentes(), [])

    def test_falha_de_exportacao_nao_rotaciona(self):
        agentes.registrar_credencial(self.credencial)
        with patch.object(gerenciar_agentes, "criar_arquivo_protegido", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                gerenciar_agentes.provisionar("TI", self.pasta / "nova.json", substituir=True)
        self.assertEqual(self.enviar(self.credencial)[0], 201)

    def test_falha_de_cadastro_remove_credencial_exportada(self):
        agentes.registrar_credencial(self.credencial)
        saida = self.pasta / "duplicada.json"
        with self.assertRaises(ValueError):
            gerenciar_agentes.provisionar("TI", saida)
        self.assertFalse(saida.exists())
        self.assertEqual(self.enviar(self.credencial)[0], 201)

    def test_cli_listar_e_revogar_nao_expoe_hash(self):
        agentes.registrar_credencial(self.credencial)
        console = io.StringIO()
        with redirect_stdout(console), redirect_stderr(console):
            self.assertEqual(gerenciar_agentes.executar(["listar"]), 0)
            self.assertEqual(gerenciar_agentes.executar(["revogar", "TI"]), 0)
            self.assertEqual(gerenciar_agentes.executar(["revogar", "INEXISTENTE"]), 1)
        self.assertNotIn(self.credencial["chave"], console.getvalue())
        self.assertNotIn("chave_hash", console.getvalue())

    @unittest.skipUnless(os.name == "nt", "DACL especifica do Windows")
    def test_arquivo_exportado_tem_acl_restrita_desde_criacao(self):
        saida = self.pasta / "protegida.json"
        gerenciar_agentes.provisionar("TI", saida)
        comando = """
            $acl = Get-Acl -LiteralPath $env:LANO_TEST_CREDENTIAL
            $permitidos = @('S-1-5-18', 'S-1-5-32-544', [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
            $indevidos = @($acl.Access | Where-Object {
                $_.IsInherited -or
                $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -notin $permitidos
            })
            if (!$acl.AreAccessRulesProtected -or $indevidos.Count -gt 0 -or $acl.Access.Count -eq 0) { exit 1 }
        """
        resultado = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando],
                                  env={**os.environ, "LANO_TEST_CREDENTIAL": str(saida)},
                                  capture_output=True)
        self.assertEqual(resultado.returncode, 0, "ACL exportada concede acesso alem do permitido")


if __name__ == "__main__":
    unittest.main()
