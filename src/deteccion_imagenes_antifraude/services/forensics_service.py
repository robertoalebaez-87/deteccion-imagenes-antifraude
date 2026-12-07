"""Forense digital ligero: ELA y consistencia del ruido.

Estas tecnicas producen **indicios**, no veredictos. La recompresion JPEG (ELA)
resalta zonas con historiales de compresion distintos y el ruido revela
inconsistencias locales, pero ambos fenomenos aparecen tambien en fotos
legitimas retocadas o reenviadas por mensajeria.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter, UnidentifiedImageError

from ..domain.errors import ValidationError

_MAX_SIDE = 1200
_ELA_QUALITY = 90


def analyze_forensics(path: Path) -> dict[str, Any]:
    """Calcula indices de error de compresion y ruido por regiones."""
    try:
        with Image.open(Path(path)) as source:
            rgb = source.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError(f"imagen ilegible para forense: {path}") from exc

    if max(rgb.size) > _MAX_SIDE:
        rgb.thumbnail((_MAX_SIDE, _MAX_SIDE), Image.Resampling.LANCZOS)
    array = np.asarray(rgb, dtype=np.float32)

    ela = _error_level_analysis(rgb)
    noise = _noise_profile(array)
    ela_score = _normalize(ela["p99_difference"], 80.0)
    manipulation_index = round(min(1.0, 0.65 * ela_score + 0.35 * noise["inconsistency"]), 4)

    return {
        "available": True,
        "ela": ela,
        "noise": noise,
        "ela_score": round(ela_score, 4),
        "manipulation_index": manipulation_index,
        "summary": _summary(ela, noise, manipulation_index),
        "limitations": (
            "ELA y ruido detectan rastros de edicion o recompresion; no prueban "
            "por si solos generacion por IA ni fraude."
        ),
    }


def _error_level_analysis(image: Image.Image) -> dict[str, float]:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=_ELA_QUALITY)
    buffer.seek(0)
    with Image.open(buffer) as recompressed:
        compressed = recompressed.convert("RGB")
    original = np.asarray(image, dtype=np.int16)
    reencoded = np.asarray(compressed, dtype=np.int16)
    difference = np.abs(original - reencoded).astype(np.float32)
    per_pixel = difference.mean(axis=2)
    flat = per_pixel.reshape(-1)
    threshold = 40.0
    return {
        "mean_difference": round(float(flat.mean()), 3),
        "p95_difference": round(float(np.percentile(flat, 95)), 3),
        "p99_difference": round(float(np.percentile(flat, 99)), 3),
        "max_difference": round(float(flat.max()), 3),
        "high_difference_ratio": round(float((flat >= threshold).mean()), 4),
    }


def _noise_profile(array: np.ndarray) -> dict[str, float]:
    grayscale = Image.fromarray(array.astype("uint8"), mode="RGB").convert("L")
    blurred = grayscale.filter(ImageFilter.GaussianBlur(radius=2))
    residual = np.asarray(grayscale, dtype=np.float32) - np.asarray(blurred, dtype=np.float32)
    height, width = residual.shape
    block = max(16, min(height, width) // 8)
    deviations: list[float] = []
    for top in range(0, height - block + 1, block):
        for left in range(0, width - block + 1, block):
            chunk = residual[top : top + block, left : left + block]
            deviations.append(float(chunk.std()))
    if not deviations:
        return {"inconsistency": 0.0, "mean_residual": 0.0, "block_deviation": 0.0}
    stacked = np.asarray(deviations, dtype=np.float32)
    mean_deviation = float(stacked.mean()) or 1e-6
    inconsistency = float(stacked.std() / mean_deviation)
    return {
        "inconsistency": round(min(1.0, inconsistency / 1.5), 4),
        "mean_residual": round(float(np.abs(residual).mean()), 3),
        "block_deviation": round(mean_deviation, 3),
    }


def _normalize(value: float, ceiling: float) -> float:
    return max(0.0, min(1.0, value / ceiling))


def _summary(ela: dict[str, float], noise: dict[str, float], index: float) -> str:
    if index >= 0.55:
        level = "indicios relativamente altos"
    elif index >= 0.3:
        level = "indicios moderados"
    else:
        level = "indicios bajos"
    return (
        f"Forense digital: {level} de recompresion o retoque "
        f"(indice {index:.2f}; p99 ELA {ela['p99_difference']:.1f}; "
        f"inconsistencia de ruido {noise['inconsistency']:.2f})."
    )
