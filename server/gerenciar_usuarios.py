"""Administracao local. Senhas nunca sao aceitas em argumentos nem impressas."""
import argparse
import getpass
import json
import os
from pathlib import Path
import secrets

import autenticacao_dashboard as auth
import database
from gerenciar_agentes import criar_arquivo_protegido
import usuarios


def gravar_protegido(caminho, conteudo):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(criar_arquivo_protegido(caminho), 'wb') as f:
        f.write(conteudo)


def inicializar(saida, nome='admin'):
    with database.conectar() as db:
        if db.execute('SELECT 1 FROM usuarios_dashboard').fetchone():
            raise ValueError('Ja existem usuarios. Use criar ou senha; nao substitui o primeiro acesso.')
    usuarios.nome_valido(nome)
    if not Path(auth.CHAVE_PATH).exists():
        gravar_protegido(auth.CHAVE_PATH, secrets.token_urlsafe(48).encode())
    auth.chave()
    senha = secrets.token_urlsafe(24)
    gravar_protegido(saida, json.dumps({'usuario': nome, 'senha': senha, 'perfil': 'administrador',
        'instrucoes': 'Acesso local ao dashboard. Guarde este arquivo em local privado.'}, indent=2).encode())
    usuarios.criar(nome, senha, 'administrador')


def pedir_senha():
    senha = getpass.getpass('Senha (12 a 128 caracteres): ')
    if senha != getpass.getpass('Repita a senha: '):
        raise ValueError('As senhas nao conferem')
    return senha


def main():
    parser = argparse.ArgumentParser(description='Administrar usuarios autorizados do dashboard no TI')
    sub = parser.add_subparsers(dest='acao', required=True)
    ini = sub.add_parser('inicializar')
    ini.add_argument('--usuario', default='admin')
    ini.add_argument('--saida', type=Path, default=database.BASE_DIR / 'config/primeiro-acesso.json')
    criar = sub.add_parser('criar'); criar.add_argument('nome'); criar.add_argument('--perfil', choices=list(usuarios.PERMISSOES), required=True)
    perfil = sub.add_parser('perfil'); perfil.add_argument('nome'); perfil.add_argument('perfil', choices=list(usuarios.PERMISSOES))
    for acao in ['senha','bloquear','ativar']:
        sub.add_parser(acao).add_argument('nome')
    sub.add_parser('listar')
    args = parser.parse_args()
    database.iniciar_banco()
    try:
        if args.acao == 'inicializar':
            inicializar(args.saida, args.usuario)
            print(f'Primeiro acesso criado em arquivo protegido: {args.saida}')
        elif args.acao == 'criar': usuarios.criar(args.nome, pedir_senha(), args.perfil)
        elif args.acao == 'senha': usuarios.alterar(args.nome, senha=pedir_senha())
        elif args.acao == 'perfil': usuarios.alterar(args.nome, perfil=args.perfil)
        elif args.acao in ['bloquear','ativar']: usuarios.alterar(args.nome, ativo=args.acao == 'ativar')
        elif args.acao == 'listar':
            with database.conectar() as db:
                for usuario in db.execute('SELECT nome,perfil,ativo FROM usuarios_dashboard ORDER BY nome'):
                    print(f"{usuario['nome']} | {usuario['perfil']} | {'ativo' if usuario['ativo'] else 'bloqueado'}")
    except (ValueError, OSError) as erro:
        print(f'Operacao nao concluida: {erro}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
