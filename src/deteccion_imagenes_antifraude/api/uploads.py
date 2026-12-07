"""Utilidades compartidas para la ingesta de archivos."""

from __future__ import annotations

from fastapi import UploadFile

from ..domain.errors import ValidationError


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Lee un archivo con limite estricto de tamano."""
    payload = await upload.read(max_bytes + 1)
    if not payload:
        raise ValidationError("el archivo esta vacio")
    if len(payload) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise ValidationError(f"la imagen supera el limite de {limit_mb} MB")
    return payload
