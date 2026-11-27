"""api/security.py - hash de senha (scrypt, stdlib) e JWT."""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from api import config

_segredo_dev = secrets.token_hex(32)  # so vale em dev; tokens morrem ao reiniciar


def segredo_jwt() -> str:
    return config.JWT_SECRET or _segredo_dev


def validar_config_producao() -> None:
    if config.AMBIENTE == "prod" and len(config.JWT_SECRET) < 32:
        raise RuntimeError("Defina JWT_SECRET (>= 32 caracteres) em producao.")


def hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${sal.hex()}${h.hex()}"


def verificar_senha(senha: str, armazenado: str) -> bool:
    try:
        _, sal_hex, h_hex = armazenado.split("$")
        h = hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except Exception:
        return False


# usado para gastar o mesmo tempo quando o e-mail nao existe (evita enumeracao)
HASH_FALSO = hash_senha("nao-existe")


def criar_token(usuario_id: str, empresa_id: str, papel: str) -> str:
    agora = datetime.now(timezone.utc)
    payload = {
        "sub": usuario_id, "emp": empresa_id, "role": papel,
        "iat": agora, "exp": agora + timedelta(hours=config.JWT_EXPIRA_HORAS),
    }
    return jwt.encode(payload, segredo_jwt(), algorithm="HS256")


def decodificar_token(token: str) -> dict:
    return jwt.decode(token, segredo_jwt(), algorithms=["HS256"])
