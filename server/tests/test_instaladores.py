"""Cadastro por lote em banco temporario, incluindo cliente PowerShell real."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid
import zipfile

from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
from fastapi import HTTPException
import uvicorn

import test_comparacao as suporte
import suporte_login
import agentes
import database
import http_agentes
import instaladores
import usuarios

RAIZ = database.BASE_DIR


class InstaladoresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rsa = rsa.generate_private_key(public_exponent=65537, key_size=3072)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        for campo, valor in [('DATA_DIR', self.pasta), ('DB_PATH', self.pasta / 'teste.db')]:
            ajuste = patch.object(database, campo, valor); ajuste.start(); self.addCleanup(ajuste.stop)
        database.iniciar_banco()
        suporte_login.configurar(self, self.pasta)
        with database.conectar() as db:
            self.usuario = dict(db.execute('SELECT * FROM usuarios_dashboard').fetchone())
        self.ui = [(b'host', b'127.0.0.1:8000'), (b'x-inventory-ui', b'1')]
        self.headers = suporte_login.login(self.ui)
        self.lote = instaladores.criar('Piloto de testes', 2, 1, self.usuario)
        with zipfile.ZipFile(instaladores.caminho(self.lote['id'])) as z:
            self.config = json.loads(z.read('config/instalacao-lote.json'))
        self.chave = hashlib.sha256(self.config['segredo'].encode()).digest()

    def pedido(self, nome='NOTE-TESTE', identificador=None, privada=None):
        publica = (privada or self.rsa).public_key().public_numbers()
        return {'id': identificador or uuid.uuid4().hex, 'computador': nome,
                'modulo': base64.b64encode(publica.n.to_bytes(384, 'big')).decode(), 'expoente': 'AQAB'}

    def assinar(self, dados, nonce=None):
        corpo = json.dumps(dados).encode()
        ts = str(int(time.time())); nonce = nonce or uuid.uuid4().hex
        sig = instaladores.assinatura(self.chave, '\n'.join(['LANO-INSTALL-REQUEST-V1','POST',
            '/api/instalacao/registrar',self.lote['id'],ts,nonce,hashlib.sha256(corpo).hexdigest()]))
        return (self.lote['id'], ts, nonce, sig, corpo)

    def cadastro(self, dados):
        return instaladores.registrar(*self.assinar(dados))

    def api(self, path, metodo='GET', dados=None, headers=None, **kwargs):
        h = list(self.headers if headers is None else headers)
        if dados is not None: h.append((b'content-type', b'application/json'))
        return asyncio.run(suporte.requisitar(path, metodo, dados=dados, headers=h, **kwargs))

    def test_zip_generico_sem_credenciais_individuais_e_validacao_powershell(self):
        with zipfile.ZipFile(instaladores.caminho(self.lote['id'])) as z:
            self.assertNotIn('config/agent-credentials.json', z.namelist())
            self.assertIn('instalar.ps1', z.namelist())
            self.assertNotIn(self.config['segredo'], json.dumps(instaladores.listar()))
            self.assertEqual(json.loads(z.read('PACOTE.json'))['versao'], 4)
            pasta = self.pasta / 'extraido'; z.extractall(pasta)
        if shutil.which('powershell.exe'):
            resultado = subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',
                str(pasta / 'instalar.ps1'),'-ValidarSomente'], capture_output=True, timeout=30)
            self.assertEqual(resultado.returncode, 0, resultado.stderr.decode(errors='replace'))
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agentes').fetchone()[0], 0)
        baixado = instaladores.baixar(self.lote['id'])
        self.assertEqual(hashlib.sha256(base64.b64decode(baixado['conteudo'])).hexdigest(), self.lote['sha256_zip'])

    def test_cifra_individual_resposta_autenticada_e_retomada_sem_duplicacao(self):
        dados = self.pedido(); args = self.assinar(dados)
        corpo, mac = instaladores.registrar(*args)
        esperado = instaladores.assinatura(self.chave, '\n'.join(['LANO-INSTALL-RESPONSE-V1',args[3],args[2],'201',hashlib.sha256(corpo).hexdigest()]))
        self.assertEqual(mac, esperado)
        resposta = json.loads(corpo)
        cred = json.loads(self.rsa.decrypt(base64.b64decode(resposta['credencialCifrada']),
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)))
        self.assertEqual(cred['computador'], 'NOTE-TESTE'); self.assertNotIn(cred['chave'].encode(), corpo)
        self.assertEqual(self.cadastro(dados)[0], corpo)
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agentes').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT usados FROM lotes_instalacao').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT chave_hash FROM agentes').fetchone()[0], hashlib.sha256(cred['chave'].encode()).hexdigest())
        with self.assertRaises(HTTPException) as erro: instaladores.registrar(*args)
        self.assertEqual(erro.exception.status_code, 409)

    def test_assinatura_modificacao_relogio_e_nonce(self):
        args = list(self.assinar(self.pedido()))
        for indice, valor in [(4, args[4] + b' '), (3, '0' * 64), (1, '1'), (2, 'errado')]:
            alterado = args.copy(); alterado[indice] = valor
            with self.assertRaises(HTTPException) as erro: instaladores.registrar(*alterado)
            self.assertEqual(erro.exception.status_code, 401)

    def test_rejeita_troca_de_identidade_chave_e_nome_existente(self):
        dados = self.pedido(); self.cadastro(dados)
        outro = dict(dados, computador='OUTRO-PC')
        with self.assertRaises(HTTPException) as erro: self.cadastro(outro)
        self.assertEqual(erro.exception.status_code, 409)
        with self.assertRaises(HTTPException) as erro: self.cadastro(self.pedido())
        self.assertEqual(erro.exception.status_code, 409)
        dados['modulo'] = self.pedido(privada=rsa.generate_private_key(public_exponent=65537, key_size=3072))['modulo']
        with self.assertRaises(HTTPException) as erro: self.cadastro(dados)
        self.assertEqual(erro.exception.status_code, 409)
        agentes.registrar_credencial(agentes.gerar_credencial('ANTIGO'))
        with self.assertRaises(HTTPException) as erro: self.cadastro(self.pedido('ANTIGO'))
        self.assertEqual(erro.exception.status_code, 409)

    def test_limite_concorrente_expiracao_e_revogacao(self):
        with database.conectar() as db: db.execute('UPDATE lotes_instalacao SET limite=1')
        def tentar(nome):
            try: self.cadastro(self.pedido(nome)); return 201
            except HTTPException as erro: return erro.status_code
        with ThreadPoolExecutor(2) as executor:
            self.assertEqual(sorted(executor.map(tentar, ['PC-A','PC-B'])), [201, 403])
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agentes').fetchone()[0], 1)
            db.execute('UPDATE lotes_instalacao SET expira_em=1')
        self.assertEqual(tentar('PC-C'), 403)
        with self.assertRaises(LookupError): instaladores.baixar(self.lote['id'])
        with database.conectar() as db: db.execute('UPDATE lotes_instalacao SET expira_em=?', (int(time.time())+100,))
        instaladores.revogar(self.lote['id'], self.usuario)
        self.assertEqual(tentar('PC-C'), 403)
        with database.conectar() as db: self.assertIsNone(db.execute('SELECT revogado_em FROM agentes').fetchone()[0])

    def test_controles_jwt_csrf_perfil_e_separacao_lan(self):
        path = '/api/gerenciamento/instaladores'
        self.assertEqual(self.api(path, headers=self.ui)[0], 401)
        self.assertEqual(self.api(path, 'POST', {}, headers=self.headers[:-1])[0], 403)
        usuarios.criar('operador', suporte_login.SENHA, 'operador')
        self.assertEqual(self.api(path, headers=suporte_login.login(self.ui, 'operador'))[0], 403)
        self.assertEqual(self.api(path, app=http_agentes.app)[0], 404)
        self.assertEqual(self.api('/api/instalacao/registrar', 'POST', {}, headers=[])[0], 404)
        for dados in [{'limite': True}, {'horas': 0}, {'horas': 25}, {'limite': 201}, {'segredo': 'x'}]:
            self.assertEqual(self.api(path, 'POST', dados)[0], 422)
        self.assertEqual(self.api(path, 'POST', {'titulo': 'Outro lote', 'limite': 1, 'horas': 1})[0], 201)
        self.assertEqual(self.api(path + '/' + self.lote['id'] + '/revogar', 'POST')[0], 200)

    def test_endpoint_lan_valida_formato_e_assina_resposta(self):
        lote, ts, nonce, sig, corpo = self.assinar(self.pedido())
        headers = [(b'content-type', b'application/json')] + [(k.encode(),v.encode()) for k,v in
            [('x-install-id',lote),('x-install-time',ts),('x-install-nonce',nonce),('x-install-signature',sig)]]
        kwargs = {'app': http_agentes.app, 'headers': headers, 'client': '192.168.0.50', 'incluir_headers': True}
        status, body, recebidos = asyncio.run(suporte.requisitar('/api/instalacao/registrar','POST',corpo=corpo,**kwargs))
        self.assertEqual(status, 201); self.assertIn(b'x-install-response-signature', recebidos)
        for extra in [[(b'x-forwarded-for',b'1.2.3.4')], [(b'x-install-id',lote.encode())]]:
            self.assertEqual(asyncio.run(suporte.requisitar('/api/instalacao/registrar','POST',corpo=corpo,
                app=http_agentes.app, headers=headers+extra))[0], 401)
        self.assertEqual(asyncio.run(suporte.requisitar('/api/instalacao/registrar','POST',corpo=b'x'*4097,
            app=http_agentes.app, headers=headers))[0], 413)

    @unittest.skipUnless(shutil.which('powershell.exe'), 'Cliente Windows')
    def test_cliente_powershell_real_e_recuperacao_com_chave_persistida(self):
        sock = socket.socket(); sock.bind(('127.0.0.1', 0)); porta = sock.getsockname()[1]
        servidor = uvicorn.Server(uvicorn.Config(http_agentes.app, log_level='error', lifespan='off'))
        thread = threading.Thread(target=servidor.run, kwargs={'sockets': [sock]}, daemon=True); thread.start()
        self.addCleanup(lambda: (setattr(servidor, 'should_exit', True), thread.join(timeout=10), sock.close()))
        prazo = time.monotonic() + 10
        while not servidor.started and time.monotonic() < prazo: time.sleep(0.02)
        self.assertTrue(servidor.started)
        config = dict(self.config, servidor=f'http://127.0.0.1:{porta}/api/inventarios')
        lote = self.pasta / 'lote.json'; lote.write_text(json.dumps(config))
        trabalho = self.pasta / 'cadastro'; trabalho.mkdir()
        script = self.pasta / 'cliente.ps1'
        script.write_text("""param($Fonte,$Lote,$Trabalho)
