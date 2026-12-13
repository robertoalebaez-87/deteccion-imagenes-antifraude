"""Lectura acotada de archivos subidos, tolerante a lecturas cortas."""

from __future__ import annotations

import asyncio

import pytest

from deteccion_imagenes_antifraude.api.uploads import read_upload
from deteccion_imagenes_antifraude.domain.errors import ValidationError


class _ChunkedUpload:
    """Doble de UploadFile que devuelve bloques mas chicos que los pedidos."""

    def __init__(self, payload: bytes, chunk_size: int = 3) -> None:
        self._payload = payload
        self._offset = 0
        self._chunk_size = chunk_size

    async def read(self, size: int = -1) -> bytes:
        if self._offset >= len(self._payload):
            return b""
        limit = len(self._payload) if size < 0 else min(size, self._chunk_size)
        chunk = self._payload[self._offset : self._offset + limit]
        self._offset += len(chunk)
        return chunk


def test_read_upload_acumula_lecturas_cortas() -> None:
    # Arrange
    upload = _ChunkedUpload(b"0123456789")

    # Act
    payload = asyncio.run(read_upload(upload, max_bytes=10))

    # Assert
    assert payload == b"0123456789"


def test_read_upload_rechaza_archivo_vacio() -> None:
    with pytest.raises(ValidationError, match="vacio"):
        asyncio.run(read_upload(_ChunkedUpload(b""), max_bytes=10))


def test_read_upload_rechaza_exceso_de_tamano() -> None:
    with pytest.raises(ValidationError, match="limite"):
        asyncio.run(read_upload(_ChunkedUpload(b"x" * 11), max_bytes=10))
