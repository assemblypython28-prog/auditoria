"""api/ratelimit.py - bloqueio de forca bruta no login (em memoria, por processo).

Com varias instancias da API, troque o dicionario por Redis (mesma interface).
"""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status

from api import config

_falhas: dict[str, deque] = defaultdict(deque)


def _limpar(chave: str) -> deque:
    fila = _falhas[chave]
    corte = time.monotonic() - config.LOGIN_JANELA_SEGUNDOS
    while fila and fila[0] < corte:
        fila.popleft()
    return fila


def checar(chave: str) -> None:
    fila = _limpar(chave)
    if len(fila) >= config.LOGIN_MAX_FALHAS:
        espera = int(config.LOGIN_JANELA_SEGUNDOS - (time.monotonic() - fila[0])) + 1
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Muitas tentativas. Tente novamente em alguns minutos.",
                            headers={"Retry-After": str(espera)})


def falhou(chave: str) -> None:
    _limpar(chave).append(time.monotonic())


def sucesso(chave: str) -> None:
    _falhas.pop(chave, None)
