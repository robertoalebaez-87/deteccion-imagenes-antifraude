"""Deteccion Imagenes Antifraude - paquete principal."""

from __future__ import annotations

from pathlib import Path

from .config import load_config
from .entities import Configuration, Evaluation
from .inference import evaluate_and_audit

__version__ = "0.1.0"

__all__ = ["__version__", "evaluate"]


def evaluate(image_path: str | Path, config: Configuration | None = None) -> Evaluation:
    """Evalua una imagen y persiste su registro auditable.

    Devuelve la evaluacion. Si no se indica configuracion, usa la efectiva.
    """
    resolved = config if config is not None else load_config()
    return evaluate_and_audit(Path(image_path), resolved).evaluation
