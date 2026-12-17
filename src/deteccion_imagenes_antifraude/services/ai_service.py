"""Registro de capacidades de IA y despacho a proveedores opcionales.

La IA no decide: explica, resume o prepara borradores a partir de las senales ya
registradas. Sin proveedor de lenguaje, las capacidades deterministas siguen
funcionando y las que lo requieren se declaran ``not_available``.
"""

from __future__ import annotations

import unicodedata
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
from ..domain.models import Case
from ..repositories.case_repository import CaseRepository
from .knowledge_base import (
    Concept,
    concept_prompts,
    match_concept,
    related_concepts,
)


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


_REVIEW_PROMPTS = (
    "¿Por qué este caso tiene esta prioridad?",
    "¿Qué significan el score y el umbral?",
    "¿Qué debo revisar primero?",
    "Resume la evidencia del caso",
)


class ReviewAssistant:
    """Asistente de revisión: responde con las señales registradas del caso.

    Es determinista por diseño. Cada respuesta cita los campos que usó y, si
    no hay evidencia suficiente, lo dice en lugar de inventar hallazgos.
    """

    key = "review_chat"
    label = "Asistente de revisión"
    description = "Responde preguntas de revisión sobre un caso con citas a sus campos."
    requires_provider = False

    def __init__(self, cases: CaseRepository) -> None:
        self._cases = cases

    def run(self, provider: LlmProvider | None, context: AiContext) -> AiResult:
        question = (context.question or "").strip()
        if not question:
            raise ValidationError("escribe una pregunta para el asistente")
        case: Case | None = None
        if context.case_id:
            case = self._cases.get(context.case_id)
            if case is None:
                raise NotFoundError(f"caso no encontrado: {context.case_id}")
        concept = match_concept(question)
        if case is None:
            return self._about_concept(concept, None) if concept else self._general()
        answer = self._about_case(case, question)
        # En un caso abierto, las preguntas operativas mandan; el concepto
        # solo responde cuando la pregunta no era sobre ese caso concreto.
        if concept is not None and not answer.details.get("specific"):
            return self._about_concept(concept, case)
        return answer

    def _general(self) -> AiResult:
        text = (
            "Soy el asistente de revisión. Puedo explicarte conceptos de análisis de "
            "imágenes (score y umbral, EXIF, ELA, Grad-CAM, pHash, C2PA, calibración, "
            "kappa, human-in-the-loop) y, si abres un caso, responder sobre su "
            "prioridad, metadatos, detectores y pasos de revisión."
        )
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text=text,
            provider="rules",
            details={
                "suggestions": concept_prompts(),
                "menu": _menu(None),
                "grounded": False,
            },
        )

    def _about_concept(self, concept: Concept, case: Case | None) -> AiResult:
        text = f"{concept.title}: {concept.summary} {concept.detail}"
        if case is not None:
            text += (
                f" En el caso {case.id}: score {case.score:.2f} frente a umbral "
                f"{case.threshold:.2f} y prioridad {case.risk_level.label}."
            )
        sources = [{"label": item.label, "url": item.url} for item in concept.sources]
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text=text,
            provider="rules",
            citations=(
                f"concepto:{concept.key}",
                *[f"fuente:{item.label}" for item in concept.sources],
            ),
            details={
                "suggestions": [f"¿Qué es {item.title}?" for item in related_concepts(concept)],
                "menu": _menu(case),
                "sources": sources,
                "concept": concept.key,
                "grounded": True,
                "decision": "humana",
            },
        )

    def _about_case(self, case: Case, question: str) -> AiResult:
        normalized = _normalize(question)
        sections: list[str] = []
        citations: list[str] = [f"caso:{case.id}"]
        intents: list[str] = []

        if _matches(normalized, ("prioridad", "riesgo", "critico", "urgente", "cola")):
            intents.append("prioridad")
            priority = case.explanation.get("priority") or {}
            sections.append(
                f"La prioridad de revisión es {priority.get('label') or case.risk_level.label}."
            )
            sections.extend(str(item) for item in priority.get("reasons", []))
            if priority.get("next_step"):
                sections.append(f"Siguiente paso: {priority['next_step']}")
            citations.append(f"campo:risk_level={case.risk_level.value}")

        if _matches(normalized, ("score", "probabilidad", "umbral", "tau", "confianza")):
            intents.append("score")
            sections.append(
                f"El modelo estimó {case.score * 100:.1f}% de probabilidad de síntesis "
                f"(score {case.score:.2f}) frente a un umbral de {case.threshold:.2f}; "
                f"por eso la etiqueta del modelo es {case.result.label}. "
                + (
                    "La confianza del modelo es baja: conviene revisión humana cuidadosa."
                    if case.low_confidence
                    else "La probabilidad máxima supera el piso de confianza."
                )
            )
            citations.extend(("campo:score", "campo:threshold", "campo:low_confidence"))

        if _matches(normalized, ("metadato", "exif", "camara", "software", "dispositivo", "lente")):
            intents.append("metadatos")
            sections.append(_metadata_summary(case))
            citations.append("campo:metadata")

        if _matches(normalized, ("detector", "forense", "manipul", "ruido")):
            intents.append("detectores")
            sections.append(_detections_summary(case))
            citations.append("campo:detections")

        if _matches(normalized, ("mapa", "calor", "zona", "region", "activ")):
            intents.append("mapa")
            sections.append(
                "El caso tiene un mapa de calor generado; ábrelo en la pestaña Explicación "
                "para ver las regiones con mayor activación."
                if case.heatmap_path
                else "Este caso no tiene mapa de calor disponible."
            )
            citations.append("campo:heatmap")

        if _matches(normalized, ("similar", "parecid", "duplicad")):
            intents.append("similitud")
            duplicates = self._cases.count_by_hash(case.image_hash)
            sections.append(
                (
                    f"Hay {duplicates} casos con la misma evidencia SHA-256."
                    if duplicates > 1
                    else "No hay otros casos con la misma evidencia SHA-256."
                )
                + " Para similitud visual (pHash), revisa la pestaña Evidencia digital."
            )
            citations.append("campo:image_hash")

        if _matches(normalized, ("revis", "paso", "siguiente", "recomienda", "primero", "hago")):
            intents.append("pasos")
            sections.extend(
                _review_steps(case, duplicates=self._cases.count_by_hash(case.image_hash))
            )
            citations.append(f"campo:status={case.status.value}")

        specific = bool(intents)
        if _matches(normalized, ("resume", "resumen", "evidencia", "caso")) or not intents:
            intents.append("resumen")
            summary = case.explanation.get("human_summary")
            sections.append(str(summary) if summary else _case_summary(case))
            citations.append("campo:explanation")

        if not sections:
            sections.append(
                "No tengo una señal específica para esa pregunta. Puedo explicar la "
                "prioridad, el score y el umbral, los metadatos, los detectores o los "
                "pasos de revisión."
            )
        sections.append(
            "El bot solo orienta la revisión: la clasificación y el cierre los decide una persona."
        )
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text=" ".join(sections),
            provider="rules",
            citations=tuple(dict.fromkeys(citations)),
            details={
                "suggestions": list(_REVIEW_PROMPTS),
                "menu": _menu(case),
                "intents": intents,
                "specific": specific,
                "grounded": True,
                "decision": "humana",
            },
        )


