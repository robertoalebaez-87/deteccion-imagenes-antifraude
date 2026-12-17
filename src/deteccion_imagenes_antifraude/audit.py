"""Hashing, validacion de imagen y persistencia del registro auditable."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import threading
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .entities import AnalyzedImage, Evaluation
from .errors import ConfigurationError, InvalidInputError

_FORMAT_BY_PILLOW = {"JPEG": "jpeg", "PNG": "png", "WEBP": "webp"}
#: Serializa el calculo de la linea y la escritura dentro del proceso.
_APPEND_LOCK = threading.Lock()


def hash_image(path: Path) -> str:
    """Calcula el SHA-256 hexadecimal del contenido de la imagen."""
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as exc:
        raise InvalidInputError(f"no se pudo leer la imagen: {path}") from exc


def detect_image_format(path: Path) -> str:
    """Detecta el formato soportado (jpeg, png, webp)."""
    try:
        with Image.open(path) as image:
            pillow_format = image.format
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidInputError(f"formato no soportado o imagen ilegible: {path}") from exc
    detected = _FORMAT_BY_PILLOW.get(pillow_format or "")
    if detected is None:
        raise InvalidInputError(f"formato no soportado: {pillow_format}")
    return detected


def analyze_image(path: Path) -> AnalyzedImage:
    """Valida la imagen de entrada y calcula sus metadatos estables."""
    if not path.is_file():
        raise InvalidInputError(f"no existe la imagen: {path}")
    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        raise InvalidInputError(f"no se pudo leer la imagen: {path}") from exc
    return AnalyzedImage(
        path=str(path),
        image_hash=hash_image(path),
        size_bytes=size_bytes,
        format=detect_image_format(path),
    )


def _line_stats(path: Path) -> tuple[int, bool]:
    """Devuelve (lineas completas, hay una linea final sin terminar)."""
    if not path.is_file():
        return 0, False
    data = path.read_bytes()
    return data.count(b"\n"), bool(data) and not data.endswith(b"\n")


def append_record(audit_path: Path, evaluation: Evaluation) -> int:
    """Escribe una evaluacion como una linea JSON y devuelve su numero de linea.

    La escritura se confirma con `flush` + `fsync` para que el resultado sea
    auditable antes de reportarse. Si el archivo termina en una linea truncada,
    se cierra con un salto de linea antes de agregar el nuevo registro.
    """
    audit_path = Path(audit_path)
    record = evaluation.as_record()
    try:
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        with _APPEND_LOCK:
            complete_lines, has_partial = _line_stats(audit_path)
            line_number = complete_lines + (2 if has_partial else 1)
            with audit_path.open("a", encoding="utf-8", newline="\n") as handle:
                if has_partial:
                    handle.write("\n")
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        _restrict_permissions(audit_path)
    except OSError as exc:
        raise ConfigurationError(
            f"no se pudo escribir el registro auditable: {audit_path}"
        ) from exc
    return line_number


def _restrict_permissions(path: Path) -> None:
    """Limita el acceso al registro auditable a su propietario."""
    with contextlib.suppress(OSError):
        path.chmod(0o600)


def evaluation_from_record(record: Mapping[str, object]) -> Evaluation:
    """Reconstruye una `Evaluation` a partir de una linea del registro."""
    return Evaluation(
        image_hash=str(record["image_hash"]),
        label=record["label"],
        score=float(record["score"]),
        model_version=str(record["model_version"]),
        threshold=float(record["threshold"]),
        source=record["source"],
        low_confidence=bool(record["low_confidence"]),
        recommendation=record["recommendation"],
        created_at=datetime.fromisoformat(str(record["created_at"]).replace("Z", "+00:00")),
        retention_days=int(record["retention_days"]),
    )


def read_records(audit_path: Path) -> Sequence[Evaluation]:
    """Lee el registro auditable tolerando lineas invalidas o truncadas.

    Se ignoran las lineas que no se puedan reconstruir; los registros previos
    validos se conservan. Un archivo inexistente produce una lista vacia.
    """
    audit_path = Path(audit_path)
    if not audit_path.is_file():
        return []
    evaluations: list[Evaluation] = []
    for raw_line in audit_path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        try:
            data = json.loads(raw_line)
            if not isinstance(data, dict):
                continue
            evaluations.append(evaluation_from_record(data))
        except (KeyError, TypeError, ValueError):
            continue
    return evaluations
