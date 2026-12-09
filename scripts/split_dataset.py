"""Divide un lote de imagenes Real/Fake en Validacion y Test (US-05).

Flujo:
1. Descubre las imagenes bajo `Real/` (clase 0) y `Fake/` (clase 1).
2. Estandariza cada imagen: RGB, sin EXIF/metadatos embebidos, reescalada a un
   tamano maximo y re-codificada a un unico formato (JPEG). Asi se evitan atajos
   espurios por formato o resolucion.
3. Divide el lote 50/50 (validacion / test) con semilla fija (seed=42) de forma
   estratificada por clase.
4. Genera `data/splits_manifest.json` registrando para cada imagen: ruta relativa,
   clase (0 o 1), split ("val" o "test") y hash SHA-256.
5. Verifica con `assert` que la interseccion de hashes entre Validacion y Test es
   vacia (0 hashes duplicados entre splits).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

CLASS_BY_FOLDER = {"real": 0, "fake": 1}
FOLDER_BY_CLASS = {0: "Real", 1: "Fake"}
IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"})

DEFAULT_SEED = 42
DEFAULT_VAL_RATIO = 0.5
DEFAULT_SIZE = 512
DEFAULT_QUALITY = 95
DEFAULT_MANIFEST = Path("data/splits_manifest.json")
DEFAULT_OUTPUT_DIR = Path("data/processed")


@dataclass(frozen=True, slots=True)
class SourceImage:
    """Imagen de entrada descubierta en una carpeta de clase."""

    path: Path
    class_id: int
    relative: str


@dataclass(frozen=True, slots=True)
class Sample:
    """Imagen estandarizada lista para el manifiesto."""

    path: str
    class_id: int
    sha256: str
    split: str


def _configure_stdout() -> None:
    """Fuerza UTF-8 en la salida para que los acentos se vean bien."""
    with contextlib.suppress(AttributeError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def discover_images(input_dir: Path) -> list[SourceImage]:
    """Recorre `Real/` y `Fake/` y devuelve las imagenes soportadas."""
    if not input_dir.is_dir():
        raise FileNotFoundError(f"no existe la carpeta de entrada: {input_dir}")
    found: list[SourceImage] = []
    for folder in sorted(input_dir.iterdir()):
        if not folder.is_dir():
            continue
        class_id = CLASS_BY_FOLDER.get(folder.name.lower())
        if class_id is None:
            continue
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
                found.append(
                    SourceImage(
                        path=path, class_id=class_id, relative=path.relative_to(folder).as_posix()
                    )
                )
    if not found:
        raise ValueError(f"no se encontraron imagenes en Real/ o Fake/ bajo {input_dir}")
    return found


def _strip_metadata(image: Image.Image) -> Image.Image:
    """Devuelve una copia RGB sin EXIF, ICC ni comentarios embebidos."""
    rgb = image.convert("RGB")
    return Image.frombytes(rgb.mode, rgb.size, rgb.tobytes())


def standardize(source: SourceImage, output_dir: Path, size: int, quality: int) -> Path:
    """Estandariza la imagen (formato, resolucion y sin EXIF) y la guarda en `output_dir`."""
    try:
        with Image.open(source.path) as image:
            standardized = _strip_metadata(image)
            standardized.thumbnail((size, size), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"imagen ilegible: {source.path}") from exc

    destination = (
        output_dir
        / FOLDER_BY_CLASS[source.class_id]
        / f"{Path(source.relative).with_suffix('.jpg')}"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    standardized.save(destination, format="JPEG", quality=quality, optimize=True)
    return destination


def sha256_file(path: Path) -> str:
    """Calcula el SHA-256 hexadecimal del contenido del archivo."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def split_stratified(
    samples: list[Sample], seed: int, val_ratio: float
) -> tuple[list[Sample], list[Sample]]:
    """Divide 50/50 por clase usando una semilla fija (estratificado)."""
    rng = random.Random(seed)
    val: list[Sample] = []
    test: list[Sample] = []
    for class_id in sorted({sample.class_id for sample in samples}):
        group = [sample for sample in samples if sample.class_id == class_id]
        rng.shuffle(group)
        cut = len(group) // 2
        val.extend(_with_split(group[:cut], "val"))
        test.extend(_with_split(group[cut:], "test"))
    if len(val) != len(test):
        raise ValueError(
            f"no se pudo dividir exactamente 50/50 (val={len(val)}, test={len(test)}); "
            "el lote debe ser par y balanceado por clase"
        )
    return val, test