class ReviewMenu:
    """Menú de opciones del asistente sin enviar un mensaje al chat."""

    key = "review_menu"
    label = "Menú del asistente"
    description = "Opciones agrupadas por caso, preguntas frecuentes e imagen."
    requires_provider = False

    def __init__(self, cases: CaseRepository) -> None:
        self._cases = cases

    def run(self, provider: LlmProvider | None, context: AiContext) -> AiResult:
        case: Case | None = None
        if context.case_id:
            case = self._cases.get(context.case_id)
            if case is None:
                raise NotFoundError(f"caso no encontrado: {context.case_id}")
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text="Elige una opción o escribe tu pregunta.",
            provider="rules",
            citations=(f"caso:{case.id}",) if case is not None else (),
            details={"menu": _menu(case), "grounded": case is not None},
        )


class DraftNote:
    """Borrador de observación redactado por el proveedor de lenguaje."""

    key = "draft_note"
    label = "Redactar observación"
    description = "Propone una observación editable a partir de las señales del caso."
    requires_provider = True

    def __init__(self, cases: CaseRepository) -> None:
        self._cases = cases

    def run(self, provider: LlmProvider | None, context: AiContext) -> AiResult:
        if not context.case_id:
            raise ValidationError("indica el caso para redactar la observación")
        case = self._cases.get(context.case_id)
        if case is None:
            raise NotFoundError(f"caso no encontrado: {context.case_id}")
        if provider is None:
            raise ValidationError("no hay proveedor de IA disponible")
        text = provider.complete(_draft_prompt(case), context=context)
        return AiResult(
            capability=self.key,
            status=STATUS_OK,
            text=text.strip(),
            provider=provider.key,
            citations=(f"caso:{case.id}", "campo:score", "campo:metadata"),
            details={"draft": True, "requires_human_approval": True},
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
        registry: dict[str, AiCapability] = {
            CaseExplainer.key: CaseExplainer(cases),
            ReviewAssistant.key: ReviewAssistant(cases),
            ReviewMenu.key: ReviewMenu(cases),
            DraftNote.key: DraftNote(cases),
        }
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


def _menu(case: Case | None) -> dict[str, list[str]]:
    """Opciones navegables del asistente, agrupadas por tema."""
    faq = [
        "¿Qué significan el score y el umbral?",
        "¿Qué es ELA?",
        "¿Qué es el pHash?",
        "¿Qué es C2PA?",
        "¿Qué diferencia hay entre un deepfake y una imagen generada por IA?",
    ]
    image = [
        "¿Qué metadatos tiene esta imagen?",
        "¿Qué detectores la marcaron?",
        "¿Qué zonas activó el modelo?",
        "¿Hay casos similares?",
        "¿Qué debo revisar primero?",
    ]
    if case is None:
        return {
            "Asistente": ["¿Qué puedes hacer?", "¿Cómo se decide un caso?"],
            "Preguntas frecuentes": faq,
            "Sobre imágenes": image,
        }
    return {
        "Este caso": [
            "¿Por qué este caso tiene esta prioridad?",
            "Resume la evidencia del caso",
            "¿Qué debo revisar primero?",
        ],
        "Preguntas frecuentes": faq,
        "Sobre la imagen": image,
    }


def _normalize(text: str) -> str:
    """Minusculas sin acentos para comparar palabras clave."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _matches(text: str, words: Sequence[str]) -> bool:
    return any(word in text for word in words)


def _metadata_summary(case: Case) -> str:
    metadata = case.metadata or {}
    parts: list[str] = []
    width, height = metadata.get("width"), metadata.get("height")
    if width and height:
        parts.append(f"resolución {int(width)}x{int(height)}")
    if metadata.get("format"):
        parts.append(f"formato {metadata['format']}")
    if metadata.get("camera"):
        parts.append(f"cámara {metadata['camera']}")
    if metadata.get("device"):
        parts.append(f"dispositivo {metadata['device']}")
    software = metadata.get("software") or []
    if software:
        parts.append("software " + ", ".join(str(item) for item in software[:3]))
    generative = metadata.get("generative_tools") or []
    if generative:
        parts.append("herramientas generativas " + ", ".join(str(item) for item in generative[:3]))
    if metadata.get("exif_present") is False:
        parts.append("sin metadatos EXIF")
    flags = [
        str(flag.get("label"))
        for flag in metadata.get("flags", [])
        if isinstance(flag, dict) and flag.get("label")
    ]
    if flags:
        parts.append("alertas " + ", ".join(flags[:3]))
    if not parts:
        return "No hay metadatos legibles registrados para este caso."
    return "Metadatos: " + "; ".join(parts) + "."


def _detections_summary(case: Case) -> str:
    detections = case.detections or {}
    if not detections:
        return "No hay detectores registrados para este caso."
    alarming = [
        str(item.get("label"))
        for item in detections.values()
        if isinstance(item, dict) and item.get("alarming")
    ]
    unavailable = [
        str(item.get("label"))
        for item in detections.values()
        if isinstance(item, dict) and item.get("status") == "not_available"
    ]
    available = [
        str(item.get("label"))
        for item in detections.values()
        if isinstance(item, dict) and item.get("status") != "not_available"
    ]
    parts: list[str] = []
    if available:
        parts.append("disponibles: " + ", ".join(available))
    if alarming:
        parts.append("marcaron señal: " + ", ".join(alarming))
    if unavailable:
        parts.append("no disponibles: " + ", ".join(unavailable))
    return "Detectores: " + "; ".join(parts) + "."


def _review_steps(case: Case, *, duplicates: int = 1) -> list[str]:
    steps: list[str] = []
    if case.status.is_closed:
        steps.append(
            "El caso ya está cerrado: revisa el historial y si espera validación del auditor."
        )
    else:
        steps.append(
            "Ruta sugerida: 1) confirma la identidad de la evidencia (SHA-256/pHash); "
            "2) contrasta el score con metadatos y análisis forense; "
            "3) revisa el mapa de calor; 4) clasifica Real/Fake con observaciones; "
            "5) cierra o escala."
        )
    if case.low_confidence:
        steps.append("El modelo no es concluyente: la revisión manual debe pesar más que el score.")
    if (case.metadata or {}).get("generative_tools"):
        steps.append(
            "Los metadatos nombran herramientas generativas: contrástalos con la evidencia visual."
        )
    if duplicates > 1:
        steps.append(
            f"Hay {duplicates} casos con la misma evidencia SHA-256: compara sus decisiones."
        )
    return steps


def _case_summary(case: Case) -> str:
    return (
        f"Caso {case.id}: el modelo estimó {case.score * 100:.1f}% de probabilidad de "
        f"síntesis con umbral {case.threshold:.2f}, prioridad {case.risk_level.label} "
        f"y estado {case.status.label}."
    )


def _draft_prompt(case: Case) -> str:
    priority = case.explanation.get("priority") or {}
    factors = [
        f"{item.get('label')}: {item.get('value')}"
        for item in case.explanation.get("factors", [])
        if isinstance(item, dict)
    ][:6]
    signals = [str(item) for item in case.explanation.get("signals", [])][:4]
    metadata = case.metadata or {}
    return (
        "Eres un asistente de un analista antifraude. Redacta una observación breve "
        f"(máximo 120 palabras) en español para el caso {case.id}.\n"
        "Datos verificados:\n"
        f"- score del modelo: {case.score:.4f}; umbral: {case.threshold:.2f}; "
        f"resultado del modelo: {case.result.label}; prioridad: {case.risk_level.label}.\n"
        f"- estado: {case.status.label}; baja confianza: {'sí' if case.low_confidence else 'no'}.\n"
        f"- prioridad explicada: {priority.get('label', 'no registrada')}.\n"
        f"- factores: {'; '.join(factors) or 'sin factores'}.\n"
        f"- señales: {' '.join(signals) or 'sin señales específicas'}.\n"
        f"- metadatos: software={metadata.get('software') or []}; "
        f"generativas={metadata.get('generative_tools') or []}.\n"
        "Reglas: no afirmes fraude ni culpabilidad; no inventes datos que no estén aquí; "
        "no propongas bloquear ni sancionar; distingue el resultado del modelo de la "
        "decisión humana. Devuelve solo la observación, sin comillas ni encabezados."
    )


__all__ = ["AiService", "CaseExplainer", "DraftNote", "ReviewAssistant", "ReviewMenu"]
