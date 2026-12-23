"""Regressões com SQLite temporário; nunca grava no banco do ambiente."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import database
import main


def inventario():
    return {
        "computador": {"nome": "TI", "fabricante": "ASUS", "modelo": "PC"},
        "sistema": {"nome": "Windows 11 Pro", "versao": "10.0", "arquitetura": "64 bits"},
        "processadores": [{"modelo": "Ryzen", "nucleos": 8, "threads": 16}],
        "memoria": {"totalGB": 32, "modulos": [
            {"capacidadeGB": 16, "fabricante": "A", "velocidadeMHz": 2666, "tipoSMBIOS": 26},
            {"capacidadeGB": 16, "fabricante": "B", "velocidadeMHz": 2666, "tipoSMBIOS": 26},
        ]},
        "discos": [{"modelo": "SSD", "tamanhoGB": 931.51, "interface": "SCSI", "serial": "123"}],
        "unidades": [{"letra": "C:", "totalGB": 930, "livreGB": 400}],
        "placaMae": {"fabricante": "ASUS", "modelo": "A520"},
        "bios": {"versao": "3636", "serial": "ABC"},
        "coletadoEm": "2026-11-27T11:00:03-03:00",
    }


async def requisitar(path, method="GET", dados=None, headers=None, client="127.0.0.1", scheme="http", app=None,
                     corpo=None, incluir_headers=False, query=b""):
    """Executa a aplicação ASGI completa sem servidor ou dependências extras."""
    body = corpo if corpo is not None else (json.dumps(dados).encode() if dados is not None else b"")
    messages = []
    recebido = False

    async def receive():
        nonlocal recebido
        if recebido:
            await asyncio.Event().wait()
        recebido = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        messages.append(message)

    await (app or main.app)({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": scheme, "path": path,
        "raw_path": path.encode(), "query_string": query,
        "root_path": "", "headers": headers or [],
        "server": ("testserver", 80), "client": (client, 1234),
    }, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    content = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    if incluir_headers:
        resposta_headers = next(m["headers"] for m in messages if m["type"] == "http.response.start")
        return status, content, dict(resposta_headers)
    return status, json.loads(content)


class ComparacaoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db_patch = patch.object(database, "DB_PATH", Path(temp.name) / "inventory.db")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        local_patch = patch.object(main, "COMPUTADOR_LOCAL", "TI")
        local_patch.start()
        self.addCleanup(local_patch.stop)
        chave_patch = patch.object(main, "CHAVE_API", "chave-ficticia-dos-testes")
        chave_patch.start()
        self.addCleanup(chave_patch.stop)
        database.iniciar_banco()
        self.antes = inventario()
        self.depois = deepcopy(self.antes)
        self.depois["coletadoEm"] = "2026-11-30T14:02:27-03:00"

    def comparar(self):
        database.salvar_inventario(self.antes)
        database.salvar_inventario(self.depois)
        status, result = asyncio.run(requisitar("/api/computadores/TI/comparar"))
        self.assertEqual(status, 200)
        self.assertTrue(result["comparavel"])
        return result

    def test_identicos_ignoram_data_e_preservam_historico(self):
        result = self.comparar()
        self.assertFalse(result["houve_alteracoes"])
        self.assertEqual(result["total_alteracoes"], 0)
        self.assertEqual(len(database.listar_historico("TI")), 2)
        self.assertEqual(database.obter_computador("TI"), self.depois)
        self.assertEqual(result["coleta_anterior"]["id"], 1)
        self.assertEqual(result["coleta_atual"]["id"], 2)

    def test_ram_alterada(self):
        self.depois["memoria"]["totalGB"] = 48
        self.depois["memoria"]["modulos"][0]["capacidadeGB"] = 32
        change, = self.comparar()["alteracoes"]
        self.assertEqual(change["componente"], "Memoria RAM")
        self.assertEqual(change["antes"]["totalGB"], 32)
        self.assertEqual(change["depois"]["totalGB"], 48)

    def test_disco_interno_adicionado(self):
        self.depois["discos"].append({"modelo": "SSD 2", "serial": "456"})
        change, = self.comparar()["alteracoes"]
        self.assertEqual(change["componente"], "Discos")
        self.assertEqual(change["tipo"], "configuracao")
        self.assertEqual(len(change["depois"]), 2)

    def test_disco_interno_removido(self):
        self.depois["discos"] = []
        change, = self.comparar()["alteracoes"]
        self.assertEqual(change["componente"], "Discos")
        self.assertEqual(change["depois"], [])

    def test_serial_identifica_substituicao_de_disco(self):
        self.depois["discos"][0]["serial"] = "novo"
        self.assertEqual(self.comparar()["alteracoes"][0]["componente"], "Discos")

    def test_usb_conectado_e_desconectado(self):
        for interface in ("USB", "SCSI"):
            for removido in (False, True):
                with self.subTest(interface=interface, removido=removido):
                    self.antes = inventario()
                    self.depois = deepcopy(self.antes)
                    target = self.antes if removido else self.depois
                    target["discos"].append({"modelo": "External USB Device", "interface": interface})
                    change, = self.comparar()["alteracoes"]
                    self.assertEqual(change["componente"], "Discos USB externos")
                    self.assertEqual(change["tipo"], "periferico_usb")

    def test_ordem_dos_componentes_nao_importa(self):
        for key in ("discos", "processadores"):
            extra = deepcopy(self.antes[key][0])
            extra["modelo"] = "Outro"
            self.antes[key].append(extra)
            self.depois[key] = list(reversed(self.antes[key]))
        self.depois["memoria"]["modulos"].reverse()
        self.assertFalse(self.comparar()["houve_alteracoes"])

    def test_modulos_duplicados_preservam_quantidade(self):
        self.antes["memoria"]["modulos"] = [self.antes["memoria"]["modulos"][0]] * 2
        self.depois = deepcopy(self.antes)
        self.depois["memoria"]["modulos"].pop()
        self.assertTrue(self.comparar()["houve_alteracoes"])

    def test_espaco_livre_nao_importa(self):
        self.depois["unidades"][0]["livreGB"] = 123
        self.assertFalse(self.comparar()["houve_alteracoes"])

    def test_outros_componentes_monitorados(self):
        for key, field, value, label in (
            ("processadores", "modelo", "Novo CPU", "Processadores"),
            ("sistema", "versao", "11.0", "Sistema operacional"),
            ("computador", "modelo", "Outro PC", "Computador"),
            ("placaMae", "modelo", "B550", "Placa-mae"),
            ("bios", "versao", "4000", "BIOS"),
        ):
            with self.subTest(componente=label):
                self.depois = deepcopy(self.antes)
                target = self.depois[key][0] if key == "processadores" else self.depois[key]
                target[field] = value
                change, = self.comparar()["alteracoes"]
                self.assertEqual(change["componente"], label)

    def test_somente_uma_coleta(self):
        database.salvar_inventario(self.antes)
        status, result = asyncio.run(requisitar("/api/computadores/TI/comparar"))
        self.assertEqual(status, 200)
        self.assertFalse(result["comparavel"])
        self.assertEqual(result["alteracoes"], [])

    def test_computador_inexistente(self):
        status, result = asyncio.run(requisitar("/api/computadores/INEXISTENTE/comparar"))
        self.assertEqual(status, 404)
        self.assertEqual(result["detail"], "Computador nao encontrado")

    def test_nome_normalizado(self):
        self.comparar()
        status, result = asyncio.run(requisitar("/api/computadores/ti/comparar"))
        self.assertEqual(status, 200)
        self.assertEqual(result["computador"], "TI")

    def test_compara_apenas_duas_ultimas_recebidas(self):
        database.salvar_inventario(self.antes)
        self.antes["bios"]["versao"] = "4000"
        self.depois = deepcopy(self.antes)
        result = self.comparar()
        self.assertFalse(result["houve_alteracoes"])
        self.assertEqual(result["coleta_anterior"]["id"], 2)
        self.assertEqual(result["coleta_atual"]["id"], 3)

    def test_rotas_existentes_e_openapi(self):
        self.comparar()
        for path in ("/", "/api/computadores", "/api/computadores/TI",
                     "/api/computadores/TI/historico", "/api/computadores/TI/historico/1"):
            with self.subTest(path=path):
                self.assertEqual(asyncio.run(requisitar(path))[0], 200)
        status, schema = asyncio.run(requisitar("/openapi.json"))
        self.assertEqual(status, 200)
        self.assertIn("/api/computadores/{nome}/comparar", schema["paths"])

    def test_post_autenticado_preserva_coletas_identicas(self):
        for _ in range(2):
            status, _ = asyncio.run(requisitar("/api/inventarios", "POST", self.antes, [
                (b"content-type", b"application/json"),
                (b"x-inventory-key", main.CHAVE_API.encode()),
            ]))
            self.assertEqual(status, 201)
        self.assertEqual(len(database.listar_historico("TI")), 2)

    def test_post_sem_autenticacao_nao_grava(self):
        status, _ = asyncio.run(requisitar("/api/inventarios", "POST", self.antes))
        self.assertEqual(status, 401)
        self.assertEqual(database.listar_computadores(), [])

    def test_migracao_idempotente_preserva_inventario_existente(self):
        with database.conectar() as db:
            db.execute("INSERT INTO computadores (nome, inventario) VALUES (?, ?)",
                       ("TI", json.dumps(self.antes)))
        database.iniciar_banco()
        database.iniciar_banco()
        self.assertEqual(len(database.listar_historico("TI")), 1)
        self.assertEqual(database.obter_inventario_historico("TI", 1), self.antes)

    def test_erro_na_transacao_faz_rollback(self):
        with self.assertRaises(RuntimeError):
            with database.conectar() as db:
                db.execute("INSERT INTO computadores (nome, inventario) VALUES (?, ?)",
                           ("TI", json.dumps(self.antes)))
                raise RuntimeError("Falha simulada")
        self.assertEqual(database.listar_computadores(), [])


if __name__ == "__main__":
    unittest.main()
