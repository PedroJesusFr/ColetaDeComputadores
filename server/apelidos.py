"""Nomes de exibicao exclusivos do dashboard, sem renomear identidades reais."""
from datetime import datetime, timezone
import unicodedata

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from agentes import normalizar_computador
from autenticacao_dashboard import auditar
from database import conectar
from gerenciamento import validar_sessao
from limpezas import conhecido

router = APIRouter()


class Registro(BaseModel):
    model_config = ConfigDict(extra='forbid')
    apelido: str = Field(strict=True, max_length=80)
    versao: int = Field(strict=True, ge=0)


def listar():
    with conectar() as db:
        return [dict(row) for row in db.execute('SELECT * FROM apelidos_computadores ORDER BY computador')]


def salvar(nome, registro, usuario):
    nome = normalizar_computador(nome)
    if any(unicodedata.category(c) in {'Cc','Cs','Cf'} for c in registro.apelido):
        raise ValueError('O apelido não pode conter quebras de linha ou caracteres invisíveis.')
    apelido = registro.apelido.strip()
    with conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        anterior = db.execute('SELECT * FROM apelidos_computadores WHERE computador=?', (nome,)).fetchone()
        if not anterior and not conhecido(db, nome):
            raise LookupError()
        if registro.versao != (anterior['versao'] if anterior else 0):
            raise RuntimeError('O apelido foi alterado em outra aba. Abra a edição novamente para carregar o registro atual.')
        if anterior and anterior['apelido'] == apelido:
            return dict(anterior)
        versao = registro.versao + 1
        db.execute('''INSERT INTO apelidos_computadores VALUES (?,?,?,?) ON CONFLICT(computador)
            DO UPDATE SET apelido=excluded.apelido,versao=excluded.versao,atualizado_em=excluded.atualizado_em''',
            (nome, apelido, versao, datetime.now(timezone.utc).isoformat()))
        auditar(db, usuario['id'], 'alterar_apelido', nome)
        return dict(db.execute('SELECT * FROM apelidos_computadores WHERE computador=?', (nome,)).fetchone())


@router.get('/api/apelidos')
def resumo(request: Request):
    validar_sessao(request)
    return JSONResponse({'apelidos': listar()}, headers={'Cache-Control': 'no-store'})


@router.post('/api/computadores/{nome}/apelido')
def registrar(nome: str, registro: Registro, request: Request):
    usuario = validar_sessao(request, 'editar_apelido')
    try:
        return JSONResponse(salvar(nome, registro, usuario), headers={'Cache-Control': 'no-store'})
    except LookupError:
        raise HTTPException(status_code=404, detail='Computador não encontrado.')
    except ValueError as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except RuntimeError as erro:
        raise HTTPException(status_code=409, detail=str(erro))
