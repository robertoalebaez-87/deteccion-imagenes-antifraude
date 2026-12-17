"""Utilidades compartidas para la ingesta de archivos."""

from __future__ import annotations

from fastapi import UploadFile

from ..domain.errors import ValidationError


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Lee un archivo con limite estricto de tamano.

    ``UploadFile.read`` puede devolver menos bytes de los pedidos aunque queden
    datos; se acumula en bloques hasta EOF o hasta superar el limite.
    """
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(min(1024 * 1024, max_bytes + 1 - total)):
        chunks.append(chunk)
        total += len(chunk)
        if total > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise ValidationError(f"la imagen supera el limite de {limit_mb} MB")
    if not chunks:
        raise ValidationError("el archivo esta vacio")
    return b"".join(chunks)
