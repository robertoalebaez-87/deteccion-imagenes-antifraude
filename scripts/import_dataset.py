"""Importa un dataset externo Real/Fake al lote de trabajo del proyecto.

No descarga nada: cada dataset tiene su licencia y su forma de acceso. Este
script toma las carpetas que ya descargaste y las deja listas para
`scripts/split_dataset.py`:

1. Recorre las carpetas indicadas para cada clase (``--real-dir`` y
   ``--fake-dir``, admiten varias).
2. Valida cada archivo con Pillow (debe ser una imagen legible).
3. Deduplica por SHA-256 contra lo ya importado y dentro del mismo lote.
4. Copia al diseño esperado: ``data/raw/Real`` y ``data/raw/Fake``.
5. Añade una línea de procedencia por imagen a ``data/import_manifest.jsonl``
   (fuente, licencia, ruta original relativa, hash, tamaño y formato).

Ejemplo con CIFAKE:

    uv run python scripts/import_dataset.py ^
        --real-dir C:/datasets/CIFAKE/train/REAL ^
        --fake-dir C:/datasets/CIFAKE/train/FAKE ^
        --source cifake --license "CC BY-NC-SA 4.0" --limit 500

Después: `make dataset` y `make scores`.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, UnidentifiedImageError

FOLDER_BY_LABEL = {"real": "Real", "fake": "Fake"}
ACCEPTED_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "BMP", "TIFF"})
DEFAULT_OUTPUT = Path("data/raw")
DEFAULT_MANIFEST = Path("data/import_manifest.jsonl")


@dataclass(frozen=True, slots=True)
class Candidate:
    """Archivo descubierto en una carpeta de clase."""

    path: Path
    label: str
    root: Path


def _configure_stdout() -> None:
    with contextlib.suppress(AttributeError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _safe_name(name: str) -> str:
    """Nombre de archivo portable y acotado."""
    cleaned = "".join(char if char.isalnum() or char in "._-" else "_" for char in name)
    return cleaned.strip("._")[:80] or "imagen"


def discover(directories: Sequence[Path], label: str) -> list[Candidate]:
    """Archivos de imagen encontrados recursivamente, ordenados."""
    found: list[Candidate] = []
    for directory in directories:
        if not directory.is_dir():
            raise FileNotFoundError(f"no existe la carpeta {label}: {directory}")
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                found.append(Candidate(path=path, label=label, root=directory))
    return found


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _known_hashes(output_dir: Path, manifest_path: Path) -> set[str]:
    """Hashes ya presentes en el lote o en importaciones anteriores."""
    known: set[str] = set()
    if manifest_path.is_file():
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("sha256"):
                known.add(str(record["sha256"]))
    for folder in FOLDER_BY_LABEL.values():
        directory = output_dir / folder
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.is_file():
                known.add(sha256_file(path))
    return known


def _inspect(path: Path) -> dict[str, object] | None:
    """Datos verificables de la imagen o None si no es una imagen válida."""
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            width, height = image.size
            image_format = image.format or ""
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    if image_format not in ACCEPTED_FORMATS:
        return None
    return {"width": width, "height": height, "format": image_format}


def import_dataset(
    *,
    real_dirs: Sequence[Path],
    fake_dirs: Sequence[Path],
    output_dir: Path = DEFAULT_OUTPUT,
    source: str,
    license_note: str = "",
    source_url: str = "",
    limit: int = 0,
    manifest_path: Path = DEFAULT_MANIFEST,
    dry_run: bool = False,
) -> dict[str, object]:
    """Copia, deduplica y registra las imágenes; devuelve el resumen."""
    known = _known_hashes(output_dir, manifest_path)
    imported = {"real": 0, "fake": 0}
    duplicates = invalid = limited = 0
    records: list[dict[str, object]] = []
    candidates = [*discover(real_dirs, "real"), *discover(fake_dirs, "fake")]
    for candidate in candidates:
        if limit and imported[candidate.label] >= limit:
            limited += 1
            continue
        inspected = _inspect(candidate.path)
        if inspected is None:
            invalid += 1
            continue
        digest = sha256_file(candidate.path)
        if digest in known:
            duplicates += 1
            continue
        known.add(digest)
        destination = (
            output_dir
            / FOLDER_BY_LABEL[candidate.label]
            / f"{digest[:10]}_{_safe_name(candidate.path.name)}"
        )
        if not dry_run:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(candidate.path.read_bytes())
        imported[candidate.label] += 1
        records.append(
            {
                "source": source,
                "source_url": source_url,
                "license": license_note,
                "label": candidate.label,
                "original": candidate.path.relative_to(candidate.root).as_posix(),
                "stored": destination.as_posix(),
                "sha256": digest,
                "bytes": candidate.path.stat().st_size,
                **inspected,
                "imported_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            }
        )
    if records and not dry_run:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with manifest_path.open("a", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {
        "source": source,
        "dry_run": dry_run,
        "imported": imported,
        "duplicates": duplicates,
        "invalid": invalid,
        "limited": limited,
        "manifest": manifest_path.as_posix() if records and not dry_run else None,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_dataset",
        description="Importa un dataset externo Real/Fake al lote de trabajo.",
    )
    parser.add_argument("--real-dir", type=Path, nargs="+", required=True)
    parser.add_argument("--fake-dir", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--source", required=True, help="Nombre del dataset (p. ej. cifake)")
    parser.add_argument("--source-url", default="")
    parser.add_argument("--license", dest="license_note", default="")
    parser.add_argument("--limit", type=int, default=0, help="Máximo por clase (0 = todos)")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdout()
    args = build_parser().parse_args(argv)
    try:
        summary = import_dataset(
            real_dirs=args.real_dir,
            fake_dirs=args.fake_dir,
            output_dir=args.output,
            source=args.source,
            license_note=args.license_note,
            source_url=args.source_url,
            limit=max(0, int(args.limit)),
            manifest_path=args.manifest,
            dry_run=bool(args.dry_run),
        )
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
