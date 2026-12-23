"""Integracao destrutiva somente no banco COPIADO e nas portas temporarias 58xxx.

Executar no host: .venv/Scripts/python.exe server/tests/verificar_docker.py
Requer container de validacao separado. Nunca usa as portas de producao.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import http.cookiejar
import io
import json
from pathlib import Path
import time
import urllib.request
import urllib.error
import uuid
import zipfile

from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
from test_comparacao import inventario

API = 'http://127.0.0.1:58000'
AGENTES = 'http://127.0.0.1:58001'
FRONT = 'http://127.0.0.1:55173'


def pedir(path, dados=None, headers=None, base=API, cliente=None, corpo=None):
    cabecalhos = {'Content-Type': 'application/json', 'X-Inventory-UI': '1', **(headers or {})}
    req = urllib.request.Request(base + path, data=corpo if corpo is not None else (
        json.dumps(dados).encode() if dados is not None else None), headers=cabecalhos)
    try:
        with (cliente.open if cliente else urllib.request.urlopen)(req, timeout=30) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


for tentativa in range(40):
    try:
        if pedir('/api/gerenciamento/instaladores')[0] == 401: break
    except urllib.error.URLError:
        pass
    time.sleep(0.25)
else:
    raise RuntimeError('API temporaria nao iniciou com bloqueio de acesso esperado.')
assert pedir('/api/gerenciamento/sessao', headers={'Host': 'fora.invalid'})[0] == 403
for path in ['/api/gerenciamento/instaladores', '/api/computadores']:
    assert pedir(path, base=AGENTES)[0] == 404
with urllib.request.urlopen(FRONT) as r:
    assert b'<title>Invent' in r.read()
cred = json.loads(Path('config/primeiro-acesso.json').read_text(encoding='utf-8-sig'))
cliente = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
status, body, _ = pedir('/api/auth/entrar', {'usuario': cred['usuario'], 'senha': cred['senha']}, cliente=cliente)
assert status == 200, status
csrf = {'X-CSRF-Token': json.loads(body)['csrf']}
try:
    assert pedir('/api/gerenciamento/sessao', cliente=cliente)[0] == 200
    for h in [{'X-Forwarded-For': '127.0.0.1'}, {'Origin': 'http://fora.invalid'}]:
        assert pedir('/api/gerenciamento/sessao', headers=h, cliente=cliente)[0] == 403
    assert pedir('/api/gerenciamento/instaladores', {}, cliente=cliente)[0] == 403
    status, body, _ = pedir('/api/gerenciamento/instaladores', {'titulo': 'Teste isolado Docker', 'limite': 1, 'horas': 1}, csrf, cliente=cliente)
    assert status == 201, (status, body)
    lote = json.loads(body)
    status, body, _ = pedir('/api/gerenciamento/instaladores/' + lote['id'] + '/pacote', headers=csrf, cliente=cliente)
    assert status == 200, (status, body)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(json.loads(body)['conteudo']))) as z:
        config = json.loads(z.read('config/instalacao-lote.json'))
    assert config['servidor'] == 'http://192.168.0.109:8001/api/inventarios'
    privada = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    nome = 'DOCKER-' + uuid.uuid4().hex[:8].upper()
    dados = {'id': uuid.uuid4().hex, 'computador': nome, 'modulo': base64.b64encode(
        privada.public_key().public_numbers().n.to_bytes(384, 'big')).decode(), 'expoente': 'AQAB'}
    def assinada(path, dados, identificador, segredo, instalacao=False):
        corpo = json.dumps(dados).encode(); ts = str(int(time.time())); nonce = uuid.uuid4().hex
        chave = hashlib.sha256(segredo.encode()).digest()
        protocolo = 'LANO-INSTALL-' if instalacao else 'LANO-'
        sig = hmac.new(chave, '\n'.join([protocolo + 'REQUEST-V1', 'POST', path, identificador, ts, nonce,
            hashlib.sha256(corpo).hexdigest()]).encode(), hashlib.sha256).hexdigest()
        prefixo = 'X-Install-' if instalacao else 'X-Inventory-'
        h = dict(zip([prefixo + x for x in (['Id','Time','Nonce','Signature'] if instalacao else
            ['Agent-Id','Timestamp','Nonce','Signature'])], [identificador, ts, nonce, sig]))
        status, body, recebidos = pedir(path, headers=h, base=AGENTES, corpo=corpo)
        assert status == 201, (status, body)
        esperado = hmac.new(chave, '\n'.join([protocolo + 'RESPONSE-V1', sig, nonce, '201', hashlib.sha256(body).hexdigest()]).encode(), hashlib.sha256).hexdigest()
        assert hmac.compare_digest(recebidos[prefixo + 'Response-Signature'], esperado)
        return json.loads(body)
    resposta = assinada('/api/instalacao/registrar', dados, lote['id'], config['segredo'], True)
    individual = json.loads(privada.decrypt(base64.b64decode(resposta['credencialCifrada']),
        padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)))
    def agente(path, dados):
        return assinada(path, dados, individual['agenteId'], individual['chave'])
    coleta = inventario(); coleta['computador']['nome'] = nome
    agente('/api/inventarios', coleta)
    assert pedir('/api/computadores/' + nome + '/apelido', {'apelido': 'Piloto Docker', 'versao': 0}, csrf, cliente=cliente)[0] == 200
    assert pedir('/api/computadores/' + nome + '/limpezas', {'data_limpeza': '2026-12-01', 'observacao': 'Teste isolado', 'versao': 0}, csrf, cliente=cliente)[0] == 200
    with ThreadPoolExecutor(1) as executor:
        espera = executor.submit(agente, '/api/agentes/aguardar', {'versao': 4, 'versaoCodigo': 4})
        time.sleep(1)
        status, body, _ = pedir('/api/computadores/' + nome + '/atualizacao', {}, csrf, cliente=cliente)
        assert status == 202, (status, body)
        pedido = espera.result()['solicitacao']
        assert pedido['id'] == json.loads(body)['id']
    coleta['solicitacaoId'] = pedido['id']
    agente('/api/inventarios', coleta)
    status, body, _ = pedir('/api/computadores/' + nome + '/atualizacao', headers=csrf, cliente=cliente)
    assert status == 200 and json.loads(body)['solicitacao']['estado'] == 'concluido'
    assert pedir('/api/gerenciamento/agentes/versoes', headers=csrf, cliente=cliente)[0] == 200
    print('OK: frontend, JWT/CSRF, origem, LAN isolada, ZIP, cadastro RSA/HMAC, inventario, apelido, limpeza e coleta manual por conexao continua.')
finally:
    assert pedir('/api/auth/sair', {}, csrf, cliente=cliente)[0] == 200
