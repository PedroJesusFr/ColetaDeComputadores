
import json
import ipaddress
import os
import re
import secrets

from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler

from database import (
    iniciar_banco,
    salvar_inventario,
    listar_computadores,
    obter_computador,
    listar_historico,
    obter_inventario_historico,
    comparar_inventarios
)
from database import EnvioRepetido, AutorizacaoInvalida, SolicitacaoInvalida
from gerenciamento import router as gerenciamento_router, validar_sessao
from limpezas import router as limpezas_router
from gerenciamento_software import router as software_router
from apelidos import router as apelidos_router
from gerenciamento_instaladores import router as instaladores_router
from agentes import autenticar_agente, possui_cadastro
from assinaturas import verificar_assinatura


# ==========================================
# CONFIGURACOES
# ==========================================

LIMITE_JSON = 256 * 1024  # 256 KB

BASE_DIR = Path(__file__).resolve().parent.parent

CHAVE_PATH = BASE_DIR / "config" / "agent-key.txt"
ARQUIVO_AD = BASE_DIR / "data" / "computadores-ad.json"
COMPUTADOR_LOCAL = os.environ.get("COMPUTERNAME", "").strip().upper()

# A chave antiga pode ser retirada depois da migracao dos agentes locais.
CHAVE_API = (CHAVE_PATH.read_text(encoding="utf-8").strip() or None) if CHAVE_PATH.is_file() else None


# ==========================================
# AUTENTICACAO
# ==========================================

def validar_agente(request: Request, agente_id: str | None, chave_recebida: str | None):
    # O listener HTTPS termina TLS diretamente. Nunca confia em cabecalhos
    # encaminhados para considerar uma conexao segura ou local.
    try:
        local = ipaddress.ip_address(request.client.host).is_loopback
    except (ValueError, AttributeError):
        local = False
    encaminhado = any(
        nome.lower() == "forwarded" or nome.lower().startswith("x-forwarded-")
        for nome in request.headers
    )
    seguro = request.scope.get("scheme") == "https"
    if encaminhado or (not local and not seguro):
        raise HTTPException(status_code=403, detail="Envio remoto exige assinatura individual")

    # A presenca do ID seleciona exclusivamente a autenticacao individual.
    if agente_id is not None:
        computador = autenticar_agente(agente_id, chave_recebida)
        if computador is None:
            raise HTTPException(status_code=401, detail="Agente nao autorizado")
        return computador, False

    if seguro:
        raise HTTPException(status_code=401, detail="HTTPS exige credencial individual")

    if not CHAVE_API or not chave_recebida or not secrets.compare_digest(
        chave_recebida.encode("utf-8"), CHAVE_API.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401,
            detail="Agente nao autorizado"
        )
    return COMPUTADOR_LOCAL, True


# ==========================================
# INICIALIZACAO
# ==========================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    iniciar_banco()
    yield


app = FastAPI(
    title="Lanobrasil Inventory",
    version="0.1.0",
    lifespan=lifespan
)
app.include_router(gerenciamento_router)
app.include_router(limpezas_router)
app.include_router(software_router)
app.include_router(apelidos_router)
app.include_router(instaladores_router)


@app.middleware('http')
async def proteger_consultas_da_empresa(request: Request, call_next):
    # Empresas novas usam login tambem nas consultas. A instalacao legada
    # permanece compativel ate uma migracao explicita de sua politica de acesso.
    if (os.environ.get('LANO_INSTANCE_ID') and request.method in {'GET','HEAD'}
        and request.url.path.startswith('/api/') and request.url.path != '/api/gerenciamento/sessao'):
        try:
            validar_sessao(request)
        except HTTPException as erro:
            return JSONResponse({'detail': erro.detail}, status_code=erro.status_code, headers=erro.headers)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validacao_sem_credenciais(request: Request, erro: RequestValidationError):
    if request.url.path == '/api/auth/entrar':
        return JSONResponse({'detail': 'Confira o usuario e a senha informados.'}, status_code=422,
                            headers={'Cache-Control': 'no-store'})
    return await request_validation_exception_handler(request, erro)


# ==========================================
# STATUS
# ==========================================

@app.get("/")
def inicio():
    return {
        "aplicacao": "Lanobrasil Inventory",
        "status": "online",
        "versao": "0.1.0"
    }


# ==========================================
# CONSULTAS
# ==========================================

@app.get("/api/computadores")
def listar():
    return listar_computadores()


# ==========================================
# CONSULTA ACTIVE DIRECTORY
# ==========================================

@app.get("/api/computadores-ad")
def listar_computadores_ad():
    if not ARQUIVO_AD.is_file():
        raise HTTPException(
            status_code=404,
            detail="Arquivo do Active Directory nao encontrado"
        )

    try:
        with ARQUIVO_AD.open(
            "r",
            encoding="utf-8-sig"
        ) as arquivo:
            dados = json.load(arquivo)

        if (
            not isinstance(dados, dict)
            or not isinstance(dados.get("computadores"), list)
        ):
            raise ValueError(
                "Estrutura do Active Directory invalida"
            )

        return dados

    except (OSError, ValueError, UnicodeError) as erro:
        raise HTTPException(
            status_code=500,
            detail="Falha ao carregar os computadores do AD"
        ) from erro


# ==========================================
# DETALHES DO COMPUTADOR
# ==========================================

@app.get("/api/computadores/{nome}")
def detalhes(nome: str):
    computador = obter_computador(nome)

    if computador is None:
        raise HTTPException(
            status_code=404,
            detail="Computador nao encontrado"
        )

    return computador



# ==========================================
# COMPARAR ULTIMAS COLETAS
# ==========================================

