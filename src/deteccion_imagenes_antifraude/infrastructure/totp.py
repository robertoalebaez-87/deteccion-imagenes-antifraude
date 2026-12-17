"""TOTP (RFC 6238) y codigos de recuperacion sin dependencias externas."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime
from urllib.parse import quote, urlencode

DEFAULT_DIGITS = 6
DEFAULT_STEP = 30
DEFAULT_WINDOW = 1


def generate_secret(size: int = 20) -> str:
    """Secreto base32 sin relleno para aplicaciones autenticadoras."""
    return base64.b32encode(secrets.token_bytes(size)).decode("ascii").rstrip("=")


def totp(
    secret: str,
    at: datetime | float | None = None,
    *,
    digits: int = DEFAULT_DIGITS,
    step: int = DEFAULT_STEP,
) -> str:
    """Codigo TOTP para un instante (por defecto, ahora)."""
    timestamp = _timestamp(at)
    counter = int(timestamp // step)
    key = _key(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**digits)).zfill(digits)


def verify_totp(
    secret: str,
    code: str,
    at: datetime | float | None = None,
    *,
    digits: int = DEFAULT_DIGITS,
    step: int = DEFAULT_STEP,
    window: int = DEFAULT_WINDOW,
) -> bool:
    """Valida un codigo aceptando ``window`` pasos antes y despues."""
    clean = "".join(char for char in (code or "") if char.isdigit())
    if len(clean) != digits or not secret:
        return False
    timestamp = _timestamp(at)
    for offset in range(-window, window + 1):
        candidate = totp(secret, timestamp + offset * step, digits=digits, step=step)
        if hmac.compare_digest(candidate, clean):
            return True
    return False


def provisioning_uri(secret: str, account: str, *, issuer: str = "Antifraude") -> str:
    """URI ``otpauth://`` que el usuario puede pegar en su aplicacion."""
    label = quote(f"{issuer}:{account}", safe="")
    params = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": DEFAULT_DIGITS,
            "period": DEFAULT_STEP,
        }
    )
    return f"otpauth://totp/{label}?{params}"


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Codigos de un solo uso, agrupados para leerlos con facilidad."""
    codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(8).upper()
        codes.append("-".join(raw[index : index + 4] for index in range(0, 16, 4)))
    return codes


def hash_recovery_code(code: str) -> str:
    """Hash estable de un codigo normalizado (el original es aleatorio de 64 bits)."""
    normalized = "".join(char for char in (code or "").upper() if char.isalnum())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _key(secret: str) -> bytes:
    padded = secret.strip().upper()
    padded += "=" * (-len(padded) % 8)
    return base64.b32decode(padded, casefold=True)


def _timestamp(at: datetime | float | None) -> float:
    if at is None:
        return time.time()
    if isinstance(at, datetime):
        return at.timestamp()
    return float(at)


__all__ = [
    "generate_recovery_codes",
    "generate_secret",
    "hash_recovery_code",
    "provisioning_uri",
    "totp",
    "verify_totp",
]
