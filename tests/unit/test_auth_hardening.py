"""Endurecimiento de sesión, intentos de acceso y parámetros de hash."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest

from deteccion_imagenes_antifraude.db.database import Database
from deteccion_imagenes_antifraude.domain.errors import AuthenticationError
from deteccion_imagenes_antifraude.infrastructure.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from deteccion_imagenes_antifraude.repositories.login_attempt_repository import (
    LoginAttemptRepository,
)

SECRET = "secreto-de-prueba-1234567890-abcdef"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def test_intentos_persisten_y_filtran_por_ventana(tmp_path: Path) -> None:
    # Arrange
    database = Database(tmp_path / "attempts.db")
    database.migrate()
    repository = LoginAttemptRepository(database)
    repository.register("ana|10.0.0.1", NOW - timedelta(minutes=10))
    repository.register("ana|10.0.0.1", NOW - timedelta(minutes=1))
    repository.register("ana|10.0.0.1", NOW)

    # Act: otra instancia (otro proceso) lee lo persistido.
    other = LoginAttemptRepository(database)
    recent = other.recent("ana|10.0.0.1", NOW - timedelta(minutes=5))
    all_attempts = other.recent("ana|10.0.0.1", NOW - timedelta(minutes=30))

    # Assert
    assert len(recent) == 2
    assert len(all_attempts) == 3

    # Act / Assert: limpiar tras un acceso correcto.
    other.clear("ana|10.0.0.1")
    assert other.recent("ana|10.0.0.1", NOW - timedelta(days=1)) == []


def test_purga_elimina_intentos_viejos(tmp_path: Path) -> None:
    # Arrange
    database = Database(tmp_path / "attempts.db")
    database.migrate()
    repository = LoginAttemptRepository(database)
    repository.register("viejo|10.0.0.1", NOW - timedelta(days=3))
    repository.register("nuevo|10.0.0.1", NOW)

    # Act
    removed = repository.purge(NOW - timedelta(days=1))

    # Assert
    assert removed == 1
    assert repository.recent("nuevo|10.0.0.1", NOW - timedelta(hours=1))


def test_el_token_declara_y_valida_la_audiencia() -> None:
    # Arrange
    token, _ = create_access_token(
        user_id="u-1",
        email="ana@example.com",
        role="analyst",
        secret=SECRET,
        ttl_minutes=10,
        now=datetime.now(UTC),
    )

    # Act
    payload = decode_access_token(token, SECRET)

    # Assert
    assert payload["aud"] == "antifraude-api"


def test_token_sin_audiencia_o_con_otra_se_rechaza() -> None:
    # Arrange
    now = datetime.now(UTC)
    base = {
        "iss": "deteccion-imagenes-antifraude",
        "sub": "u-1",
        "role": "admin",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
    }
    without = jwt.encode(base, SECRET, algorithm="HS256")
    other = jwt.encode({**base, "aud": "otro-sistema"}, SECRET, algorithm="HS256")

    # Act / Assert
    with pytest.raises(AuthenticationError):
        decode_access_token(without, SECRET)
    with pytest.raises(AuthenticationError):
        decode_access_token(other, SECRET)


@pytest.mark.parametrize(
    "encoded",
    [
        "scrypt$1048576$8$1$00112233445566778899aabbccddeeff$00",
        "scrypt$16384$999$1$00112233445566778899aabbccddeeff$00",
        "scrypt$16384$8$99$00112233445566778899aabbccddeeff$00",
    ],
)
def test_parametros_scrypt_absurdos_se_rechazan_sin_calcular(
    monkeypatch: pytest.MonkeyPatch, encoded: str
) -> None:
    # Arrange
    def explode(*args: object, **kwargs: object) -> bytes:
        raise AssertionError("no debe invocarse scrypt con parámetros no acotados")

    monkeypatch.setattr(hashlib, "scrypt", explode)

    # Act
    result = verify_password("clave", encoded)

    # Assert
    assert result is False


def test_hash_normal_sigue_verificando() -> None:
    # Arrange
    encoded = hash_password("ClaveSegura2026")

    # Act / Assert
    assert verify_password("ClaveSegura2026", encoded) is True
    assert verify_password("otra-clave", encoded) is False