def _with_split(group: list[Sample], split: str) -> list[Sample]:
    return [Sample(path=s.path, class_id=s.class_id, sha256=s.sha256, split=split) for s in group]


def _counts(samples: Sequence[Sample]) -> dict[int, dict[str, int]]:
    counts: dict[int, dict[str, int]] = {0: {"val": 0, "test": 0}, 1: {"val": 0, "test": 0}}
    for sample in samples:
        counts[sample.class_id][sample.split] += 1
    return counts


def build_manifest(samples: Sequence[Sample], seed: int, val_ratio: float) -> dict[str, object]:
    """Construye el contenido del manifiesto JSON."""
    counts = _counts(samples)
    return {
        "seed": seed,
        "val_ratio": val_ratio,
        "total": len(samples),
        "val": counts[0]["val"] + counts[1]["val"],
        "test": counts[0]["test"] + counts[1]["test"],
        "per_class": {
            "0": {"label": "Real", "val": counts[0]["val"], "test": counts[0]["test"]},
            "1": {"label": "Fake", "val": counts[1]["val"], "test": counts[1]["test"]},
        },
        "samples": [
            {
                "path": sample.path,
                "class": sample.class_id,
                "split": sample.split,
                "sha256": sample.sha256,
            }
            for sample in sorted(samples, key=lambda item: item.path)
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos."""
    parser = argparse.ArgumentParser(
        prog="split_dataset",
        description="Estandariza y divide un lote Real/Fake en Validacion y Test (US-05).",
    )
    parser.add_argument(
        "--input", type=Path, required=True, help="Carpeta con subcarpetas Real/ y Fake/."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Destino de imagenes estandarizadas.",
    )
    parser.add_argument(
        "--manifest", type=Path, default=DEFAULT_MANIFEST, help="Manifiesto JSON de salida."
    )
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="Semilla fija para el split (default 42)."
    )
    parser.add_argument(
        "--size", type=int, default=DEFAULT_SIZE, help="Tamano maximo del lado mayor (px)."
    )
    parser.add_argument(
        "--quality", type=int, default=DEFAULT_QUALITY, help="Calidad JPEG (1-100)."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada; devuelve el codigo de salida."""
    _configure_stdout()
    args = build_parser().parse_args(argv)
    try:
        sources = discover_images(args.input)
        output_dir = args.output_dir.resolve()
        manifest_path = args.manifest.resolve()

        processed: list[Sample] = []
        seen: set[Path] = set()
        for source in sources:
            destination = standardize(source, output_dir, args.size, args.quality)
            if destination in seen:
                raise ValueError(f"colision de nombres de salida: {destination}")
            seen.add(destination)
            relative = destination.relative_to(manifest_path.parent).as_posix()
            processed.append(
                Sample(
                    path=relative,
                    class_id=source.class_id,
                    sha256=sha256_file(destination),
                    split="",
                )
            )

        val, test = split_stratified(processed, args.seed, DEFAULT_VAL_RATIO)

        val_hashes = {sample.sha256 for sample in val}
        test_hashes = {sample.sha256 for sample in test}
        assert val_hashes.isdisjoint(test_hashes), "interseccion no vacia entre Validacion y Test"
        assert len(val_hashes) == len(val), "hashes duplicados dentro de Validacion"
        assert len(test_hashes) == len(test), "hashes duplicados dentro de Test"

        manifest = build_manifest(val + test, args.seed, DEFAULT_VAL_RATIO)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {key: value for key, value in manifest.items() if key != "samples"},
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"Manifiesto escrito en: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