$ErrorActionPreference = 'Stop'
. $Fonte
$env:COMPUTERNAME = 'NOTE-TESTE'
$config = Get-Content -LiteralPath $Lote -Raw | ConvertFrom-Json
$um = Obter-CadastroInstalacao $config $Trabalho
Remove-Item -LiteralPath (Join-Path $Trabalho 'credencial.json')
$dois = Obter-CadastroInstalacao $config $Trabalho
if ($um.agenteId -cne $dois.agenteId -or $um.chave -cne $dois.chave) { throw 'Retomada criou outra identidade' }
$chave = New-Object byte[] 32
try { Confirmar-RespostaInstalacao $chave ('a'*64) ('b'*32) 201 ([byte[]]@(1)) ('0'*64); throw 'Aceitou resposta falsa' }
catch { if ($_.Exception.Message -ne 'Resposta de cadastro alterada.') { throw } }
Write-Output 'OK: identidade preservada e resposta falsa rejeitada'
""")
        resultado = subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),
            str(RAIZ / 'collector/instalar-unico.ps1'),str(lote),str(trabalho)], capture_output=True, timeout=60)
        self.assertEqual(resultado.returncode, 0, resultado.stderr.decode(errors='replace'))
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agentes').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT usados FROM lotes_instalacao').fetchone()[0], 1)


if __name__ == '__main__': unittest.main()
