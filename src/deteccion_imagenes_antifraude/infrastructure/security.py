"""Seguridad: hash de contrasenas, JWT y utilidades afines."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import jwt
from jwt import InvalidTokenError

from ..domain.errors import AuthenticationError, ValidationError

_ALGORITHM: Final = "HS256"
_ISSUER: Final = "deteccion-imagenes-antifraude"
_AUDIENCE: Final = "antifraude-api"
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
# Topes defensivos: el hash es autodescriptivo y no debe disparar costes absurdos.
_SCRYPT_MAX_N = 2**18
_SCRYPT_MAX_R = 16
_SCRYPT_MAX_P = 4
_MIN_PASSWORD_LENGTH = 10


def generate_id() -> str:
    """Identificador opaco para usuarios."""
    return uuid.uuid4().hex


def hash_password(password: str) -> str:
    """Deriva un hash scrypt con sal aleatoria (formato autodescriptivo)."""
    validate_password_strength(password)
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    """Verifica una contrasena contra un hash scrypt, en tiempo constante."""
    try:
        scheme, n, r, p, salt_hex, hash_hex = encoded.split("$", 5)
        if scheme != "scrypt":
            return False
        n_value, r_value, p_value = int(n), int(r), int(p)
        if not (
            2 <= n_value <= _SCRYPT_MAX_N
            and 1 <= r_value <= _SCRYPT_MAX_R
            and 1 <= p_value <= _SCRYPT_MAX_P
        ):
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=n_value,
            r=r_value,
            p=p_value,
            dklen=len(bytes.fromhex(hash_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived.hex(), hash_hex)


def validate_password_strength(password: str) -> None:
    """Politica minima: 10 caracteres, letra y digito."""
    if len(password) < _MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"la contrasena debe tener al menos {_MIN_PASSWORD_LENGTH} caracteres"
        )
    if not any(char.isalpha() for char in password):
        raise ValidationError("la contrasena debe incluir al menos una letra")
    if not any(char.isdigit() for char in password):
        raise ValidationError("la contrasena debe incluir al menos un digito")
    if password.lower() in {"password1!", "admin12345!", "1234567890"}:
        raise ValidationError("la contrasena es demasiado comun")


def create_access_token(
    *,
    user_id: str,
    email: str,
    role: str,
    secret: str,
    ttl_minutes: int,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Firma un JWT corto y devuelve el token con su expiracion."""
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": user_id,
        "email": email,
        "role": role,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": secrets.token_hex(8),
    }
    token = jwt.encode(payload, secret, algorithm=_ALGORITHM)
    return token, expires


def decode_access_token(token: str, secret: str) -> dict[str, Any]:
    """Valida firma, expiración, issuer y audiencia; devuelve el payload."""
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            audience=_AUDIENCE,
            options={"require": ["exp", "iat", "sub", "role", "aud"]},
        )
    except InvalidTokenError as exc:
        raise AuthenticationError("sesion invalida o expirada") from exc
    if not isinstance(payload, dict):
        raise AuthenticationError("sesion invalida")
    return payload


def sanitize_suffix(filename: str) -> str:
    """Normaliza la extension de un archivo subido."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".jpeg":
        return ".jpg"
    return suffix


def secret_compare(left: str, right: str) -> bool:
    """Comparacion en tiempo constante para valores sensibles."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def warn_default_admin() -> None:
    """Aviso operativo cuando la contrasena inicial sigue activa."""
    warnings.warn(
        "La cuenta administradora usa la contrasena inicial. "
        "Cambiela antes de exponer la plataforma.",
        RuntimeWarning,
        stacklevel=2,
    )
