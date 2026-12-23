"""Publicacao imutavel e distribuicao individual de codigo, sem credenciais."""
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import os
import time
import uuid
import zipfile

import database
from agentes import normalizar_computador
from avisos_agentes import avisar
from gerenciar_agentes import criar_arquivo_protegido

ARQUIVOS = (
    'coletar-inventario.ps1', 'enviar-inventario.ps1', 'autenticacao-agente.ps1',
    'assinatura-agente.ps1', 'transporte-agente.ps1', 'fila-agente.ps1',
    'executar-agente.ps1', 'instalacao-comum.ps1', 'desinstalar-agente.ps1',
    'solicitacoes-agente.ps1', 'escutar-agente.ps1', 'atualizacao-agente.ps1',
)
LIMITE_PACOTE = 2 * 1024 * 1024


def agora():
    return datetime.now(timezone.utc).isoformat()


def caminho(versao):
    return database.DATA_DIR / 'versoes-agente' / f'v{int(versao)}.zip'


def publicar():
    arquivos = {nome: (database.BASE_DIR / 'collector' / nome).read_bytes() for nome in ARQUIVOS}
    hashes = {nome: hashlib.sha256(conteudo).hexdigest() for nome, conteudo in arquivos.items()}
    conteudo_hash = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    with database.conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        existente = db.execute('SELECT * FROM versoes_agente WHERE conteudo_hash=?', (conteudo_hash,)).fetchone()
        if existente:
            return dict(existente)
        ultima = db.execute('SELECT COALESCE(MAX(versao),3) FROM versoes_agente').fetchone()[0]
        pasta = database.DATA_DIR / 'versoes-agente'
        # Ignora numeros ocupados por artefatos orfaos de uma queda durante publicacao.
        ocupadas = [int(p.stem[1:]) for p in pasta.glob('v*.zip') if p.stem[1:].isdigit()]
        versao = max([ultima, *ocupadas]) + 1
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zipado:
            itens = {'manifesto.json': json.dumps({'protocolo': 4, 'versao': versao, 'arquivos': hashes}, sort_keys=True).encode(), **arquivos}
            for nome, dados in itens.items():
                info = zipfile.ZipInfo(nome)
                info.compress_type = zipfile.ZIP_DEFLATED
                zipado.writestr(info, dados)
        corpo = buffer.getvalue()
        if len(corpo) > LIMITE_PACOTE or sum(map(len, arquivos.values())) > LIMITE_PACOTE:
            raise ValueError('Pacote excede o limite de 2 MB')
        sha = hashlib.sha256(corpo).hexdigest()
        destino = caminho(versao)
        destino.parent.mkdir(parents=True, exist_ok=True)
        # Um arquivo orfao de falha anterior nunca e sobrescrito silenciosamente.
        with os.fdopen(criar_arquivo_protegido(destino), 'wb') as arquivo:
            arquivo.write(corpo)
        db.execute('INSERT INTO versoes_agente VALUES (?,?,?,?,?)', (versao, sha, conteudo_hash, len(corpo), agora()))
        return dict(db.execute('SELECT * FROM versoes_agente WHERE versao=?', (versao,)).fetchone())


def expirar(db):
    db.execute("""UPDATE atualizacoes_agente SET estado='falhou',erro='Prazo de atualizacao esgotado',finalizado_em=?
        WHERE estado='em_execucao' AND expira_em<?""", (agora(), int(time.time())))
    db.execute("""UPDATE atualizacoes_agente SET estado='falhou',erro='Credencial substituida ou revogada',finalizado_em=?
        WHERE estado IN ('pendente','em_execucao') AND NOT EXISTS
        (SELECT 1 FROM agentes a WHERE a.id=atualizacoes_agente.agente_id AND a.revogado_em IS NULL)""", (agora(),))


def resumo():
    with database.conectar() as db:
        expirar(db)
        agentes = []
        for row in db.execute('''SELECT a.computador, a.id, a.revogado_em, s.versao, s.contato_em,
            s.agente_id FROM agentes a LEFT JOIN agente_software s ON s.computador=a.computador ORDER BY a.computador'''):
            valido = row['id'] == row['agente_id'] and row['revogado_em'] is None
            pedido = db.execute('SELECT id,versao,estado,criado_em,finalizado_em,erro FROM atualizacoes_agente WHERE computador=? ORDER BY rowid DESC LIMIT 1', (row['computador'],)).fetchone()
            agentes.append({'computador': row['computador'], 'ativo': row['revogado_em'] is None,
                'versao': row['versao'] if valido else None,
                'conectado': valido and int(time.time()) - row['contato_em'] <= 180,
                'atualizacao': dict(pedido) if pedido else None})
        return {'versoes': [dict(row) for row in db.execute('SELECT versao,sha256,tamanho,criado_em FROM versoes_agente ORDER BY versao DESC')], 'agentes': agentes}


