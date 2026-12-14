"""TOTP (RFC 6238) y utilidades de recuperacion."""

from __future__ import annotations

from deteccion_imagenes_antifraude.infrastructure.totp import (
    generate_recovery_codes,
    hash_recovery_code,
    totp,
    verify_totp,
)

#: Base32 de "12345678901234567890", el secreto de los vectores del RFC.
SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


def test_vectores_rfc_6238() -> None:
    # Arrange: (instante, codigo de 8 digitos esperado por el RFC).
    vectors = {
        59: "94287082",
        1111111109: "07081804",
        1111111111: "14050471",
        1234567890: "89005924",
        2000000000: "69279037",
    }

    # Act / Assert
    for timestamp, expected in vectors.items():
        assert totp(SECRET, timestamp, digits=8) == expected


def test_acepta_una_ventana_y_rechaza_codigos_invalidos() -> None:
    # Arrange
    at = 1_700_000_000
    code = totp(SECRET, at)

    # Act / Assert
    assert verify_totp(SECRET, code, at)
    assert verify_totp(SECRET, code, at + 30)
    assert not verify_totp(SECRET, code, at + 90)
    assert not verify_totp(SECRET, "123", at)


def test_codigos_de_recuperacion_unicos_y_normalizados() -> None:
    # Act
    codes = generate_recovery_codes()

    # Assert
    assert len(codes) == len(set(codes)) == 8
    assert hash_recovery_code(codes[0].lower()) == hash_recovery_code(codes[0])
    assert hash_recovery_code(codes[0].replace("-", " ")) == hash_recovery_code(codes[0])
