"""Pruebas de la huella perceptual (pHash) y su similitud."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from deteccion_imagenes_antifraude.perceptual import (
    hamming_distance,
    perceptual_hash,
    similarity,
)


def _pattern(size: tuple[int, int] = (256, 256)) -> Image.Image:
    """Composición con estructura de baja frecuencia (formas y líneas)."""
    image = Image.new("RGB", size, (240, 240, 236))
    draw = ImageDraw.Draw(image)
    width, height = size
    draw.ellipse((width * 0.2, height * 0.2, width * 0.8, height * 0.8), fill=(70, 90, 140))
    draw.rectangle((width * 0.1, height * 0.6, width * 0.5, height * 0.9), fill=(180, 120, 60))
    draw.line(
        (0, height // 2, width, height // 2),
        fill=(20, 20, 20),
        width=max(2, width // 32),
    )
    return image


def test_hash_es_determinista_y_de_64_bits() -> None:
    image = _pattern()

    first = perceptual_hash(image)

    assert first == perceptual_hash(image)
    assert len(first) == 16
    int(first, 16)


def test_reescalado_y_recompresion_conservan_la_huella() -> None:
    image = _pattern()
    base = perceptual_hash(image)

    resized = perceptual_hash(image.resize((128, 128)))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    with Image.open(io.BytesIO(buffer.getvalue())) as recompressed:
        recompressed_hash = perceptual_hash(recompressed)

    assert similarity(base, resized) >= 0.9
    assert similarity(base, recompressed_hash) >= 0.9


def test_recorte_menor_mantiene_similitud() -> None:
    image = _pattern()

    cropped = image.crop((8, 8, 248, 248))

    assert similarity(perceptual_hash(image), perceptual_hash(cropped)) >= 0.85


def test_imagenes_distintas_bajan_la_similitud() -> None:
    gradient = _pattern()
    stripes = Image.fromarray(np.tile(np.arange(256, dtype="uint8"), (256, 1)), mode="L").convert(
        "RGB"
    )

    assert similarity(perceptual_hash(gradient), perceptual_hash(stripes)) < 0.9


def test_distancia_de_hamming_y_similitud() -> None:
    assert hamming_distance("0" * 16, "0" * 16) == 0
    assert hamming_distance("0" * 16, "f" * 16) == 64
    assert similarity("0" * 16, "0" * 16) == 1.0
    assert similarity("0" * 16, "f" * 16) == 0.0
