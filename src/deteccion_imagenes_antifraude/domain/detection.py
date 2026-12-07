"""Contrato de detectores de alteraciones.

El motor es un registro de detectores. Hoy incluye el modelo Real/Fake
(`king1oo1/deepfake-model`), metadatos y forense digital. Un modelo de
face swap o deepfake de video puede conectarse implementando `Detector` y
registrandose en `services/detection_service.build_registry`, sin tocar la API
ni la interfaz.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .enums import DetectionStatus


@dataclass(frozen=True, slots=True)
class DetectionContext:
    """Entrada comun que recibe cada detector."""

    image_path: Path
    evaluation: Any
    metadata: dict[str, Any]
    forensics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DetectionSignal:
    """Resultado de un detector para una imagen."""

    key: str
    label: str
    status: DetectionStatus
    score: float | None
    confidence: float | None
    source: str
    detail: str
    evidence: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status.value,
            "status_label": self.status.label,
            "alarming": self.status.is_alarming,
            "score": round(self.score, 4) if self.score is not None else None,
            "confidence": round(self.confidence, 4) if self.confidence is not None else None,
            "source": self.source,
            "detail": self.detail,
            "evidence": list(self.evidence),
        }


@runtime_checkable
class Detector(Protocol):
    """Contrato que implementa cada motor de deteccion."""

    key: str
    label: str

    def detect(self, context: DetectionContext) -> DetectionSignal:
        """Analiza la imagen y devuelve una senal auditable."""


class DetectionRegistry:
    """Registro ordenado de detectores disponibles."""

    def __init__(self) -> None:
        self._detectors: dict[str, Detector] = {}

    def register(self, detector: Detector) -> None:
        self._detectors[detector.key] = detector

    @property
    def detectors(self) -> tuple[Detector, ...]:
        return tuple(self._detectors.values())

    def run(self, context: DetectionContext) -> dict[str, Any]:
        """Ejecuta todos los detectores y devuelve el mapa serializable."""
        results: dict[str, Any] = {}
        for detector in self._detectors.values():
            try:
                signal = detector.detect(context)
            except Exception as exc:  # un detector caido no bloquea el caso
                signal = DetectionSignal(
                    key=detector.key,
                    label=detector.label,
                    status=DetectionStatus.INCONCLUSIVE,
                    score=None,
                    confidence=None,
                    source=detector.key,
                    detail=f"El detector no pudo completarse: {exc}",
                )
            results[signal.key] = signal.as_dict()
        return results
