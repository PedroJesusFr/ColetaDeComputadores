"""Inicializacao unica de uma empresa em volumes NOVOS, sem copiar segredos."""
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import uuid
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import database
from gerenciar_usuarios import inicializar, gravar_protegido


def preparar(identificador, nome, endereco, porta, servidor_ad='', dominio=''):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,47}', identificador):
        raise ValueError('Identificador: 2 a 48 caracteres minusculos, numeros e hifen.')
    if not isinstance(nome, str) or not 1 <= len(nome.strip()) <= 80 or any(ord(c) < 32 for c in nome):
        raise ValueError('Nome da empresa invalido.')
    ip = ipaddress.ip_address(endereco)
    if ip.version != 4 or ip.is_loopback or ip.is_unspecified or ip.is_multicast or str(ip) == '255.255.255.255':
        raise ValueError('Informe o IPv4 LAN do servidor, sem loopback ou curinga.')
    if type(porta) is not int or not 1 <= porta <= 65535:
        raise ValueError('Porta dos agentes invalida.')
    for valor in [servidor_ad, dominio]:
        if valor and (len(valor) > 253 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*', valor)):
            raise ValueError('Servidor ou dominio AD invalido.')
    config = database.BASE_DIR / 'config'
    # Recusa inclusive restos de inicializacao incompleta, sem sobrescrever nada.
    if not config.is_dir() or not database.DATA_DIR.is_dir():
        raise ValueError('Crie primeiro as pastas exclusivas de dados e configuracao.')
    if any(config.iterdir()) or any(database.DATA_DIR.iterdir()):
        raise ValueError('As pastas nao estao vazias. Instancia existente preservada; use outro identificador.')
    instalacao = uuid.uuid4().hex
    dados = {'empresa': {'id': identificador, 'nome': nome.strip(), 'instalacao': instalacao},
             'httpAgentes': {'habilitado': True, 'host': str(ip), 'porta': 8001,
                            'urlPublica': f'http://{ip}:{porta}/api/inventarios'},
             'activeDirectory': {'habilitado': bool(servidor_ad), 'servidor': servidor_ad, 'dominio': dominio}}
    gravar_protegido(config / 'server-settings.json', json.dumps(dados, ensure_ascii=False, indent=2).encode())
    database.iniciar_banco()
    with database.conectar() as db:
        db.execute('CREATE TABLE instalacao_empresa (id INTEGER PRIMARY KEY CHECK(id=1), identificador TEXT NOT NULL, instalacao TEXT NOT NULL)')
        db.execute('INSERT INTO instalacao_empresa VALUES (1,?,?)', (identificador, instalacao))
    inicializar(config / 'primeiro-acesso.json')
    gravar_protegido(database.DATA_DIR / 'computadores-ad.json', json.dumps({
        'dominio': dominio, 'dataConsulta': datetime.now(timezone.utc).isoformat(),
        'total': 0, 'computadores': []}).encode())


if __name__ == '__main__':
    try:
        preparar(os.environ.get('INVENTORY_INSTANCE_ID', ''), os.environ.get('INVENTORY_COMPANY_NAME', ''),
                 os.environ.get('INVENTORY_SERVER_IP', ''), int(os.environ.get('INVENTORY_AGENT_PORT', '8001')),
                 os.environ.get('INVENTORY_AD_SERVER', ''), os.environ.get('INVENTORY_AD_DOMAIN', ''))
        print('Empresa preparada. Primeiro acesso em config/primeiro-acesso.json da instancia. Nenhuma senha foi exibida.')
    except (ValueError, OSError) as erro:
        print('Inicializacao recusada:', erro)
        sys.exit(1)
