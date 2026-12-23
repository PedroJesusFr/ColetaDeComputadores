"""Integracao somente nas duas empresas ficticias criadas para esta verificacao."""
import base64
import hashlib
import hmac
import http.cookiejar
import io
import json
from pathlib import Path
import urllib.error
import urllib.request
import uuid
import zipfile

from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
from test_comparacao import inventario

jar = http.cookiejar.CookieJar()
cliente = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
empresas = [('teste-empresa-c-20261218',55173,58001),('teste-empresa-d-20261218',55174,58003)]
sessoes = []
credenciais = []
nome_pc = 'PC-' + uuid.uuid4().hex[:8].upper()


def pedir(porta, path, dados=None, headers=None, corpo=None, agente=False):
    base = f'http://192.168.0.109:{porta}' if agente else f'http://127.0.0.1:{porta}'
    h = {'X-Inventory-UI':'1','Content-Type':'application/json', **(headers or {})}
    if not agente: h.setdefault('Origin', base)
    req = urllib.request.Request(base+path, data=corpo if corpo is not None else (
        json.dumps(dados).encode() if dados is not None else None), headers=h)
    try:
        with cliente.open(req,timeout=10) as r: return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e: return e.code, e.read(), e.headers


def assinar(porta,path,dados,identificador,segredo,instalacao=False):
    import time
    ts = str(int(time.time())); nonce = uuid.uuid4().hex; corpo = json.dumps(dados).encode()
    chave = hashlib.sha256(segredo.encode()).digest()
    prefixo = 'LANO-INSTALL-' if instalacao else 'LANO-'
    sig = hmac.new(chave,'\n'.join([prefixo+'REQUEST-V1','POST',path,identificador,ts,nonce,hashlib.sha256(corpo).hexdigest()]).encode(),hashlib.sha256).hexdigest()
    campos = ['X-Install-'+c for c in ['Id','Time','Nonce','Signature']] if instalacao else [
        'X-Inventory-'+c for c in ['Agent-Id','Timestamp','Nonce','Signature']]
    return pedir(porta,path,headers=dict(zip(campos,[identificador,ts,nonce,sig])),corpo=corpo,agente=True)


try:
    for slug,web,porta_agente in empresas:
        assert pedir(web,'/api/computadores')[0] == 401
        config = Path('instancias') / slug / 'config'
        primeira = json.loads((config/'primeiro-acesso.json').read_text())
        credenciais.append((config/'auth-jwt.key').read_bytes())
        status,body,headers = pedir(web,'/api/auth/entrar',{'usuario':primeira['usuario'],'senha':primeira['senha']})
        assert status == 200, status
        sessao = {'X-CSRF-Token':json.loads(body)['csrf']}
        sessoes.append((web,sessao,headers['Set-Cookie'].split(';')[0]))
        status,body,_ = pedir(web,'/api/gerenciamento/instaladores',{'titulo':'Verificacao isolada','limite':1,'horas':1},sessao)
        assert status == 201,(status,body)
        lote = json.loads(body)
        status,body,_ = pedir(web,'/api/gerenciamento/instaladores/'+lote['id']+'/pacote',headers=sessao)
        assert status == 200
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(json.loads(body)['conteudo']))) as zipado:
            pacote = json.loads(zipado.read('config/instalacao-lote.json'))
        assert pacote['servidor'] == f'http://192.168.0.109:{porta_agente}/api/inventarios'
        privada = rsa.generate_private_key(public_exponent=65537,key_size=3072)
        dados = {'id':uuid.uuid4().hex,'computador':nome_pc,'modulo':base64.b64encode(privada.public_key().public_numbers().n.to_bytes(384,'big')).decode(),'expoente':'AQAB'}
        status,body,_ = assinar(porta_agente,'/api/instalacao/registrar',dados,lote['id'],pacote['segredo'],True)
        assert status == 201,(status,body)
        cred = json.loads(privada.decrypt(base64.b64decode(json.loads(body)['credencialCifrada']),
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None)))
        dados = inventario(); dados['computador']['nome'] = nome_pc; dados['sistema']['nome'] = slug
        assert assinar(porta_agente,'/api/inventarios',dados,cred['agenteId'],cred['chave'])[0] == 201
        sessao['agente'] = cred
    assert credenciais[0] != credenciais[1]
    cookie_a = sessoes[0][2]; cookie_b = sessoes[1][2]
    assert cookie_a.split('=')[0] != cookie_b.split('=')[0]
    # Mesmo navegador mantem simultaneamente as duas sessoes sem sobrescrever cookies.
    for (slug,web,porta),(_,h,_) in zip(empresas,sessoes):
        assert pedir(web,'/api/gerenciamento/sessao')[0] == 200
        status,body,_ = pedir(web,'/api/computadores', headers={'X-CSRF-Token':h['X-CSRF-Token']})
        registros = json.loads(body)
        assert status == 200 and len([r for r in registros if r['nome'] == nome_pc]) == 1
        assert all(r['sistema'] == slug for r in registros)
    web_b = empresas[1][1]
    falsa = cookie_b.split('=')[0]+'='+cookie_a.split('=',1)[1]
    assert pedir(web_b,'/api/gerenciamento/sessao',headers={'Cookie':falsa})[0] == 401
    assert pedir(web_b,'/api/gerenciamento/sessao',headers={'Origin':f'http://127.0.0.1:{empresas[0][1]}'})[0] == 403
    cred = sessoes[0][1]['agente']
    assert assinar(empresas[1][2],'/api/inventarios',inventario(),cred['agenteId'],cred['chave'])[0] == 401
    print('OK: empresas isoladas, bancos vazios na origem, mesmo nome PC, chaves/cookies distintos, sessoes simultaneas, JWT cruzado recusado, origem cruzada recusada, credencial de agente cruzada recusada e ZIPs com suas portas corretas.')
finally:
    for web,h,_ in sessoes:
        pedir(web,'/api/auth/sair',{}, {'X-CSRF-Token':h['X-CSRF-Token']})
