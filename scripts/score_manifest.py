"""Genera ``scores.json`` (SHA-256 -> score) desde un manifiesto de datos.

Cadena completa de evaluacion:

1. ``scripts/split_dataset.py``  -> ``data/splits_manifest.json``
2. ``scripts/score_manifest.py``  -> ``scores.json``
3. ``scripts/evaluate.py``        -> ``reports/test_frozen.json``

El score es la probabilidad de Fake en [0, 1]. El script verifica que el
contenido del archivo coincide con el SHA-256 del manifiesto antes de puntuar y
permite reanudar un lote interrumpido.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

ScoreProvider = Callable[[Path], float]


def load_manifest(path: Path) -> list[dict[str, Any]]:
    """Lee la lista ``samples`` del manifiesto."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    samples = data.get("samples") if isinstance(data, dict) else None
    if not isinstance(samples, list):
        raise ValueError("el manifiesto no contiene la lista 'samples'")
    return [dict(item) for item in samples if isinstance(item, dict)]


def sha256_file(path: Path) -> str:
    """SHA-256 hexadecimal de un archivo."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_existing(path: Path) -> dict[str, float]:
    """Scores ya calculados (para --resume)."""
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("el archivo de scores debe ser un objeto JSON")
    return {str(key): float(value) for key, value in data.items()}


def write_scores(path: Path, scores: Mapping[str, float]) -> None:
    """Escribe de forma atomica y ordenada."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dict(sorted(scores.items())), indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def score_samples(
    samples: Sequence[Mapping[str, Any]],
    *,
    base_dir: Path,
    provider: ScoreProvider,
    existing: Mapping[str, float] | None = None,
    limit: int | None = None,
    verify: bool = True,
    skip_errors: bool = False,
    progress: Callable[[int, int, Path, float], None] | None = None,
) -> dict[str, float]:
    """Puntua cada muestra y devuelve el mapa SHA-256 -> score."""
    scores = dict(existing or {})
    pending = [item for item in samples if str(item.get("sha256") or "") not in scores]
    if limit is not None:
        pending = pending[: max(0, int(limit))]

    for index, sample in enumerate(pending, start=1):
        digest = str(sample.get("sha256") or "").strip().lower()
        raw_path = str(sample.get("path") or "").strip()
        if not digest or not raw_path:
            raise ValueError("cada muestra necesita 'sha256' y 'path'")
        path = Path(raw_path)
        if not path.is_absolute():
            path = Path(base_dir) / path
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"no existe la muestra: {path}")
        if verify and sha256_file(path) != digest:
            raise ValueError(f"el SHA-256 no coincide con el manifiesto: {path}")
        try:
            value = float(provider(path))
        except Exception as exc:
            if not skip_errors:
                raise
            print(f"omitida {path.name}: {exc}", file=sys.stderr)
            continue
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"score fuera de [0, 1] para {path.name}: {value}")
        scores[digest] = value
        if progress is not None:
            progress(index, len(pending), path, value)
    return scores


def _progress(index: int, total: int, path: Path, value: float) -> None:
    if index == 1 or index % 10 == 0 or index == total:
        print(f"[{index}/{total}] {path.name}: {value:.4f}", file=sys.stderr)


def _default_provider(tau: float | None) -> ScoreProvider:
    """Inferencia real; se importa dentro para no cargar TensorFlow en pruebas."""

    def provider(path: Path) -> float:
        from deteccion_imagenes_antifraude.config import load_config
        from deteccion_imagenes_antifraude.inference import evaluate_image

        config = load_config()
        if tau is not None:
            config = replace(config, threshold=tau)
        return float(evaluate_image(path, config).score)

    return provider


def build_parser() -> argparse.ArgumentParser:
    """Argumentos de la CLI."""
    parser = argparse.ArgumentParser(description="Genera scores.json desde el manifiesto.")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/splits_manifest.json"),
        help="Manifiesto generado por split_dataset.py.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("scores.json"),
        help="JSON de salida SHA-256 -> score.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Maximo de imagenes nuevas.")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reutiliza los hashes ya presentes en la salida.",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="No revalida el SHA-256 del archivo contra el manifiesto.",
    )
    parser.add_argument(
        "--skip-errors",
        action="store_true",
        help="Continua si una imagen falla (se informa por stderr).",
    )
    parser.add_argument(
        "--tau", type=float, default=None, help="Umbral opcional para la inferencia."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada."""
    args = build_parser().parse_args(argv)
    try:
        samples = load_manifest(args.manifest)
        existing = load_existing(args.output) if args.resume else {}
        scores = score_samples(
            samples,
            base_dir=args.manifest.parent,
            provider=_default_provider(args.tau),
            existing=existing,
            limit=args.limit,
            verify=not args.no_verify,
            skip_errors=args.skip_errors,
            progress=_progress,
        )
        write_scores(args.output, scores)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    nuevos = len(scores) - len(existing)
    print(f"Scores escritos en {args.output} ({nuevos} nuevos, {len(scores)} totales).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
