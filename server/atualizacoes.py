"""Fila persistente de uma unica acao: coletar inventario do proprio computador."""

from datetime import datetime, timezone
import time
import uuid

from agentes import normalizar_computador
from database import conectar, reservar_nonce, AutorizacaoInvalida
from avisos_agentes import avisar


def expirar(db, agora):
    db.execute("""UPDATE solicitacoes_coleta SET estado='falhou', finalizado_em=?,
        erro='Agente nao confirmou dentro do prazo'
        WHERE estado='em_execucao' AND expira_em < ?""", (agora, agora))
    db.execute("""UPDATE solicitacoes_coleta SET estado='falhou', finalizado_em=?,
        erro='Credencial revogada ou substituida'
        WHERE estado IN ('pendente','em_execucao') AND (
            NOT EXISTS (SELECT 1 FROM agentes a WHERE a.computador=solicitacoes_coleta.computador AND a.revogado_em IS NULL)
            OR (estado='em_execucao' AND NOT EXISTS (SELECT 1 FROM agentes a WHERE a.id=solicitacoes_coleta.agente_id AND a.revogado_em IS NULL)))""", (agora,))


def publico(row):
    if row is None:
        return None
    dados = dict(row)
    dados.pop("agente_id", None)
    dados.pop("expira_em", None)
    for campo in ("criado_em", "iniciado_em", "finalizado_em"):
        if dados[campo] is not None:
            dados[campo] = datetime.fromtimestamp(dados[campo], timezone.utc).isoformat()
    return dados


def criar(nome, solicitante=None):
    nome = normalizar_computador(nome)
    agora = int(time.time())
    with conectar() as db:
        db.execute("BEGIN IMMEDIATE")
        expirar(db, agora)
        if not db.execute("SELECT 1 FROM computadores WHERE nome=?", (nome,)).fetchone():
            raise LookupError("Computador nao encontrado")
        if not db.execute("SELECT 1 FROM agentes WHERE computador=? AND revogado_em IS NULL", (nome,)).fetchone():
            raise ValueError("Computador sem agente ativo")
        row = db.execute("SELECT * FROM solicitacoes_coleta WHERE computador=? AND estado IN ('pendente','em_execucao')", (nome,)).fetchone()
        if row is None:
            identificador = uuid.uuid4().hex
            db.execute("INSERT INTO solicitacoes_coleta(id,computador,estado,criado_em) VALUES (?,?,'pendente',?)", (identificador, nome, agora))
            row = db.execute("SELECT * FROM solicitacoes_coleta WHERE id=?", (identificador,)).fetchone()
        if solicitante is not None:
            db.execute('INSERT INTO auditoria_dashboard(usuario_id,acao,alvo,registrado_em) VALUES (?,?,?,?)',
                (solicitante, 'solicitar_coleta', row['id'], datetime.now(timezone.utc).isoformat()))
    avisar(nome)
    return publico(row)


def consultar(nome):
    nome = normalizar_computador(nome)
    agora = int(time.time())
    with conectar() as db:
        expirar(db, agora)
        agente = db.execute("SELECT id FROM agentes WHERE computador=? AND revogado_em IS NULL", (nome,)).fetchone()
        contato = db.execute("SELECT * FROM agente_contatos WHERE computador=?", (nome,)).fetchone()
        row = db.execute("SELECT * FROM solicitacoes_coleta WHERE computador=? ORDER BY criado_em DESC,rowid DESC LIMIT 1", (nome,)).fetchone()
    valido = bool(agente and contato and contato["agente_id"] == agente["id"])
    return {"solicitacao": publico(row), "agente": {
        "ativo": agente is not None, "suporta_solicitacoes": valido and contato["versao"] >= 2,
        "espera_continua": valido and contato["versao"] >= 3,
        "conectado": valido and agora - contato["ultimo_contato"] <= 180,
        "ultimo_contato": datetime.fromtimestamp(contato["ultimo_contato"], timezone.utc).isoformat() if valido else None,
    }}


def retirar(autorizacao, *, nova_requisicao=True, versao=2):
    agora = int(time.time())
    with conectar() as db:
        if nova_requisicao:
            reservar_nonce(db, autorizacao, autorizacao.computador)
        else:
            # A espera ja reservou o nonce. Reconfere revogacao/rotacao antes da entrega.
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM agentes WHERE id=? AND computador=? AND revogado_em IS NULL',
                              (autorizacao.agente_id, autorizacao.computador)).fetchone():
                raise AutorizacaoInvalida()
        expirar(db, agora)
        db.execute("""INSERT INTO agente_contatos VALUES (?,?,?,?) ON CONFLICT(computador)
            DO UPDATE SET agente_id=excluded.agente_id, ultimo_contato=excluded.ultimo_contato, versao=excluded.versao""",
            (autorizacao.computador, autorizacao.agente_id, agora, versao))
        # Nunca fornece outro trabalho enquanto este agente tem coleta em execucao.
        if db.execute("SELECT 1 FROM solicitacoes_coleta WHERE computador=? AND estado='em_execucao'", (autorizacao.computador,)).fetchone():
            return None
        row = db.execute("SELECT id FROM solicitacoes_coleta WHERE computador=? AND estado='pendente'", (autorizacao.computador,)).fetchone()
        if row is None:
            return None
        db.execute("""UPDATE solicitacoes_coleta SET estado='em_execucao',iniciado_em=?,expira_em=?,agente_id=?
            WHERE id=?""", (agora, agora + 600, autorizacao.agente_id, row["id"]))
        return {"id": row["id"], "acao": "coletar_inventario"}


def falhar(autorizacao, identificador, erro):
    mensagens = {"falha_coleta": "Agente nao conseguiu coletar ou enviar o inventario"}
    if not isinstance(erro, str) or erro not in mensagens:
        raise ValueError("Resultado invalido")
    with conectar() as db:
        reservar_nonce(db, autorizacao, autorizacao.computador)
        row = db.execute("SELECT estado,agente_id FROM solicitacoes_coleta WHERE id=? AND computador=?", (identificador, autorizacao.computador)).fetchone()
        if row is None or row["agente_id"] != autorizacao.agente_id:
            raise LookupError("Solicitacao nao pertence ao agente")
        if row["estado"] == "em_execucao":
            db.execute("UPDATE solicitacoes_coleta SET estado='falhou',finalizado_em=?,erro=? WHERE id=?",
                       (int(time.time()), mensagens[erro], identificador))
        return {"registrado": True}
