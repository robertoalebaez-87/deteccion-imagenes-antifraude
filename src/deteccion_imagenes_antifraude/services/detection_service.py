"""Servicio de deteccion: ejecuta el registro de detectores."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..domain.detection import DetectionContext, DetectionRegistry
from .detectors import build_default_registry


class DetectionService:
    """Orquesta los detectores conectados."""

    def __init__(self, registry: DetectionRegistry | None = None) -> None:
        self._registry = registry or build_default_registry()

    @property
    def capabilities(self) -> list[dict[str, Any]]:
        """Lista las capacidades declaradas por los detectores."""
        return [
            {
                "key": detector.key,
                "label": detector.label,
                "available": bool(getattr(detector, "available", True)),
                "description": str(getattr(detector, "description", "")),
            }
            for detector in self._registry.detectors
        ]

    def evaluate(
        self,
        *,
        image_path: Path,
        evaluation: Any,
        metadata: dict[str, Any],
        forensics: dict[str, Any],
    ) -> dict[str, Any]:
        """Ejecuta todos los detectores y devuelve sus senales."""
        context = DetectionContext(
            image_path=Path(image_path),
            evaluation=evaluation,
            metadata=metadata,
            forensics=forensics,
        )
        return self._registry.run(context)
