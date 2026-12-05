"""Benchmark de latencia y volumen del MVP (SC-001, SC-007)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from deteccion_imagenes_antifraude.config import load_config
from deteccion_imagenes_antifraude.errors import EvaluationError
from deteccion_imagenes_antifraude.inference import evaluate_image

SECONDS_PER_DAY = 86_400
DEFAULT_IMAGE_SIZE = 1024


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    """Resultado del benchmark de latencia."""

    iterations: int
    mean_seconds: float
    median_seconds: float
    p95_seconds: float
    max_seconds: float
    daily_capacity: int
    within_target: bool


def _percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _create_image(path: Path, size: int) -> None:
    Image.new("RGB", (size, size), color=(90, 140, 200)).save(path, format="PNG")


def measure(
    image_path: Path, iterations: int, max_seconds: float, daily_volume: int
) -> BenchmarkResult:
    """Mide latencias tras un calentamiento (carga del modelo)."""
    config = load_config()
    evaluate_image(image_path, config)
    durations: list[float] = []
    for _ in range(iterations):
        start = time.perf_counter()
        evaluate_image(image_path, config)
        durations.append(time.perf_counter() - start)
    mean = sum(durations) / len(durations)
    p95 = _percentile(durations, 0.95)
    capacity = int(SECONDS_PER_DAY / p95) if p95 > 0 else 0
    return BenchmarkResult(
        iterations=iterations,
        mean_seconds=mean,
        median_seconds=_percentile(durations, 0.5),
        p95_seconds=p95,
        max_seconds=max(durations),
        daily_capacity=capacity,
        within_target=p95 <= max_seconds and capacity >= daily_volume,
    )


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser del benchmark."""
    parser = argparse.ArgumentParser(description="Benchmark de latencia y volumen diario.")
    parser.add_argument("--image", type=Path, default=None, help="Imagen de prueba.")
    parser.add_argument("--size", type=int, default=DEFAULT_IMAGE_SIZE)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--max-seconds", type=float, default=15.0)
    parser.add_argument("--daily-volume", type=int, default=100)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _render_text(result: BenchmarkResult) -> str:
    return "\n".join(
        [
            f"Iteraciones: {result.iterations}",
            f"Media: {result.mean_seconds:.3f} s",
            f"Mediana: {result.median_seconds:.3f} s",
            f"P95: {result.p95_seconds:.3f} s",
            f"Maximo: {result.max_seconds:.3f} s",
            f"Capacidad diaria estimada: {result.daily_capacity}",
            f"Cumple objetivo: {'si' if result.within_target else 'no'}",
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada del benchmark."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error("--iterations debe ser mayor que 0")
    try:
        if args.image is not None:
            result = measure(args.image, args.iterations, args.max_seconds, args.daily_volume)
        else:
            with tempfile.TemporaryDirectory() as directory:
                image_path = Path(directory) / "benchmark.png"
                _create_image(image_path, args.size)
                result = measure(image_path, args.iterations, args.max_seconds, args.daily_volume)
    except (EvaluationError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    payload = {
        "iterations": result.iterations,
        "mean_seconds": result.mean_seconds,
        "median_seconds": result.median_seconds,
        "p95_seconds": result.p95_seconds,
        "max_seconds": result.max_seconds,
        "daily_capacity": result.daily_capacity,
        "within_target": result.within_target,
    }
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(_render_text(result))
    return 0 if result.within_target else 1


if __name__ == "__main__":
    raise SystemExit(main())
