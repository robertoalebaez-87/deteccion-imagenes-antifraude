"""Almacenamiento local de la evidencia de cada caso.

Cada caso guarda su imagen original y el mapa de calor en un directorio propio.
Las rutas persistidas son relativas a la raiz de almacenamiento para que el
directorio de datos pueda moverse sin romper la base.
"""

from __future__ import annotations

import base64
import shutil
from pathlib import Path

from ..domain.errors import StorageError, ValidationError

_ALLOWED_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})


class CaseStorage:
    """Repositorio de archivos de evidencia."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def save(
        self,
        case_id: str,
        payload: bytes,
        *,
        suffix: str,
        heatmap_data_url: str | None,
    ) -> tuple[str, str | None]:
        """Guarda original y heatmap; devuelve rutas relativas."""
        suffix = suffix.lower()
        if suffix == ".jpeg":
            suffix = ".jpg"
        if suffix not in _ALLOWED_SUFFIXES:
            raise ValidationError("formato de imagen no soportado para almacenamiento")
        directory = self._safe_dir(case_id)
        try:
            directory.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise StorageError(f"el directorio del caso ya existe: {case_id}") from exc
        except OSError as exc:
            raise StorageError(f"no se pudo crear el directorio del caso: {exc}") from exc

        original = directory / f"original{suffix}"
        try:
            original.write_bytes(payload)
            _restrict(original)
            heatmap_path: Path | None = None
            decoded = _decode_data_url(heatmap_data_url)
            if decoded:
                heatmap_path = directory / "heatmap.png"
                heatmap_path.write_bytes(decoded)
                _restrict(heatmap_path)
        except OSError as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise StorageError(f"no se pudo guardar la evidencia: {exc}") from exc
        return (
            original.relative_to(self.root).as_posix(),
            heatmap_path.relative_to(self.root).as_posix() if heatmap_path else None,
        )

    def read(self, relative_path: str | None) -> bytes | None:
        """Lee un archivo de evidencia o devuelve None si no existe."""
        if not relative_path:
            return None
        path = self.resolve(relative_path)
        if path is None or not path.is_file():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def resolve(self, relative_path: str) -> Path | None:
        """Resuelve una ruta relativa evitando escapes del directorio raiz."""
        root = self.root.resolve()
        candidate = (self.root / relative_path).resolve()
        if root != candidate and root not in candidate.parents:
            return None
        return candidate

    def delete(self, case_id: str) -> None:
        """Elimina la evidencia de un caso (retencion / borrado)."""
        shutil.rmtree(self._safe_dir(case_id), ignore_errors=True)

    def _safe_dir(self, case_id: str) -> Path:
        cleaned = "".join(char for char in case_id if char.isalnum() or char in "-_")
        if not cleaned or cleaned != case_id:
            raise ValidationError("identificador de caso invalido para almacenamiento")
        return self.root / cleaned


def _restrict(path: Path) -> None:
    """Limita la evidencia a su propietario (mejor esfuerzo, no falla)."""
    try:
        path.chmod(0o600)
    except OSError:
        return


def _decode_data_url(value: str | None) -> bytes | None:
    if not value or "," not in value:
        return None
    header, _, payload = value.partition(",")
    if "base64" not in header:
        return None
    try:
        return base64.b64decode(payload, validate=True)
    except (ValueError, TypeError):
        return None
