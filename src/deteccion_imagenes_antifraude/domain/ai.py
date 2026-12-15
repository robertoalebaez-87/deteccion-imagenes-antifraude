"""Contratos de IA opcional: proveedores y capacidades.

La IA es una capacidad mas de la plataforma: local-first, opcional y sin
autoridad para decidir. El dominio define los contratos; la implementacion
concreta (modelo local o API compatible) se inyecta en la raiz de composicion.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

STATUS_OK = "ok"
STATUS_NOT_AVAILABLE = "not_available"


@dataclass(frozen=True, slots=True)
class AiContext:
    """Entrada de una capacidad: que se pregunta y en que pantalla o caso."""

    capability: str
    question: str | None = None
    case_id: str | None = None
    screen: str | None = None
    history: tuple[Mapping[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class AiResult:
    """Salida uniforme; ``not_available`` es un estado honesto, no un error."""

    capability: str
    status: str
    text: str
    provider: str
    citations: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.status == STATUS_OK

    def as_dict(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "status": self.status,
            "text": self.text,
            "provider": self.provider,
            "citations": list(self.citations),
            "details": dict(self.details),
        }


@runtime_checkable
class LlmProvider(Protocol):
    """Proveedor de generacion de texto (local u opcional)."""

    key: str
    label: str

    def available(self) -> bool:
        """Indica si el proveedor puede usarse en este despliegue."""
        ...

    def complete(self, prompt: str, *, context: AiContext) -> str:
        """Genera texto para el prompt con el contexto de la interfaz."""
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Genera vectores para busqueda semantica local."""

    key: str
    label: str

    def available(self) -> bool:
        """Indica si puede generar embeddings en este despliegue."""
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Devuelve un vector por texto, en el mismo orden."""
        ...


@runtime_checkable
class AiCapability(Protocol):
    """Unidad de IA registrable, análoga a los detectores de imagen."""

    key: str
    label: str
    description: str
    #: Si exige un modelo de lenguaje o puede resolverse con reglas.
    requires_provider: bool

    def run(self, provider: LlmProvider | None, context: AiContext) -> AiResult:
        """Ejecuta la capacidad y devuelve un resultado uniforme."""
        ...


__all__ = [
    "STATUS_NOT_AVAILABLE",
    "STATUS_OK",
    "AiCapability",
    "AiContext",
    "AiResult",
    "EmbeddingProvider",
    "LlmProvider",
]
