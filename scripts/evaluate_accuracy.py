"""Arnes de exactitud sobre un manifiesto etiquetado (SC-004).

El manifiesto es JSONL con una muestra por linea: {"path": "...", "label": "real|fake"}.
Las rutas relativas se resuelven contra la carpeta del manifiesto.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from deteccion_imagenes_antifraude.config import load_config
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation
from deteccion_imagenes_antifraude.errors import EvaluationError
from deteccion_imagenes_antifraude.inference import evaluate_image

VALID_LABELS = frozenset({"real", "fake"})


@dataclass(frozen=True, slots=True)
class Sample:
    """Muestra etiquetada del conjunto de referencia."""

    path: Path
    label: str


@dataclass(frozen=True, slots=True)
class Metrics:
    """Metricas agregadas de exactitud."""

    total: int
    correct: int
    accuracy: float
    real_recall: float
    fake_recall: float
    low_confidence: int


def load_manifest(manifest: Path) -> list[Sample]:
    """Carga el manifiesto JSONL y resuelve las rutas de imagen."""
    base = manifest.parent
    samples: list[Sample] = []
    text = manifest.read_text(encoding="utf-8-sig")
    for number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"linea {number} no es JSON valido") from exc
        label = str(data.get("label", "")).lower()
        if label not in VALID_LABELS:
            raise ValueError(f"linea {number}: label debe ser 'real' o 'fake'")
        try:
            path = Path(str(data["path"]))
        except KeyError as exc:
            raise ValueError(f"linea {number}: falta el campo 'path'") from exc
        if not path.is_absolute():
            path = base / path
        samples.append(Sample(path=path, label=label))
    if not samples:
        raise ValueError("el manifiesto no contiene muestras")
    return samples


def compute_metrics(rows: Sequence[tuple[str, str, bool]]) -> Metrics:
    """Calcula exactitud y recall por clase a partir de (esperado, predicho, baja_conf)."""
    total = len(rows)
    correct = sum(expected == predicted for expected, predicted, _ in rows)
    real_total = sum(expected == "real" for expected, _, _ in rows)
    fake_total = total - real_total
    real_hits = sum(expected == predicted == "real" for expected, predicted, _ in rows)
    fake_hits = sum(expected == predicted == "fake" for expected, predicted, _ in rows)
    return Metrics(
        total=total,
        correct=correct,
        accuracy=correct / total if total else 0.0,
        real_recall=real_hits / real_total if real_total else 0.0,
        fake_recall=fake_hits / fake_total if fake_total else 0.0,
        low_confidence=sum(low for _, _, low in rows),
    )


def evaluate_samples(
    samples: Sequence[Sample], config: Configuration
) -> tuple[Metrics, list[dict[str, object]]]:
    """Evalua el conjunto y devuelve metricas mas la lista de desaciertos."""
    rows: list[tuple[str, str, bool]] = []
    mismatches: list[dict[str, object]] = []
    for sample in samples:
        evaluation = evaluate_image(sample.path, config)
        rows.append((sample.label, evaluation.label, evaluation.low_confidence))
        if sample.label != evaluation.label:
            mismatches.append(_mismatch(sample, evaluation))
    return compute_metrics(rows), mismatches


def _mismatch(sample: Sample, evaluation: Evaluation) -> dict[str, object]:
    return {
        "path": str(sample.path),
        "expected": sample.label,
        "predicted": evaluation.label,
        "score": evaluation.score,
    }


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser del arnes de exactitud."""
    parser = argparse.ArgumentParser(description="Mide exactitud sobre un manifiesto etiquetado.")
    parser.add_argument("--manifest", type=Path, required=True, help="Manifiesto JSONL.")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--confidence-floor", type=float, default=None)
    parser.add_argument("--min-accuracy", type=float, default=0.90)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _configure(args: argparse.Namespace) -> Configuration:
    config = load_config()
    overrides: dict[str, object] = {}
    if args.threshold is not None:
        overrides["threshold"] = args.threshold
    if args.confidence_floor is not None:
        overrides["confidence_floor"] = args.confidence_floor
    return replace(config, **overrides) if overrides else config


def _render_text(metrics: Metrics, mismatches: list[dict[str, object]]) -> str:
    return "\n".join(
        [
            f"Muestras: {metrics.total}",
            f"Exactitud: {metrics.accuracy:.3f}",
            f"Recall real: {metrics.real_recall:.3f}",
            f"Recall fake: {metrics.fake_recall:.3f}",
            f"Baja confianza: {metrics.low_confidence}",
            f"Desaciertos: {len(mismatches)}",
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada del arnes de exactitud."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = _configure(args)
        samples = load_manifest(args.manifest)
        metrics, mismatches = evaluate_samples(samples, config)
    except (EvaluationError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    payload = {
        "total": metrics.total,
        "correct": metrics.correct,
        "accuracy": metrics.accuracy,
        "real_recall": metrics.real_recall,
        "fake_recall": metrics.fake_recall,
        "low_confidence": metrics.low_confidence,
        "mismatches": mismatches,
        "min_accuracy": args.min_accuracy,
    }
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(_render_text(metrics, mismatches))
    return 0 if metrics.accuracy >= args.min_accuracy else 1


if __name__ == "__main__":
    raise SystemExit(main())
