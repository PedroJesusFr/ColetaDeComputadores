"""HMAC-SHA256 de requisicoes e confirmacoes; nao oferece criptografia."""

from dataclasses import dataclass, field
import hashlib
import hmac
import re
import time

from database import conectar


@dataclass(frozen=True)
class Autorizacao:
    agente_id: str
    computador: str
    timestamp: int
    nonce: str
    assinatura: str
    chave: bytes = field(repr=False)

    def assinar_resposta(self, status, corpo):
        mensagem = "\n".join(("LANO-RESPONSE-V1", self.assinatura, self.nonce,
                               str(status), hashlib.sha256(corpo).hexdigest()))
        return hmac.new(self.chave, mensagem.encode("ascii"), hashlib.sha256).hexdigest()


def verificar_assinatura(agente_id, timestamp, nonce, assinatura, metodo, caminho, corpo):
    for valor, padrao in ((agente_id, r"[0-9a-f]{32}"), (timestamp, r"[1-9][0-9]{0,11}"),
                          (nonce, r"[0-9a-f]{32}"), (assinatura, r"[0-9a-f]{64}")):
        if not isinstance(valor, str) or not re.fullmatch(padrao, valor):
            return None
    instante = int(timestamp)
    if abs(int(time.time()) - instante) > 300:
        return None
    with conectar() as db:
        registro = db.execute("""
            SELECT computador, chave_hash FROM agentes
            WHERE id = ? AND revogado_em IS NULL
        """, (agente_id,)).fetchone()
    if registro is None:
        return None
    chave = bytes.fromhex(registro["chave_hash"])
    mensagem = "\n".join(("LANO-REQUEST-V1", metodo, caminho, agente_id, timestamp,
                           nonce, hashlib.sha256(corpo).hexdigest()))
    esperado = hmac.new(chave, mensagem.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, assinatura):
        return None
    return Autorizacao(agente_id, registro["computador"], instante, nonce, assinatura, chave)
