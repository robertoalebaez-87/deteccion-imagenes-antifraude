"""Extraccion de texto con OCR opcional (extra ``document``).

El motor se carga una sola vez y se ejecuta serializado: los modelos ONNX no
garantizan seguridad ante llamadas concurrentes. Si el extra no esta instalado,
el servicio devuelve ``None`` y el detector declara la capacidad no disponible
en lugar de romper el analisis.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from PIL import Image, UnidentifiedImageError

MAX_SIDE = 1600


@dataclass(frozen=True, slots=True)
class OcrLine:
    """Linea reconocida con su confianza."""

    text: str
    confidence: float


@dataclass(frozen=True, slots=True)
class OcrResult:
    """Texto reconocido de una imagen."""

    text: str
    lines: tuple[OcrLine, ...]
    confidence: float
    engine: str


class OcrEngine(Protocol):
    """Motor invocable con un arreglo BGR."""

    def __call__(self, image: Any) -> Any: ...


class OcrService:
    """Envoltorio perezoso y serializado del motor OCR."""

    def __init__(self, engine: OcrEngine | None = None) -> None:
        self._engine = engine
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        """Indica si hay un motor inyectado o instalado."""
        if self._engine is not None:
            return True
        try:
            import rapidocr_onnxruntime  # noqa: F401
        except Exception:
            return False
        return True

    def extract(self, path: Path) -> OcrResult | None:
        """Reconoce el texto de la imagen; ``None`` si no hay motor."""
        engine = self._load()
        if engine is None:
            return None
        array = _load_array(Path(path))
        if array is None:
            return OcrResult(text="", lines=(), confidence=0.0, engine="rapidocr")
        with self._lock:
            raw = engine(array)
        lines = tuple(OcrLine(text=text, confidence=score) for text, score in _entries(raw) if text)
        if not lines:
            return OcrResult(text="", lines=(), confidence=0.0, engine="rapidocr")
        confidence = sum(line.confidence for line in lines) / len(lines)
        return OcrResult(
            text="\n".join(line.text for line in lines),
            lines=lines,
            confidence=round(confidence, 4),
            engine="rapidocr",
        )

    def _load(self) -> OcrEngine | None:
        if self._engine is not None:
            return self._engine
        try:
            from rapidocr_onnxruntime import RapidOCR
        except Exception:
            return None
        self._engine = RapidOCR()
        return self._engine


def _load_array(path: Path) -> np.ndarray | None:
    """Imagen reducida en BGR, el formato que espera el motor."""
    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((MAX_SIDE, MAX_SIDE))
            array = np.asarray(rgb)
    except (UnidentifiedImageError, OSError):
        return None
    return np.ascontiguousarray(array[:, :, ::-1])


def _entries(raw: Any) -> list[tuple[str, float]]:
    """Normaliza la salida de RapidOCR 1.x y 2.x."""
    if isinstance(raw, tuple):
        raw = raw[0]
    if raw is None:
        return []
    texts = getattr(raw, "txts", None)
    if texts is not None:
        scores = getattr(raw, "scores", None) or []
        return [
            (str(text).strip(), float(score))
            for text, score in zip(texts, scores, strict=False)
            if str(text).strip()
        ]
    if isinstance(raw, dict):
        texts = raw.get("txts") or raw.get("texts") or []
        scores = raw.get("scores") or []
        return [
            (str(text).strip(), float(score))
            for text, score in zip(texts, scores, strict=False)
            if str(text).strip()
        ]
    entries: list[tuple[str, float]] = []
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            text = str(item[1]).strip()
            if text:
                entries.append((text, float(item[2])))
    return entries
