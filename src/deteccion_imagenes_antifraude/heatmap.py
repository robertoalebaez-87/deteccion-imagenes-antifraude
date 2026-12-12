"""Colorizacion del mapa de saliencia en tonos legibles.

El mapa original se calculaba como un tinte rojo uniforme: las zonas calidas y
las tibias se veian casi iguales y los detalles se perdian. Aqui el calor se
normaliza de forma robusta (percentil 99), se realza con gamma y se traduce a
una paleta de paradas multiples que va del fondo transparente al burdeos, el
ambar y el marfil. El resultado conserva la imagen de base visible y separa las
zonas por intensidad y por tono.

Modulo puro (solo ``numpy``) para poder probarlo sin torch ni PIL.
"""

from __future__ import annotations

import numpy as np

# Posicion normalizada y color RGBA. El alfa crece con el peso de la zona.
PALETTE: tuple[tuple[float, tuple[int, int, int, int]], ...] = (
    (0.00, (16, 20, 28, 0)),
    (0.16, (86, 14, 33, 80)),
    (0.36, (143, 31, 43, 168)),
    (0.58, (184, 78, 31, 204)),
    (0.78, (219, 143, 54, 224)),
    (0.92, (239, 190, 96, 234)),
    (1.00, (255, 246, 213, 244)),
)

# Por debajo de este peso el pixel se deja intacto (ruido de fondo).
_NOISE_FLOOR = 0.045


def colorize_saliency(
    heat: np.ndarray,
    *,
    gamma: float = 0.62,
    percentile: float = 99.0,
) -> np.ndarray:
    """Convierte un mapa de calor ``(H, W)`` en RGBA ``(H, W, 4)`` uint8.

    - Normaliza contra el percentil indicado para que un pixel aislado muy alto
      no aplaste el resto del mapa.
    - Aplica ``gamma < 1`` para que las zonas tibias ganen presencia.
    - Interpola la paleta por canal y deja transparente el ruido de fondo.
    """
    values = np.asarray(heat, dtype=np.float32)
    values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    values = np.clip(values, 0.0, None)

    peak = float(values.max())
    rgba = np.zeros((*values.shape, 4), dtype=np.uint8)
    if peak <= 0.0:
        return rgba

    ceiling = float(np.percentile(values, percentile))
    if ceiling <= 0.0:
        ceiling = peak
    normalized = np.clip(values / ceiling, 0.0, 1.0) ** gamma

    stops = np.array([stop[0] for stop in PALETTE], dtype=np.float32)
    for channel in range(4):
        colors = np.array([stop[1][channel] for stop in PALETTE], dtype=np.float32)
        rgba[..., channel] = np.interp(normalized, stops, colors).round().astype(np.uint8)

    rgba[..., 3] = np.where(normalized < _NOISE_FLOOR, 0, rgba[..., 3])
    return rgba


def summarize_activation(rgba: np.ndarray, *, top_regions: int = 3) -> dict:
    """Resume la intensidad de un mapa RGBA por regiones y concentracion.

    El alfa de la colorizacion crece con el peso normalizado de cada pixel, asi
    que se usa como intensidad de activacion. Devuelve las regiones (rejilla
    3x3) con mayor participacion, la concentracion de la atencion en el 10 % de
    pixeles mas activos y el area activa. No emite conclusiones forenses.
    """
    values = np.asarray(rgba)
    if values.ndim != 3 or values.shape[2] < 4:
        return {"available": False}
    alpha = values[..., 3].astype(np.float32) / 255.0
    total = float(alpha.sum())
    if total <= 0.0:
        return {"available": False}

    height, width = alpha.shape
    names = (
        ("superior izquierda", "superior centro", "superior derecha"),
        ("media izquierda", "centro", "media derecha"),
        ("inferior izquierda", "inferior centro", "inferior derecha"),
    )
    regions: list[dict] = []
    row_groups = np.array_split(np.arange(height), 3)
    col_groups = np.array_split(np.arange(width), 3)
    for row_index, rows in enumerate(row_groups):
        for col_index, cols in enumerate(col_groups):
            share = float(alpha[np.ix_(rows, cols)].sum()) / total
            regions.append({"position": names[row_index][col_index], "share": round(share, 4)})
    regions.sort(key=lambda item: item["share"], reverse=True)

    flat = np.sort(alpha.ravel())[::-1]
    hot = max(1, int(flat.size * 0.1))
    return {
        "available": True,
        "regions": regions[:top_regions],
        "concentration": round(min(1.0, float(flat[:hot].sum()) / total), 4),
        "active_area": round(float((alpha > 0.05).sum()) / alpha.size, 4),
        "peak": round(float(alpha.max()), 4),
    }


__all__ = ["PALETTE", "colorize_saliency", "summarize_activation"]
