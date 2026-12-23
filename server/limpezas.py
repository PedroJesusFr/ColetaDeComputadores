"""Registro manual de limpeza, sem alterar inventarios nem executar agentes."""

from datetime import date, datetime, timedelta, timezone
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import database
from agentes import normalizar_computador
from gerenciamento import validar_sessao

router = APIRouter()


def hoje():
    return datetime.now(timezone(timedelta(hours=-3))).date()


class Registro(BaseModel):
    model_config = ConfigDict(extra='forbid')
    data_limpeza: str = Field(strict=True, pattern=r'^\d{4}-\d{2}-\d{2}$')
    observacao: str = Field(default='', strict=True, max_length=300)
    versao: int = Field(strict=True, ge=0)


def conhecido(db, nome):
    for tabela, campo in (('computadores', 'nome'), ('agentes', 'computador'), ('historico_limpezas', 'computador')):
        if db.execute(f'SELECT 1 FROM {tabela} WHERE {campo}=?', (nome,)).fetchone():
            return True
    try:
        ad = json.loads((database.DATA_DIR / 'computadores-ad.json').read_text(encoding='utf-8-sig'))
        return any(isinstance(pc, dict) and str(pc.get('nome', '')).upper() == nome for pc in ad.get('computadores', []))
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def listar():
    with database.conectar() as db:
        return [dict(row) for row in db.execute('''SELECT h.* FROM historico_limpezas h
            WHERE h.id=(SELECT MAX(a.id) FROM historico_limpezas a WHERE a.computador=h.computador)
            ORDER BY h.computador''')]


def historico(nome):
    nome = normalizar_computador(nome)
    with database.conectar() as db:
        if not conhecido(db, nome):
            raise LookupError()
        return [dict(row) for row in db.execute('''SELECT * FROM historico_limpezas
            WHERE computador=? ORDER BY id DESC LIMIT 20''', (nome,))]


def salvar(nome, registro):
    nome = normalizar_computador(nome)
    data_limpeza = date.fromisoformat(registro.data_limpeza)
    if data_limpeza > hoje():
        raise ValueError('A data da última limpeza não pode estar no futuro.')
    with database.conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        if not conhecido(db, nome):
            raise LookupError()
        anterior = db.execute('SELECT * FROM historico_limpezas WHERE computador=? ORDER BY id DESC LIMIT 1', (nome,)).fetchone()
        if registro.versao != (anterior['id'] if anterior else 0):
            raise RuntimeError('O registro foi alterado em outra aba. Recarregue os dados antes de salvar.')
        observacao = registro.observacao.strip()
        if anterior and anterior['data_limpeza'] == registro.data_limpeza and anterior['observacao'] == observacao:
            return dict(anterior)
        cursor = db.execute('''INSERT INTO historico_limpezas(computador,data_limpeza,observacao,registrado_em)
            VALUES (?,?,?,?)''', (nome, registro.data_limpeza, observacao, datetime.now(timezone.utc).isoformat()))
        return dict(db.execute('SELECT * FROM historico_limpezas WHERE id=?', (cursor.lastrowid,)).fetchone())


@router.get('/api/limpezas')
def resumo(request: Request):
    validar_sessao(request)
    return JSONResponse({'registros': listar(), 'hoje': hoje().isoformat()}, headers={'Cache-Control': 'no-store'})


@router.get('/api/computadores/{nome}/limpezas')
def consultar(nome: str, request: Request):
    validar_sessao(request)
    try:
        return JSONResponse({'historico': historico(nome)}, headers={'Cache-Control': 'no-store'})
    except (ValueError, LookupError):
        raise HTTPException(status_code=404, detail='Computador não encontrado.')


@router.post('/api/computadores/{nome}/limpezas')
def registrar(nome: str, registro: Registro, request: Request):
    validar_sessao(request, 'editar_limpeza')
    try:
        return JSONResponse(salvar(nome, registro), headers={'Cache-Control': 'no-store'})
    except LookupError:
        raise HTTPException(status_code=404, detail='Computador não encontrado.')
    except ValueError as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except RuntimeError as erro:
        raise HTTPException(status_code=409, detail=str(erro))
