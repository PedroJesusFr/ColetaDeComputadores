"""Credenciais individuais administradas localmente, fora da API HTTP."""

from datetime import datetime, timezone
import hashlib
import re
import secrets
import uuid

from database import conectar


def normalizar_computador(nome):
    if not isinstance(nome, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,63}", nome.strip()):
        raise ValueError("Nome de computador invalido")
    return nome.strip().upper()


def gerar_credencial(nome):
    return {
        "agenteId": uuid.uuid4().hex,
        "computador": normalizar_computador(nome),
        "chave": secrets.token_urlsafe(32),
    }


def registrar_credencial(credencial, substituir=False):
    nome = normalizar_computador(credencial["computador"])
    agora = datetime.now(timezone.utc).isoformat()
    chave_hash = hashlib.sha256(credencial["chave"].encode("ascii")).hexdigest()
    with conectar() as db:
        if substituir:
            result = db.execute("""
                UPDATE agentes
                SET id = ?, chave_hash = ?, atualizado_em = ?, revogado_em = NULL
                WHERE computador = ?
            """, (credencial["agenteId"], chave_hash, agora, nome))
            if not result.rowcount:
                raise ValueError("Agente nao cadastrado; use criar")
        else:
            if db.execute("SELECT 1 FROM agentes WHERE computador = ?", (nome,)).fetchone():
                raise ValueError("Computador ja cadastrado; use rotacionar")
            db.execute("""
                INSERT INTO agentes (id, computador, chave_hash, criado_em, atualizado_em)
                VALUES (?, ?, ?, ?, ?)
            """, (credencial["agenteId"], nome, chave_hash, agora, agora))


def autenticar_agente(agente_id, chave):
    if (
        not isinstance(agente_id, str)
        or not re.fullmatch(r"[0-9a-f]{32}", agente_id)
        or not isinstance(chave, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", chave)
    ):
        return None
    with conectar() as db:
        registro = db.execute("""
            SELECT computador, chave_hash FROM agentes
            WHERE id = ? AND revogado_em IS NULL
        """, (agente_id,)).fetchone()
    if registro is None:
        return None
    recebido_hash = hashlib.sha256(chave.encode("ascii")).hexdigest()
    if not secrets.compare_digest(recebido_hash, registro["chave_hash"]):
        return None
    return registro["computador"]


def possui_cadastro(nome):
    # Inclusive revogados: a chave antiga compartilhada nao pode reativa-los.
    with conectar() as db:
        return db.execute("SELECT 1 FROM agentes WHERE computador = ?",
                          (normalizar_computador(nome),)).fetchone() is not None


def revogar_agente(nome):
    agora = datetime.now(timezone.utc).isoformat()
    with conectar() as db:
        result = db.execute("""
            UPDATE agentes SET revogado_em = ?, atualizado_em = ?
            WHERE computador = ? AND revogado_em IS NULL
        """, (agora, agora, normalizar_computador(nome)))
        return result.rowcount > 0


def listar_agentes():
    with conectar() as db:
        return [dict(row) for row in db.execute("""
            SELECT id, computador, criado_em, atualizado_em, revogado_em
            FROM agentes ORDER BY computador
        """)]
