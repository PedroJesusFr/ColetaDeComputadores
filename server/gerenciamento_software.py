from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict

from gerenciamento import validar_sessao
import software_agentes

router = APIRouter()


class Pedido(BaseModel):
    model_config = ConfigDict(extra='forbid')
    versao: int = Field(strict=True, ge=4)


@router.get('/api/gerenciamento/agentes/versoes')
def listar(request: Request):
    validar_sessao(request)
    return JSONResponse(software_agentes.resumo(), headers={'Cache-Control': 'no-store'})


@router.post('/api/gerenciamento/agentes/publicar')
def publicar(request: Request):
    validar_sessao(request, 'administrar_agentes')
    try:
        return JSONResponse(software_agentes.publicar(), status_code=201, headers={'Cache-Control': 'no-store'})
    except (OSError, ValueError):
        raise HTTPException(status_code=409, detail='Não foi possível publicar. Confira os arquivos do agente no servidor.')


@router.post('/api/computadores/{nome}/atualizacao-agente')
def enviar(nome: str, pedido: Pedido, request: Request):
    validar_sessao(request, 'administrar_agentes')
    try:
        return JSONResponse(software_agentes.solicitar(nome, pedido.versao), status_code=202, headers={'Cache-Control': 'no-store'})
    except ValueError as erro:
        raise HTTPException(status_code=409, detail=str(erro))