def solicitar(nome, versao):
    nome = normalizar_computador(nome)
    with database.conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        expirar(db)
        agente = db.execute('SELECT id FROM agentes WHERE computador=? AND revogado_em IS NULL', (nome,)).fetchone()
        software = db.execute('SELECT * FROM agente_software WHERE computador=?', (nome,)).fetchone()
        if not agente or not software or software['agente_id'] != agente['id']:
            raise ValueError('Instale primeiro o pacote v4 com atualizador neste computador.')
        if not db.execute('SELECT 1 FROM versoes_agente WHERE versao=?', (versao,)).fetchone():
            raise ValueError('Versao nao publicada')
        if versao <= software['versao']:
            raise ValueError('O computador ja possui essa versao ou uma mais recente.')
        existente = db.execute("SELECT * FROM atualizacoes_agente WHERE computador=? AND estado IN ('pendente','em_execucao')", (nome,)).fetchone()
        if existente:
            if existente['versao'] != versao:
                raise ValueError('Ja existe outra atualizacao em andamento.')
            resultado = dict(existente)
        else:
            identificador = uuid.uuid4().hex
            db.execute("INSERT INTO atualizacoes_agente(id,computador,agente_id,versao,estado,criado_em) VALUES (?,?,?,?,'pendente',?)",
                       (identificador, nome, agente['id'], versao, agora()))
            resultado = dict(db.execute('SELECT * FROM atualizacoes_agente WHERE id=?', (identificador,)).fetchone())
    avisar(nome)
    return {k: v for k, v in resultado.items() if k != 'agente_id'}


def contato_e_retirar(auth, versao, pode_retirar=True):
    with database.conectar() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM agentes WHERE id=? AND revogado_em IS NULL', (auth.agente_id,)).fetchone():
            raise database.AutorizacaoInvalida()
        db.execute('''INSERT INTO agente_software VALUES (?,?,?,?) ON CONFLICT(computador) DO UPDATE
            SET agente_id=excluded.agente_id,versao=excluded.versao,contato_em=excluded.contato_em''',
            (auth.computador, auth.agente_id, versao, int(time.time())))
        expirar(db)
        if not pode_retirar or db.execute("SELECT 1 FROM solicitacoes_coleta WHERE computador=? AND estado IN ('pendente','em_execucao')", (auth.computador,)).fetchone():
            return None
        row = db.execute("SELECT u.id,u.versao,v.sha256,v.tamanho FROM atualizacoes_agente u JOIN versoes_agente v USING(versao) WHERE u.computador=? AND u.agente_id=? AND u.estado='pendente'", (auth.computador, auth.agente_id)).fetchone()
        if row is None:
            return None
        if row['versao'] <= versao:
            db.execute("UPDATE atualizacoes_agente SET estado='falhou',erro='Versao ja instalada',finalizado_em=? WHERE id=?", (agora(), row['id']))
            return None
        db.execute("UPDATE atualizacoes_agente SET estado='em_execucao',expira_em=? WHERE id=?", (int(time.time()) + 1800, row['id']))
        return {'acao': 'atualizar_agente', **dict(row)}


def pacote(auth, identificador):
    with database.conectar() as db:
        database.reservar_nonce(db, auth, auth.computador)
        expirar(db)
        row = db.execute("SELECT v.* FROM atualizacoes_agente u JOIN versoes_agente v USING(versao) WHERE u.id=? AND u.computador=? AND u.agente_id=? AND u.estado='em_execucao'", (identificador, auth.computador, auth.agente_id)).fetchone()
        if row is None:
            raise LookupError()
        corpo = caminho(row['versao']).read_bytes()
        if len(corpo) != row['tamanho'] or hashlib.sha256(corpo).hexdigest() != row['sha256']:
            raise ValueError('Artefato invalido')
        return {'versao': row['versao'], 'sha256': row['sha256'], 'conteudo': base64.b64encode(corpo).decode('ascii')}


def resultado(auth, identificador, estado, versao):
    acordar = False
    with database.conectar() as db:
        database.reservar_nonce(db, auth, auth.computador)
        row = db.execute('SELECT * FROM atualizacoes_agente WHERE id=? AND computador=? AND agente_id=?', (identificador, auth.computador, auth.agente_id)).fetchone()
        if row is None or row['estado'] == 'pendente':
            raise LookupError()
        if estado == 'concluido' and row['versao'] != versao:
            raise ValueError('Versao nao corresponde ao pedido')
        # Uma confirmacao atrasada e autentica pode concluir um pedido expirado.
        if row['estado'] != 'concluido':
            db.execute('UPDATE atualizacoes_agente SET estado=?,finalizado_em=?,erro=? WHERE id=?',
                (estado, agora(), None if estado == 'concluido' else 'Atualizacao rejeitada ou revertida pelo agente', identificador))
            if estado == 'concluido':
                # A atualizacao autorizada so coleta depois de confirmada. A mesma
                # transacao impede perder ou duplicar a coleta apos uma reconexao.
                coleta_id = uuid.uuid4().hex
                criada = db.execute('''INSERT INTO solicitacoes_coleta(id,computador,estado,criado_em)
                    SELECT ?,?,'pendente',? WHERE EXISTS (SELECT 1 FROM computadores WHERE nome=?)
                    AND NOT EXISTS (SELECT 1 FROM solicitacoes_coleta WHERE computador=? AND estado IN ('pendente','em_execucao'))''',
                    (coleta_id, auth.computador, int(time.time()), auth.computador, auth.computador))
                if criada.rowcount:
                    db.execute('INSERT INTO auditoria_dashboard(usuario_id,acao,alvo,registrado_em) VALUES (NULL,?,?,?)',
                               ('coleta_apos_atualizacao', coleta_id, agora()))
                acordar = True
    if acordar:
        avisar(auth.computador)
    return {'registrado': True}
