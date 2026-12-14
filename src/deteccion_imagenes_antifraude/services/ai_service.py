"""Registro de capacidades de IA y despacho a proveedores opcionales.

La IA no decide: explica, resume o prepara borradores a partir de las senales ya
registradas. Sin proveedor de lenguaje, las capacidades deterministas siguen
funcionando y las que lo requieren se declaran ``not_available``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..domain.ai import (
    STATUS_NOT_AVAILABLE,
    STATUS_OK,
    AiCapability,
    AiContext,
    AiResult,
    LlmProvider,
)
from ..domain.errors import NotFoundError, ValidationError
from ..repositories.case_repository import CaseRepository


class CaseExplainer:
    """Explica un caso con sus propias senales, sin modelo de lenguaje."""

    key = "explain_case"
    label = "Explicar un caso"
    description = "Resume score, umbral, prioridad y senales registradas del caso."
    requires_provider = False

    def __init__(self, cases: CaseRepository) -> None:
        self._cases = cases

    def run(self, provider: LlmProvider | None, context: AiContext) -> AiResult:
        if not context.case_id:
            raise ValidationError("indica el caso a explicar")
        case = self._cases.get(context.case_id)
        if case is None:
            raise NotFoundError(f"caso no encontrado: {context.case_id}")
        # Si el caso trae el desglose de prioridad se usa; si no, se describe
        # solo lo verificable (score, umbral, margen y nivel ya calculado).
        priority = case.explanation.get("priority") or {
            "label": case.risk_level.label,
            "reasons": [
                f"Score {case.score:.2f} frente al umbral {case.threshold:.2f} "
                f"({'+' if case.score >= case.threshold else '-'}"
                f"{abs(case.score - case.threshold) * 100:.1f} pts)."
            ],
            "next_step": (
                "Revisar la evidencia y clasificar el caso."
                if case.is_open
                else "El caso ya está cerrado; revisar su historial."
            ),
        }
        parts = [
            f"Caso {case.id}: el modelo estimo {case.score * 100:.1f}% de probabilidad "
            f"de sintesis (umbral {case.threshold:.2f}); la prioridad de revision es "
            f"{priority.get('label', case.risk_level.label)}."
        ]
        human = case.explanation.get("human_summary")
        if human:
            parts.append(str(human))
        parts.extend(str(reason) for reason in priority.get("reasons", []))
        if priority.get("next_step"):
            parts.append(f"Siguiente paso: {priority['next_step']}")
        signals = [str(item) for item in case.explanation.get("signals", [])][:3]
        parts.extend(signals)
        citations = (
            f"caso:{case.id}",
            "campo:score",
            "campo:threshold",
            f"campo:risk_level={case.risk_level.value}",
        )
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text=" ".join(parts),
            provider="rules",
            citations=citations,
            details={"priority": dict(priority), "decision": "humana"},
        )


class AiService:
    """Punto unico para consultar y ejecutar capacidades de IA."""

    def __init__(
        self,
        cases: CaseRepository,
        *,
        provider: LlmProvider,
        capabilities: Sequence[AiCapability] = (),
    ) -> None:
        self._provider = provider
        registry: dict[str, AiCapability] = {CaseExplainer.key: CaseExplainer(cases)}
        for capability in capabilities:
            registry[capability.key] = capability
        self._capabilities = registry

    def capabilities(self) -> dict[str, Any]:
        """Proveedor activo y estado honesto de cada capacidad."""
        return {
            "provider": {
                "key": self._provider.key,
                "label": self._provider.label,
                "available": self._provider.available(),
            },
            "capabilities": [
                {
                    "key": item.key,
                    "label": item.label,
                    "description": item.description,
                    "requires_provider": item.requires_provider,
                    "available": (not item.requires_provider) or self._provider.available(),
                }
                for item in self._capabilities.values()
            ],
        }

    def run(self, capability: str, context: AiContext) -> AiResult:
        """Ejecuta una capacidad registrada o falla con un mensaje estable."""
        item = self._capabilities.get(capability)
        if item is None:
            raise ValidationError(f"capacidad de IA desconocida: {capability}")
        if item.requires_provider and not self._provider.available():
            return AiResult(
                capability=capability,
                status=STATUS_NOT_AVAILABLE,
                text="La capacidad requiere un proveedor de IA configurado.",
                provider=self._provider.key,
            )
        return item.run(self._provider, context)


__all__ = ["AiService", "CaseExplainer"]
