"""Pacote individual para copia autorizada e instalacao local como administrador."""

import argparse
import os
import json
from pathlib import Path
import sys
import zipfile
import sqlite3
from datetime import datetime
from urllib.parse import urlsplit

from agentes import normalizar_computador, possui_cadastro, autenticar_agente
from database import BASE_DIR, iniciar_banco
from gerenciar_agentes import criar_arquivo_protegido, provisionar
import software_agentes

ARQUIVOS = (
    "coletar-inventario.ps1", "enviar-inventario.ps1", "autenticacao-agente.ps1",
    "assinatura-agente.ps1", "transporte-agente.ps1", "fila-agente.ps1",
    "executar-agente.ps1", "instalacao-comum.ps1", "instalar-agente.ps1", "desinstalar-agente.ps1",
    "solicitacoes-agente.ps1", "escutar-agente.ps1", "atualizacao-agente.ps1", "bootstrap-atualizacao.ps1",
)
VERSAO_PACOTE = 4
PASTA_VERSAO = 'v4-atualizacao-rede'


def salvar(caminho, conteudo):
    with os.fdopen(criar_arquivo_protegido(caminho), "wb") as arquivo:
        arquivo.write(conteudo)


def preparar(computador, destino, servidor, credencial_existente=None):
    nome = normalizar_computador(computador)
    url = urlsplit(servidor)
    if (url.scheme != "http" or not url.hostname or url.username or url.password or
        url.path != "/api/inventarios" or url.query or url.fragment):
        raise ValueError("URL HTTP invalida")
    credencial = None
    conteudo_credencial = None
    if credencial_existente:
        conteudo_credencial = Path(credencial_existente).read_bytes()
        credencial = json.loads(conteudo_credencial)
        if not isinstance(credencial, dict) or credencial.get('computador') != nome or autenticar_agente(credencial.get('agenteId'), credencial.get('chave')) != nome:
            raise ValueError('Credencial existente nao corresponde ao cadastro ativo')
    elif possui_cadastro(nome):
        raise ValueError("Computador ja cadastrado; nao sobrescreve credenciais")
    destino = Path(destino).absolute()
    # Nao modifica pacotes ou arquivos existentes; cadastros duplicados sao recusados.
    destino.mkdir(parents=True, exist_ok=False)
    (destino / "collector").mkdir()
    (destino / "config").mkdir()
    for arquivo in ARQUIVOS:
        salvar(destino / "collector" / arquivo, (BASE_DIR / "collector" / arquivo).read_bytes())
    config = {"servidor": {"url": servidor}, "agente": {"frequenciaDias": 7, "timeoutSegundos": 30}}
    salvar(destino / "config/agent-settings.json", json.dumps(config, indent=2).encode("utf-8"))
    instrucoes = (
        f"Pacote exclusivo de {nome}. Nao compartilhe com outros computadores.\n"
        "Copie por meio controlado e abra PowerShell COMO ADMINISTRADOR no destino.\n"
        "Execute: powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\collector\\instalar-agente.ps1\n"
        "Nao exige dominio, Python, Node.js ou SQLite. A conta local precisa ser administradora para instalar.\n"
        "O funcionamento deve ser confirmado no dashboard depois da coleta inicial.\n"
        "Notebooks fora da LAN precisam de VPN para enviar; sem acesso, as coletas ficam na fila local.\n"
    )
    salvar(destino / "INSTALAR.txt", instrucoes.encode("utf-8"))
    versao_codigo = software_agentes.publicar()['versao']
    salvar(destino / 'PACOTE.json', json.dumps({
        'versao': VERSAO_PACOTE, 'funcao': 'agente-windows', 'computador': nome,
        'versaoCodigo': versao_codigo,
        'criadoEm': datetime.now().astimezone().isoformat(),
        'recursos': ['coleta-semanal', 'fila-offline', 'coleta-pelo-dashboard', 'inicio-com-windows', 'atualizacao-pela-rede'],
        'instalador': 'collector/instalar-agente.ps1',
    }, ensure_ascii=False, indent=2).encode('utf-8'))
    # Cadastra apenas depois que o restante do pacote estiver pronto.
    if credencial is None:
        provisionar(nome, destino / "config/agent-credentials.json")
    else:
        salvar(destino / "config/agent-credentials.json", conteudo_credencial)
    return destino


def compactar(pacote):
    pacote = Path(pacote).absolute()
    caminho = pacote.parent / (pacote.name + '.zip')
    with os.fdopen(criar_arquivo_protegido(caminho), 'wb') as arquivo:
        with zipfile.ZipFile(arquivo, 'w', zipfile.ZIP_DEFLATED) as zipado:
            for item in sorted(pacote.rglob('*')):
                if item.is_file():
                    zipado.write(item, item.relative_to(pacote).as_posix())
    return caminho


def main():
    parser = argparse.ArgumentParser(description="Preparar pacote de agente por computador")
    parser.add_argument("computador")
    parser.add_argument("--saida", type=Path, help='Opcional: pasta nova; por padrao organiza por versao e computador')
    parser.add_argument("--servidor", default="http://192.168.0.109:8001/api/inventarios")
    parser.add_argument("--credencial-existente", type=Path)
    args = parser.parse_args()
    try:
        iniciar_banco()
        nome = normalizar_computador(args.computador)
        destino = args.saida or (BASE_DIR / 'data/pacotes/agentes' / PASTA_VERSAO / nome /
                                 (nome + '-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f')))
        pacote = preparar(nome, destino, args.servidor, args.credencial_existente)
        zipado = compactar(pacote)
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        print("Pacote nao concluido. Confira nome, cadastro, URL e pasta de saida nova.", file=sys.stderr)
        return 1
    print(f"Pacote individual protegido pronto: {pacote}")
    print(f"Arquivo para transferencia controlada: {zipado}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
