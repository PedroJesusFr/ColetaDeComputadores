import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import shutil
import os
import socket
import subprocess
import threading
import time
import unittest
from unittest.mock import patch
import uuid
import zipfile

import test_atualizacoes as suporte
import test_comparacao as asgi
import agentes
import atualizacoes
import controle_agentes
import database
import http_agentes
import software_agentes as software
import executar_servidor


class SoftwareTests(unittest.TestCase):
    sessao = suporte.AtualizacaoTests.sessao
    enviar = suporte.AtualizacaoTests.enviar
    enviar_async = suporte.AtualizacaoTests.enviar_async
    coleta = suporte.AtualizacaoTests.coleta

    def setUp(self):
        suporte.AtualizacaoTests.setUp(self)
        origem = database.BASE_DIR / 'collector'
        self.bootstrap = origem / 'bootstrap-atualizacao.ps1'
        self.fontes = self.pasta / 'fontes'
        (self.fontes / 'collector').mkdir(parents=True)
        for nome in software.ARQUIVOS:
            shutil.copyfile(origem / nome, self.fontes / 'collector' / nome)
        ajuste = patch.object(database, 'BASE_DIR', self.fontes)
        ajuste.start(); self.addCleanup(ajuste.stop)
        espera = patch.object(controle_agentes, 'TEMPO_ESPERA', 0.01)
        espera.start(); self.addCleanup(espera.stop)

    def proxima(self):
        arquivo = self.fontes / 'collector/coletar-inventario.ps1'
        with arquivo.open('ab') as f:
            f.write(b'\n# Uma nova revisao\n')
        return software.publicar()

    def contato(self, cred=None, codigo=4):
        status, dados = self.enviar('/api/agentes/aguardar', {'versao': 4, 'versaoCodigo': codigo}, cred)
        self.assertEqual(status, 201)
        return dados

    def preparar(self):
        software.publicar()
        versao = self.proxima()
        self.contato()
        pedido = software.solicitar('TI', versao['versao'])
        return pedido, versao

    def test_publicacao_imutavel_sem_credenciais_e_reutilizada(self):
        primeiro = software.publicar()
        self.assertEqual(primeiro['versao'], 4)
        corpo = software.caminho(4).read_bytes()
        self.assertEqual(software.publicar(), primeiro)
        with zipfile.ZipFile(io.BytesIO(corpo)) as z:
            self.assertEqual(set(z.namelist()), set(software.ARQUIVOS) | {'manifesto.json'})
            self.assertFalse(any('config' in n or 'bootstrap' in n for n in z.namelist()))
            self.assertEqual(json.loads(z.read('manifesto.json'))['versao'], 4)
        self.assertEqual(self.proxima()['versao'], 5)
        self.assertEqual(software.caminho(4).read_bytes(), corpo)

    def test_gerenciamento_local_com_csrf_e_nao_exposto_a_agentes(self):
        path = '/api/gerenciamento/agentes/publicar'
        status, _ = asyncio.run(asgi.requisitar(path, 'POST', headers=self.ui_headers))
        self.assertEqual(status, 401)
        self.assertEqual(asyncio.run(asgi.requisitar(path, 'POST', headers=self.sessao(), client='192.168.0.50'))[0], 403)
        self.assertEqual(asyncio.run(asgi.requisitar(path, 'POST', app=http_agentes.app))[0], 404)
        self.assertEqual(asyncio.run(asgi.requisitar(path, 'POST', headers=self.sessao()))[0], 201)

    def test_base_antiga_nao_recebe_update_e_downgrade_e_bloqueado(self):
        software.publicar()
        with self.assertRaises(ValueError): software.solicitar('TI', 4)
        self.contato()
        with self.assertRaises(ValueError): software.solicitar('TI', 4)
        with self.assertRaises(ValueError): software.solicitar('TI', 999)
        self.assertEqual(self.enviar('/api/agentes/aguardar', {'versao': 4, 'versaoCodigo': True})[0], 422)

    def test_fluxo_download_assinado_e_confirmacao_de_versao(self):
        pedido, versao = self.preparar()
        self.assertEqual(software.solicitar('TI', 5)['id'], pedido['id'])
        recebido = self.contato()['atualizacao']
        self.assertEqual(recebido['id'], pedido['id'])
        self.assertEqual(recebido['acao'], 'atualizar_agente')
        status, pacote = self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']})
        self.assertEqual(status, 201)
        self.assertEqual(hashlib.sha256(base64.b64decode(pacote['conteudo'])).hexdigest(), versao['sha256'])
        resultado = {'id': pedido['id'], 'estado': 'concluido', 'versaoCodigo': 4}
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', resultado)[0], 422)
        resultado['versaoCodigo'] = 5
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', resultado)[0], 201)
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', resultado)[0], 201)
        self.contato(codigo=5)
        resumo = software.resumo()['agentes'][0]
        self.assertEqual(resumo['versao'], 5)
        self.assertEqual(resumo['atualizacao']['estado'], 'concluido')
        self.assertNotIn('agente_id', resumo)

    def test_coleta_apos_confirmacao_nao_duplica_apos_retentativa(self):
        pedido, _ = self.preparar()
        self.contato()
        dados = {'id':pedido['id'],'estado':'concluido','versaoCodigo':5}
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado',dados)[0],201)
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM solicitacoes_coleta').fetchone()[0],1)
        coleta = self.contato(codigo=5)['solicitacao']
        self.assertIsNotNone(coleta)
        self.assertEqual(self.enviar('/api/inventarios',self.coleta(coleta['id']))[0],201)
        # A confirmacao repetida depois da coleta nao deve criar outro trabalho.
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado',dados)[0],201)
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM solicitacoes_coleta').fetchone()[0],1)

    def test_falha_de_atualizacao_nao_dispara_coleta(self):
        pedido, _ = self.preparar()
        self.contato()
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado',{'id':pedido['id'],'estado':'falhou','versaoCodigo':4})[0],201)
        with database.conectar() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM solicitacoes_coleta').fetchone()[0],0)

    def test_isolamento_revogacao_e_replay(self):
        pedido, _ = self.preparar()
        self.contato()
        outro = agentes.gerar_credencial('OUTRO'); agentes.registrar_credencial(outro)
        self.assertEqual(self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']}, outro)[0], 403)
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', {'id': pedido['id'], 'estado': 'concluido', 'versaoCodigo': 5}, outro)[0], 403)
        nonce = uuid.uuid4().hex
        self.assertEqual(self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']}, nonce=nonce)[0], 201)
        self.assertEqual(self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']}, nonce=nonce)[0], 409)
        agentes.revogar_agente('TI')
        self.assertEqual(self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']})[0], 401)
        self.assertEqual(software.resumo()['agentes'][-1]['atualizacao']['estado'], 'falhou')

    def test_artefato_alterado_no_servidor_nao_e_distribuido(self):
        pedido, versao = self.preparar()
        self.contato()
        software.caminho(versao['versao']).write_bytes(b'arquivo corrompido')
        self.assertEqual(self.enviar('/api/agentes/atualizacao/pacote', {'id': pedido['id']})[0], 422)

    def test_coleta_e_update_nao_sao_entregues_juntos(self):
        pedido, _ = self.preparar()
        coleta = atualizacoes.criar('TI')
        dados = self.contato()
        self.assertEqual(dados['solicitacao']['id'], coleta['id'])
        self.assertIsNone(dados['atualizacao'])
        self.assertIsNone(self.contato()['atualizacao'])
        self.assertEqual(self.enviar('/api/inventarios', self.coleta(coleta['id']))[0], 201)
        self.assertEqual(self.contato()['atualizacao']['id'], pedido['id'])

    def test_entrega_concorrente_nao_repete_pedido(self):
        self.preparar()
        with ThreadPoolExecutor(max_workers=2) as pool:
            respostas = list(pool.map(lambda _: self.contato()['atualizacao'], range(2)))
        self.assertEqual(sum(r is not None for r in respostas), 1)

    def test_falha_timeout_e_confirmacao_tardia(self):
        pedido, _ = self.preparar()
        self.contato()
        with database.conectar() as db:
            db.execute('UPDATE atualizacoes_agente SET expira_em=0 WHERE id=?', (pedido['id'],))
        self.assertEqual(software.resumo()['agentes'][0]['atualizacao']['estado'], 'falhou')
        resultado = {'id': pedido['id'], 'estado': 'concluido', 'versaoCodigo': 5}
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', resultado)[0], 201)
        resultado['estado'] = 'falhou'
        self.assertEqual(self.enviar('/api/agentes/atualizacao/resultado', resultado)[0], 201)
        self.assertEqual(software.resumo()['agentes'][0]['atualizacao']['estado'], 'concluido')

    @unittest.skipUnless(os.name == 'nt', 'Integracao real Windows PowerShell')
    def test_worker_baixa_aplica_reinicia_e_confirma_por_http_assinado(self):
        pedido, _ = self.preparar()
        raiz = self.pasta / 'instalacao'
        for pasta in ['collector','bootstrap','config','data/pendentes']:
            (raiz / pasta).mkdir(parents=True, exist_ok=True)
        for nome in software.ARQUIVOS:
            shutil.copyfile(self.fontes / 'collector' / nome, raiz / 'collector' / nome)
        for nome in ['autenticacao-agente.ps1','transporte-agente.ps1','assinatura-agente.ps1','solicitacoes-agente.ps1']:
            shutil.copyfile(raiz / 'collector' / nome, raiz / 'bootstrap' / nome)
        shutil.copyfile(self.bootstrap, raiz / 'bootstrap/bootstrap-atualizacao.ps1')
        credencial = json.dumps(self.cred).encode()
        (raiz / 'config/agent-credentials.json').write_bytes(credencial)
        (raiz / 'installation.json').write_text(json.dumps({'versao': 4, 'versaoCodigo': 4, 'computador': 'TI', 'agenteId': self.cred['agenteId']}))
        (raiz / 'data/pendentes/preservar.json').write_bytes(b'fila preservada')
        sock = socket.socket(); sock.bind(('127.0.0.1', 0))
        porta = sock.getsockname()[1]
        (raiz / 'config/agent-settings.json').write_text(json.dumps({'servidor': {'url': f'http://127.0.0.1:{porta}/api/inventarios'}, 'agente': {'timeoutSegundos': 5}}))
        # As funcoes do Agendador sao simuladas. O worker, HMAC, download, ZIP,
        # troca de pastas, reinicio do processo e confirmacao usam codigo real.
        (raiz / 'novo-worker.ps1').write_text(r'''
function Start-ScheduledTask { param($TaskName) }
& (Join-Path $env:LANO_TEST_ROOT 'collector\escutar-agente.ps1')
''', encoding='utf-8')
        harness = raiz / 'teste.ps1'
        harness.write_text(r'''
$ErrorActionPreference = 'Stop'
$script:raiz = $env:LANO_TEST_ROOT
$script:novo = $null
$script:habilitadas = @{ 'Lanobrasil Inventory - Coleta'=$true; 'Lanobrasil Inventory - Reenvio'=$false; 'Lanobrasil Inventory - Solicitacoes'=$true }
function Get-ScheduledTask {
 param($TaskName)
 $nome = if ($TaskName -eq 'Lanobrasil Inventory - Solicitacoes') { 'escutar-agente.ps1' } else { 'executar-agente.ps1' }
 return [PSCustomObject]@{ Actions=@([PSCustomObject]@{ Arguments=('-File "' + (Join-Path $script:raiz ('collector\' + $nome)) + '"') }); Principal=[PSCustomObject]@{ UserId='SYSTEM' }; Settings=[PSCustomObject]@{ Enabled=$script:habilitadas[$TaskName] }; State=$(if ($TaskName -eq 'Lanobrasil Inventory - Solicitacoes') { 'Running' } else { 'Ready' }) }
}
function Enable-ScheduledTask { param($TaskName); $script:habilitadas[$TaskName]=$true }
function Disable-ScheduledTask { param($TaskName); $script:habilitadas[$TaskName]=$false }
function Stop-ScheduledTask { param($TaskName); if ($TaskName -eq 'Lanobrasil Inventory - Solicitacoes' -and $script:novo -and !$script:novo.HasExited) { $script:novo.Kill(); $script:novo.WaitForExit() } }
function Start-ScheduledTask {
 param($TaskName)
 if ($TaskName -ne 'Lanobrasil Inventory - Solicitacoes' -or ($script:novo -and !$script:novo.HasExited)) { return }
 $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
 $script:novo = Start-Process -FilePath $ps -ArgumentList @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',('"' + (Join-Path $script:raiz 'novo-worker.ps1') + '"')) -WindowStyle Hidden -PassThru
}
try {
 & (Join-Path $script:raiz 'collector\escutar-agente.ps1')
 . (Join-Path $script:raiz 'bootstrap\bootstrap-atualizacao.ps1')
 Invoke-AtualizacaoAgente $script:raiz
 $estado = Get-Content -LiteralPath (Join-Path $script:raiz 'data\atualizacoes\pendente.json') -Raw | ConvertFrom-Json
 if ($estado.estado -ne 'concluido' -or !$estado.confirmado -or !$script:novo -or $script:novo.HasExited) { throw 'Atualizacao real nao concluiu.' }
} finally { if ($script:novo) { if (!$script:novo.HasExited) { $script:novo.Kill(); $script:novo.WaitForExit() }; $script:novo.Dispose() } }
''', encoding='utf-8')
        config = executar_servidor.configuracoes(None, {'host': '127.0.0.1', 'porta': porta})[-1]
        config.log_level = 'error'; config.access_log = False
        servidor = executar_servidor.Servidor(config)
        thread = threading.Thread(target=lambda: servidor.run(sockets=[sock]), daemon=True)
        thread.start()
        try:
            limite = time.monotonic() + 5
            while not servidor.started and time.monotonic() < limite: time.sleep(.01)
            self.assertTrue(servidor.started)
            with patch.object(controle_agentes, 'TEMPO_ESPERA', 0.2):
                processo = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(harness)],
                    env={**os.environ, 'LANO_TEST_ROOT': str(raiz)}, capture_output=True, timeout=35,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(processo.returncode, 0, processo.stdout.decode(errors='replace') + processo.stderr.decode(errors='replace'))
            self.assertEqual(software.resumo()['agentes'][0]['atualizacao']['estado'], 'concluido')
            self.assertEqual(software.resumo()['agentes'][0]['versao'], 5)
            self.assertEqual((raiz / 'config/agent-credentials.json').read_bytes(), credencial)
            self.assertEqual((raiz / 'data/pendentes/preservar.json').read_bytes(), b'fila preservada')
            self.assertTrue((raiz / 'data/atualizacoes' / pedido['id'] / 'collector-anterior').is_dir())
        finally:
            servidor.should_exit = True
            thread.join(5); sock.close()
            self.assertFalse(thread.is_alive())
