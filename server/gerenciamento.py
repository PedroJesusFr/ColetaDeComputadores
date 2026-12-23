"""Login local por JWT e autorizacao das requisicoes humanas do dashboard."""
import ipaddress
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict

import autenticacao_dashboard as auth
import atualizacoes

router = APIRouter()
ORIGENS = {'http://127.0.0.1:5173','http://localhost:5173','http://127.0.0.1:8000','http://localhost:8000'}


def origens_permitidas():
    if not os.environ.get('LANO_INSTANCE_ID'):
        return ORIGENS
    portas = [int(os.environ.get('LANO_DASHBOARD_PORT', '5173')), int(os.environ.get('LANO_API_PORT', '8000'))]
    if any(not 1 <= p <= 65535 for p in portas):
        raise RuntimeError('Porta local invalida')
    return {f'http://{host}:{porta}' for host in ['127.0.0.1', 'localhost'] for porta in portas}


def validar_local(request):
    try:
        local = ipaddress.ip_address(request.client.host).is_loopback
    except (ValueError, AttributeError):
        local = False
    if (not local or request.headers.get('host') not in {'127.0.0.1:8000','localhost:8000'}
        or request.headers.get('x-inventory-ui') != '1'
        or len(request.headers.getlist('host')) != 1 or len(request.headers.getlist('x-inventory-ui')) != 1
        or len(request.headers.getlist('origin')) > 1
        or request.headers.get('origin') not in origens_permitidas() | {None}
        or request.headers.get('sec-fetch-site') not in {None,'same-origin','none'}
        or any(h.lower() == 'forwarded' or h.lower().startswith('x-forwarded-') for h in request.headers)):
        raise HTTPException(status_code=403, detail='Gerenciamento disponivel somente no dashboard local')


def validar_sessao(request, permissao=None):
    validar_local(request)
    return auth.autorizar(request, permissao)[0]


class Credenciais(BaseModel):
    model_config = ConfigDict(extra='forbid')
    usuario: str = Field(strict=True, min_length=2, max_length=64)
    senha: str = Field(strict=True, min_length=1, max_length=128)


def resposta_sessao(usuario, claims):
    return JSONResponse({'usuario': usuario, 'csrf': auth.csrf(claims['jti']), 'expira_em': claims['exp']},
                        headers={'Cache-Control': 'no-store'})


@router.post('/api/auth/entrar')
def entrar(credenciais: Credenciais, request: Request):
    validar_local(request)
    try:
        token, claims, usuario = auth.entrar(credenciais.usuario, credenciais.senha)
    except ValueError:
        raise HTTPException(status_code=401, detail='Usuario ou senha incorretos.')
    resposta = resposta_sessao(usuario, claims)
    # HTTP permanece limitado ao loopback. Secure exige transporte HTTPS.
    resposta.set_cookie(auth.COOKIE, token, max_age=auth.DURACAO, httponly=True, samesite='strict', path='/api')
    return resposta


@router.get('/api/gerenciamento/sessao')
def sessao(request: Request):
    validar_local(request)
    usuario, claims = auth.autenticar(request, conferir_csrf=False)
    return resposta_sessao(usuario, claims)


@router.post('/api/auth/sair')
def sair(request: Request):
    validar_local(request)
    usuario, claims = auth.autorizar(request)
    auth.sair(usuario, claims)
    resposta = JSONResponse({'saiu': True}, headers={'Cache-Control': 'no-store'})
    resposta.delete_cookie(auth.COOKIE, path='/api', httponly=True, samesite='strict')
    resposta.delete_cookie('lano_inventory_ui', path='/api')
    return resposta


@router.post('/api/computadores/{nome}/atualizacao', status_code=202)
def solicitar(nome: str, request: Request):
    usuario = validar_sessao(request, 'coletar')
    try:
        dados = atualizacoes.criar(nome, solicitante=usuario['id'])
    except LookupError:
        raise HTTPException(status_code=404, detail='Computador nao encontrado')
    except ValueError as erro:
        raise HTTPException(status_code=409, detail=str(erro))
    return JSONResponse(dados, status_code=202, headers={'Cache-Control': 'no-store'})


@router.get('/api/computadores/{nome}/atualizacao')
def status(nome: str, request: Request):
    validar_sessao(request)
    try:
        return JSONResponse(atualizacoes.consultar(nome), headers={'Cache-Control': 'no-store'})
    except ValueError:
        raise HTTPException(status_code=404, detail='Computador nao encontrado')
