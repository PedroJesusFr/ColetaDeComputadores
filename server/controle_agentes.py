"""Endpoints de polling autenticados. Nenhum comando ou URL vem da solicitacao."""

import json
import re
import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

import atualizacoes
import software_agentes
from avisos_agentes import inscrever
from assinaturas import verificar_assinatura
from database import EnvioRepetido, AutorizacaoInvalida

router = APIRouter()
TEMPO_ESPERA = 20


async def autorizar(request):
    campos = ("x-inventory-agent-id", "x-inventory-timestamp", "x-inventory-nonce", "x-inventory-signature")
    if ("x-inventory-key" in request.headers or request.scope.get("query_string")
        or any(len(request.headers.getlist(c)) != 1 for c in campos)
        or any(c.lower() == "forwarded" or c.lower().startswith("x-forwarded-") for c in request.headers)):
        raise HTTPException(status_code=401, detail="Assinatura obrigatoria")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="JSON obrigatorio")
    corpo = bytearray()
    async for parte in request.stream():
        corpo.extend(parte)
        if len(corpo) > 4096:
            raise HTTPException(status_code=413, detail="Pedido muito grande")
    auth = verificar_assinatura(*(request.headers[c] for c in campos), request.method, request.url.path, bytes(corpo))
    if auth is None:
        raise HTTPException(status_code=401, detail="Assinatura invalida ou expirada")
    try:
        dados = json.loads(corpo)
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=400, detail="JSON invalido")
    if not isinstance(dados, dict):
        raise HTTPException(status_code=422, detail="Objeto JSON obrigatorio")
    return auth, dados


def responder(auth, funcao):
    try:
        dados = funcao()
    except EnvioRepetido:
        raise HTTPException(status_code=409, detail="Pedido repetido")
    except AutorizacaoInvalida:
        raise HTTPException(status_code=401, detail="Credencial expirada ou revogada")
    except LookupError:
        raise HTTPException(status_code=403, detail="Solicitacao nao pertence ao agente")
    except ValueError:
        raise HTTPException(status_code=422, detail="Resultado invalido")
    resposta = JSONResponse(dados, status_code=201, headers={"Cache-Control": "no-store"})
    resposta.headers["X-Inventory-Response-Signature"] = auth.assinar_resposta(201, resposta.body)
    return resposta


@router.post("/api/agentes/consultar")
async def consultar(request: Request):
    auth, dados = await autorizar(request)
    if set(dados) != {"versao"} or type(dados["versao"]) is not int or dados["versao"] != 2:
        raise HTTPException(status_code=422, detail="Versao do agente invalida")
    return responder(auth, lambda: {"solicitacao": atualizacoes.retirar(auth)})


@router.post("/api/agentes/resultado")
async def resultado(request: Request):
    auth, dados = await autorizar(request)
    if (set(dados) != {"solicitacaoId", "erro"} or not isinstance(dados["solicitacaoId"], str)
        or not re.fullmatch(r"[0-9a-f]{32}", dados["solicitacaoId"])):
        raise HTTPException(status_code=422, detail="Resultado invalido")
    return responder(auth, lambda: atualizacoes.falhar(auth, dados["solicitacaoId"], dados["erro"]))


@router.post('/api/agentes/aguardar')
async def aguardar(request: Request):
    auth, dados = await autorizar(request)
    antigo = set(dados) == {'versao'} and type(dados['versao']) is int and dados['versao'] == 3
    novo = (set(dados) == {'versao', 'versaoCodigo'} and type(dados['versao']) is int and dados['versao'] == 4
            and type(dados['versaoCodigo']) is int and 4 <= dados['versaoCodigo'] <= 1000000000)
    if not antigo and not novo:
        raise HTTPException(status_code=422, detail='Versao do agente invalida')
    def retirar(nova):
        coleta = atualizacoes.retirar(auth, versao=dados['versao'], nova_requisicao=nova)
        resposta = {'solicitacao': coleta}
        if novo:
            resposta['atualizacao'] = software_agentes.contato_e_retirar(auth, dados['versaoCodigo'], pode_retirar=coleta is None)
        return resposta
    # Inscreve antes de olhar a fila para nao perder um clique durante a conexao.
    with inscrever(auth.computador) as evento:
        inicial = await asyncio.to_thread(responder, auth,
            lambda: retirar(True))
        inicial_dados = json.loads(inicial.body)
        if inicial_dados['solicitacao'] is not None or inicial_dados.get('atualizacao') is not None:
            return inicial
        try:
            await asyncio.wait_for(evento.wait(), timeout=TEMPO_ESPERA)
        except TimeoutError:
            pass
        return await asyncio.to_thread(responder, auth,
            lambda: retirar(False))


@router.post('/api/agentes/atualizacao/pacote')
async def pacote_atualizacao(request: Request):
    auth, dados = await autorizar(request)
    if (set(dados) != {'id'} or not isinstance(dados['id'], str) or not re.fullmatch('[0-9a-f]{32}', dados['id'])):
        raise HTTPException(status_code=422, detail='Identificador invalido')
    return await asyncio.to_thread(responder, auth, lambda: software_agentes.pacote(auth, dados['id']))


@router.post('/api/agentes/atualizacao/resultado')
async def resultado_atualizacao(request: Request):
    auth, dados = await autorizar(request)
    if (set(dados) != {'id','estado','versaoCodigo'} or not isinstance(dados['id'], str)
        or not re.fullmatch('[0-9a-f]{32}', dados['id']) or dados['estado'] not in ('concluido','falhou')
        or type(dados['versaoCodigo']) is not int or not 4 <= dados['versaoCodigo'] <= 1000000000):
        raise HTTPException(status_code=422, detail='Resultado invalido')
    return responder(auth, lambda: software_agentes.resultado(auth, dados['id'], dados['estado'], dados['versaoCodigo']))
