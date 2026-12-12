"""Huella perceptual (pHash) para detectar imagenes visualmente similares.

El pHash resume la estructura de baja frecuencia de la imagen en 64 bits (DCT
8x8 sobre una version 32x32 en escala de grises). Dos imagenes que sufren
recorte leve, reescalado, recompresion o ediciones menores conservan casi los
mismos bits, de modo que la distancia de Hamming estima su similitud.

No identifica personas ni prueba reutilizacion: es una senal de priorizacion
para el analista.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

_HASH_SIZE = 8
_IMAGE_SIZE = 32
_BITS = _HASH_SIZE * _HASH_SIZE


def perceptual_hash(image: Image.Image) -> str:
    """Devuelve el pHash de 64 bits como 16 caracteres hexadecimales."""
    gray = image.convert("L").resize((_IMAGE_SIZE, _IMAGE_SIZE), Image.Resampling.LANCZOS)
    pixels = np.asarray(gray, dtype=np.float32)
    coefficients = _dct2(pixels)[:_HASH_SIZE, :_HASH_SIZE]
    flat = coefficients.flatten()
    # Se excluye el termino DC (brillo medio) al fijar la mediana.
    median = float(np.median(flat[1:]))
    value = 0
    for bit in flat > median:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming_distance(first: str, second: str) -> int:
    """Bits distintos entre dos pHash (0 = identicas, 64 = opuestas)."""
    return (int(first, 16) ^ int(second, 16)).bit_count()


def similarity(first: str, second: str) -> float:
    """Similitud perceptual en [0, 1] a partir de la distancia de Hamming."""
    return 1.0 - hamming_distance(first, second) / _BITS


def _dct_matrix(size: int) -> np.ndarray:
    """Matriz de la DCT-II ortonormal para transformar filas y columnas."""
    matrix = np.zeros((size, size), dtype=np.float32)
    for k in range(size):
        factor = np.sqrt(1.0 / size) if k == 0 else np.sqrt(2.0 / size)
        for n in range(size):
            matrix[k, n] = factor * np.cos(np.pi * (2 * n + 1) * k / (2 * size))
    return matrix


_DCT = _dct_matrix(_IMAGE_SIZE)


def _dct2(pixels: np.ndarray) -> np.ndarray:
    """DCT-II 2D separable con matrices precalculadas."""
    return _DCT @ pixels @ _DCT.T


__all__ = ["hamming_distance", "perceptual_hash", "similarity"]