@app.get("/api/computadores/{nome}/comparar")
def consultar_comparacao(nome: str):
    if obter_computador(nome) is None:
        raise HTTPException(
            status_code=404,
            detail="Computador nao encontrado"
        )

    return comparar_inventarios(nome)

# ==========================================
# HISTORICO DE INVENTARIOS
# ==========================================

@app.get("/api/computadores/{nome}/historico")
def consultar_historico(nome: str, limite: int = 50):
    if obter_computador(nome) is None:
        raise HTTPException(
            status_code=404,
            detail="Computador nao encontrado"
        )

    return listar_historico(nome, limite)


@app.get("/api/computadores/{nome}/historico/{historico_id}")
def consultar_coleta_anterior(nome: str, historico_id: int):
    inventario = obter_inventario_historico(
        nome,
        historico_id
    )

    if inventario is None:
        raise HTTPException(
            status_code=404,
            detail="Coleta nao encontrada"
        )

    return inventario


# ==========================================
# RECEBIMENTO DE INVENTARIOS
# ==========================================

@app.post("/api/inventarios", status_code=201)
async def receber_inventario(
    request: Request,
    x_inventory_key: str | None = Header(default=None),
    x_inventory_agent_id: str | None = Header(default=None),
    x_inventory_timestamp: str | None = Header(default=None),
    x_inventory_nonce: str | None = Header(default=None),
    x_inventory_signature: str | None = Header(default=None)
):
    assinado = any(valor is not None for valor in
                   (x_inventory_signature, x_inventory_timestamp, x_inventory_nonce))
    autorizacao = None
    legado = False
    computador_autorizado = None
    if assinado:
        cabecalhos = ("x-inventory-agent-id", "x-inventory-timestamp", "x-inventory-nonce", "x-inventory-signature")
        if (x_inventory_key is not None or request.scope.get("query_string") or
            any(len(request.headers.getlist(campo)) != 1 for campo in cabecalhos)):
            raise HTTPException(status_code=401, detail="Assinatura invalida")
        if any(campo.lower() == "forwarded" or campo.lower().startswith("x-forwarded-") for campo in request.headers):
            raise HTTPException(status_code=403, detail="Encaminhamento nao permitido")
    else:
        computador_autorizado, legado = validar_agente(request, x_inventory_agent_id, x_inventory_key)

    # Verificar tipo de conteudo
    tipo = request.headers.get(
        "content-type", ""
    ).split(";")[0].strip().lower()

    if tipo != "application/json":
        raise HTTPException(
            status_code=415,
            detail="E necessario enviar JSON"
        )

    # Verificar tamanho declarado
    tamanho = request.headers.get("content-length")

    if tamanho:
        try:
            if int(tamanho) > LIMITE_JSON:
                raise HTTPException(
                    status_code=413,
                    detail="Arquivo muito grande"
                )
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Content-Length invalido"
            )

    # Ler conteudo respeitando o limite
    conteudo = bytearray()

    async for parte in request.stream():
        conteudo.extend(parte)

        if len(conteudo) > LIMITE_JSON:
            raise HTTPException(
                status_code=413,
                detail="Arquivo muito grande"
            )

    if assinado:
        autorizacao = verificar_assinatura(
            x_inventory_agent_id, x_inventory_timestamp, x_inventory_nonce,
            x_inventory_signature, request.method, request.url.path, bytes(conteudo)
        )
        if autorizacao is None:
            raise HTTPException(status_code=401, detail="Assinatura invalida ou expirada")
        computador_autorizado = autorizacao.computador

    # Interpretar JSON
    try:
        dados: Any = json.loads(conteudo)
    except (ValueError, UnicodeError):
        raise HTTPException(
            status_code=400,
            detail="JSON invalido"
        )

    if not isinstance(dados, dict):
        raise HTTPException(
            status_code=422,
            detail="Inventario deve ser um objeto"
        )

    computador = dados.get("computador")
    sistema = dados.get("sistema")

    if not isinstance(computador, dict) or not isinstance(
        sistema, dict
    ):
        raise HTTPException(
            status_code=422,
            detail="Estrutura de inventario invalida"
        )

    nome = computador.get("nome")
    nome_so = sistema.get("nome", "")

    if (
        not isinstance(nome, str)
        or not 1 <= len(nome.strip()) <= 63
        or not all(
            c.isascii() and (c.isalnum() or c == "-")
            for c in nome.strip()
        )
        or not isinstance(nome_so, str)
    ):
        raise HTTPException(
            status_code=422,
            detail="Identificacao do computador invalida"
        )

    if nome.strip().upper() != computador_autorizado:
        raise HTTPException(status_code=403, detail="Agente sem permissao para este computador")

    if legado and possui_cadastro(nome):
        raise HTTPException(status_code=401, detail="Este computador exige credencial individual")

    # Salvar no banco
    if "solicitacaoId" in dados and (autorizacao is None or not isinstance(dados["solicitacaoId"], str)
                                   or not re.fullmatch(r"[0-9a-f]{32}", dados["solicitacaoId"])):
        raise HTTPException(status_code=422, detail="Identificador de solicitacao invalido")
    try:
        nome_salvo = salvar_inventario(dados, assinatura=autorizacao)
    except EnvioRepetido:
        raise HTTPException(status_code=409, detail="Envio ja recebido")
    except AutorizacaoInvalida:
        raise HTTPException(status_code=401, detail="Autorizacao expirada ou revogada")
    except SolicitacaoInvalida:
        raise HTTPException(status_code=409, detail="Solicitacao nao corresponde a esta coleta")

    resultado = {
        "mensagem": "Inventario recebido",
        "computador": nome_salvo
    }
    if autorizacao is not None:
        resposta = JSONResponse(status_code=201, content=resultado)
        resposta.headers["X-Inventory-Response-Signature"] = autorizacao.assinar_resposta(201, resposta.body)
        return resposta
    return resultado
