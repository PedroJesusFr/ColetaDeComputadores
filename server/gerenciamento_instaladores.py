from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from gerenciamento import validar_sessao
import instaladores

router = APIRouter()
router_registro = APIRouter()


class NovoLote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    titulo: str = Field(default='Instalação de computadores', min_length=1, max_length=80)
    limite: int = Field(default=50, strict=True, ge=1, le=200)
    horas: int = Field(default=8, strict=True, ge=1, le=24)


@router.get('/api/gerenciamento/instaladores')
def listar(request: Request):
    validar_sessao(request, 'administrar_agentes')
    return JSONResponse({'lotes': instaladores.listar()}, headers={'Cache-Control': 'no-store'})


@router.post('/api/gerenciamento/instaladores')
def criar(dados: NovoLote, request: Request):
    usuario = validar_sessao(request, 'administrar_agentes')
    try:
        return JSONResponse(instaladores.criar(dados.titulo, dados.limite, dados.horas, usuario), status_code=201, headers={'Cache-Control': 'no-store'})
    except (ValueError, OSError, KeyError):
        raise HTTPException(status_code=409, detail='Não foi possível preparar o instalador. Confira os arquivos do agente e a entrada LAN.')


@router.get('/api/gerenciamento/instaladores/{identificador}/pacote')
def pacote(identificador: str, request: Request):
    validar_sessao(request, 'administrar_agentes')
    try:
        return JSONResponse(instaladores.baixar(identificador), headers={'Cache-Control': 'no-store'})
    except LookupError:
        raise HTTPException(status_code=404, detail='Lote indisponível ou expirado.')
    except (ValueError, OSError):
        raise HTTPException(status_code=409, detail='O ZIP do instalador está indisponível.')


@router.post('/api/gerenciamento/instaladores/{identificador}/revogar')
def revogar(identificador: str, request: Request):
    usuario = validar_sessao(request, 'administrar_agentes')
    try:
        instaladores.revogar(identificador, usuario)
    except LookupError:
        raise HTTPException(status_code=404, detail='Lote não encontrado.')
    return JSONResponse({'revogado': True}, headers={'Cache-Control': 'no-store'})


@router_registro.post('/api/instalacao/registrar')
async def registrar(request: Request):
    campos = ['x-install-id','x-install-time','x-install-nonce','x-install-signature']
    if (request.scope.get('query_string') or any(len(request.headers.getlist(c)) != 1 for c in campos)
        or any(c.lower() == 'forwarded' or c.lower().startswith('x-forwarded-') for c in request.headers)):
        raise HTTPException(status_code=401, detail='Autorizacao de lote obrigatoria.')
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(status_code=415, detail='JSON obrigatorio.')
    corpo = bytearray()
    async for parte in request.stream():
        corpo.extend(parte)
        if len(corpo) > 4096:
            raise HTTPException(status_code=413, detail='Pedido muito grande.')
    from starlette.concurrency import run_in_threadpool
    resposta, assinatura = await run_in_threadpool(instaladores.registrar, *(request.headers[c] for c in campos), bytes(corpo))
    from fastapi.responses import Response
    return Response(resposta, status_code=201, media_type='application/json',
                    headers={'Cache-Control': 'no-store', 'X-Install-Response-Signature': assinatura})
