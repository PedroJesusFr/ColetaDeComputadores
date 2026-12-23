"""Supervisiona API e frontend: se qualquer processo falhar, reinicia o container."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import signal
import sqlite3
import sys

ROOT = Path('/app')


def validar_instalacao(raiz=ROOT):
    for arquivo in ['data/inventory.db', 'config/auth-jwt.key', 'config/server-settings.json']:
        if not (raiz / arquivo).is_file():
            raise RuntimeError(f'Volume existente obrigatorio: {arquivo}')
    config = json.loads((raiz / 'config/server-settings.json').read_text(encoding='utf-8-sig'))
    identificador = os.environ.get('LANO_INSTANCE_ID', '')
    if config.get('empresa') and not identificador:
        raise RuntimeError('Configure o identificador desta empresa no ambiente do Compose.')
    if identificador:
        empresa = config.get('empresa', {})
        if empresa.get('id') != identificador or not empresa.get('instalacao'):
            raise RuntimeError('Configuracao pertence a outra instancia ou esta incompleta.')
        with closing(sqlite3.connect(raiz / 'data/inventory.db')) as db:
            registro = db.execute('SELECT identificador,instalacao FROM instalacao_empresa WHERE id=1').fetchone()
        if registro != (identificador, empresa['instalacao']):
            raise RuntimeError('Banco e configuracao pertencem a instalacoes diferentes.')
    if config.get('https', {}).get('habilitado') or not config.get('httpAgentes', {}).get('habilitado'):
        raise RuntimeError('Esta implantacao exige a entrada HTTP dos agentes habilitada, sem TLS.')
    if config['httpAgentes']['porta'] != 8001:
        raise RuntimeError('A porta dos agentes deve coincidir com o Compose: 8001.')


async def executar():
    validar_instalacao()
    fim = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, fim.set)
    processos = []
    tarefas = []
    saida = 0
    try:
        processos.append(await asyncio.create_subprocess_exec(sys.executable, 'executar_servidor.py', cwd=ROOT / 'server'))
        processos.append(await asyncio.create_subprocess_exec('nginx', '-c', str(ROOT / 'docker/nginx.conf'), '-g', 'daemon off;'))
        tarefas = [asyncio.create_task(p.wait()) for p in processos]
        tarefas.append(asyncio.create_task(fim.wait()))
        concluidas, _ = await asyncio.wait(tarefas, return_when=asyncio.FIRST_COMPLETED)
        if tarefas[-1] not in concluidas:
            saida = 1
            print('Um processo terminou; encerrando o container para recuperacao.', flush=True)
    finally:
        for p in processos:
            if p.returncode is None:
                p.terminate()
        try:
            await asyncio.wait_for(asyncio.gather(*(p.wait() for p in processos)), timeout=30)
        except asyncio.TimeoutError:
            for p in processos:
                if p.returncode is None:
                    p.kill()
            await asyncio.gather(*(p.wait() for p in processos))
        for tarefa in tarefas:
            if not tarefa.done(): tarefa.cancel()
        await asyncio.gather(*tarefas, return_exceptions=True)
    return saida


if __name__ == '__main__':
    sys.exit(asyncio.run(executar()))
