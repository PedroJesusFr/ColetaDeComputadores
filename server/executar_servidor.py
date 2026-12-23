"""Mantem a API local e os listeners explicitamente configurados dos agentes."""

import asyncio
from contextlib import contextmanager
import ipaddress
import json
import os
from pathlib import Path
import signal
import ssl

import uvicorn

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "server-settings.json"


def carregar_http_agentes(caminho=CONFIG_PATH):
    caminho = Path(caminho)
    if not caminho.exists():
        return None
    dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    if not isinstance(dados, dict):
        raise ValueError("Configuracao do servidor deve ser um objeto")
    http = dados.get("httpAgentes", {})
    if not isinstance(http, dict) or type(http.get("habilitado", False)) is not bool:
        raise ValueError("Configuracao HTTP invalida")
    if not http.get("habilitado", False):
        return None
    host = http.get("host", "127.0.0.1")
    ipaddress.ip_address(host)
    porta = http.get("porta", 8001)
    if type(porta) is not int or not 1 <= porta <= 65535 or porta == 8000:
        raise ValueError("Porta HTTP invalida ou em conflito com a API local")
    return {"host": host, "porta": porta}


def carregar_https(caminho=CONFIG_PATH):
    caminho = Path(caminho)
    if not caminho.exists():
        return None
    dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    if not isinstance(dados, dict):
        raise ValueError("Configuracao do servidor deve ser um objeto")
    tls = dados.get("https", {})
    if not isinstance(tls, dict) or type(tls.get("habilitado", False)) is not bool:
        raise ValueError("Configuracao HTTPS invalida")
    if not tls.get("habilitado", False):
        return None
    host = tls.get("host", "127.0.0.1")
    ipaddress.ip_address(host)
    porta = tls.get("porta", 8443)
    if type(porta) is not int or not 1 <= porta <= 65535 or porta == 8000:
        raise ValueError("Porta HTTPS invalida ou em conflito com a API local")
    caminhos = {}
    for campo in ("certificado", "chavePrivada"):
        valor = tls.get(campo)
        if not isinstance(valor, str) or not valor:
            raise ValueError("Certificado e chave privada sao obrigatorios")
        arquivo = Path(valor)
        if not arquivo.is_absolute():
            arquivo = BASE_DIR / arquivo
        if not arquivo.is_file():
            raise ValueError("Arquivo de certificado ou chave nao encontrado")
        caminhos[campo] = str(arquivo.resolve())
    # Falha antes de abrir qualquer listener se certificado/chave nao combinam.
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    contexto.load_cert_chain(caminhos["certificado"], caminhos["chavePrivada"])
    return {"host": host, "porta": porta, **caminhos}


class Servidor(uvicorn.Server):
    @contextmanager
    def capture_signals(self):
        # Um unico tratador controla os dois listeners no mesmo processo.
        yield


def configuracoes(tls, http_agentes=None):
    configs = [uvicorn.Config("main:app", host="127.0.0.1", port=8000, proxy_headers=False)]
    if tls:
        config = uvicorn.Config("https_app:app", host=tls["host"], port=tls["porta"],
                                proxy_headers=False, ssl_certfile=tls["certificado"],
                                ssl_keyfile=tls["chavePrivada"], ssl_version=ssl.PROTOCOL_TLS_SERVER)
        config.load()
        config.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
        configs.append(config)
    if http_agentes:
        if tls and tls["porta"] == http_agentes["porta"]:
            raise ValueError("Os listeners dos agentes nao podem usar a mesma porta")
        # O endereco anunciado aos PCs continua no config. Dentro do container,
        # o bind usa sua propria interface; o Compose restringe a publicacao LAN.
        host = "0.0.0.0" if os.environ.get("LANO_CONTAINER") == "1" else http_agentes["host"]
        configs.append(uvicorn.Config("http_agentes:app", host=host,
                                      port=http_agentes["porta"], proxy_headers=False))
    return configs


async def servir(tls, http_agentes=None):
    servidores = [Servidor(config) for config in configuracoes(tls, http_agentes)]
    anteriores = {}

    def encerrar(*_):
        for servidor in servidores:
            servidor.should_exit = True

    for numero in (signal.SIGINT, signal.SIGTERM):
        anteriores[numero] = signal.signal(numero, encerrar)
    tarefas = [asyncio.create_task(servidor.serve()) for servidor in servidores]
    try:
        await asyncio.wait(tarefas, return_when=asyncio.FIRST_COMPLETED)
    finally:
        encerrar()
        resultados = await asyncio.gather(*tarefas, return_exceptions=True)
        for numero, tratador in anteriores.items():
            signal.signal(numero, tratador)
    for resultado in resultados:
        if isinstance(resultado, BaseException):
            raise resultado
    if not all(servidor.started for servidor in servidores):
        raise RuntimeError("Um dos listeners nao iniciou")


if __name__ == "__main__":
    asyncio.run(servir(carregar_https(), carregar_http_agentes()))
