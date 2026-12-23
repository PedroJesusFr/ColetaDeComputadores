"""Acorda conexoes de espera ao criar um pedido, sem enviar comandos arbitrarios."""

import asyncio
from contextlib import contextmanager
import threading

_trava = threading.Lock()
_esperas = {}


@contextmanager
def inscrever(computador):
    item = (asyncio.get_running_loop(), asyncio.Event())
    with _trava:
        _esperas.setdefault(computador, set()).add(item)
    try:
        yield item[1]
    finally:
        with _trava:
            itens = _esperas.get(computador, set())
            itens.discard(item)
            if not itens:
                _esperas.pop(computador, None)


def avisar(computador):
    with _trava:
        itens = tuple(_esperas.get(computador, ()))
    for loop, evento in itens:
        try:
            loop.call_soon_threadsafe(evento.set)
        except RuntimeError:
            pass  # Conexao encerrada entre a copia e a notificacao.
