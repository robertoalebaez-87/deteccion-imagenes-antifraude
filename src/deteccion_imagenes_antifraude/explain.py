"""Explicacion legible de una evaluacion, derivada de sus propios campos.

No inventa evidencia: traduce a lenguaje natural los numeros que el modelo
produjo (score, umbral, piso de confianza, fuente) y delimita lo que el modelo
no puede afirmar. El registro auditable no cambia: la explicacion es
reproducible a partir de el.
"""

from __future__ import annotations

from typing import Any

from .entities import Evaluation

DEFAULT_THRESHOLD = 0.5
CONFIDENCE_FLOOR = 0.6


def _label_at(score: float, threshold: float) -> str:
    return "fake" if score >= threshold else "real"


def explain_evaluation(evaluation: Evaluation, *, has_saliency: bool = False) -> dict[str, object]:
    """Devuelve un resumen y una lista de razones verificables sobre el resultado."""
    score = evaluation.score
    threshold = evaluation.threshold
    is_fake = evaluation.label == "fake"
    margin = abs(score - threshold)
    pct = score * 100

    if is_fake:
        summary = f"El modelo favorece la clase fake: score {score:.2f} >= tau {threshold:.2f}."
        first = (
            f"Probabilidad estimada de imagen sintetica: {pct:.1f}%, por encima del "
            f"umbral tau={threshold:.2f} (+{margin * 100:.1f} puntos)."
        )
    else:
        summary = f"El modelo favorece la clase real: score {score:.2f} < tau {threshold:.2f}."
        first = (
            f"Probabilidad estimada de imagen sintetica: {pct:.1f}%, por debajo del "
            f"umbral tau={threshold:.2f} (-{margin * 100:.1f} puntos)."
        )

    reasons = [first]

    if abs(threshold - DEFAULT_THRESHOLD) > 1e-9:
        alternative = _label_at(score, DEFAULT_THRESHOLD)
        reasons.append(
            f"La etiqueta depende del umbral: con tau={DEFAULT_THRESHOLD:.2f} el caso "
            f"seria '{alternative}'."
        )

    if evaluation.low_confidence:
        reasons.append(
            "El modelo no es concluyente: su probabilidad maxima quedo por debajo del "
            f"piso de confianza ({CONFIDENCE_FLOOR:.2f}). Conviene revision humana."
        )
    else:
        reasons.append(
            f"La probabilidad maxima supera el piso de confianza ({CONFIDENCE_FLOOR:.2f})."
        )

    if evaluation.source == "external":
        reasons.append("La inferencia se hizo en un Space externo (MaaS), no en el modelo local.")

    limit = (
        "El score es una probabilidad global de la imagen completa: el modelo no "
        "senaliza artefactos concretos."
    )
    if has_saliency:
        limit += " El mapa de calor resalta las zonas que mas pesaron en su clase dominante."
    reasons.append(limit)

    return {
        "summary": summary,
        "reasons": reasons,
        "margin": round(margin, 4),
        "label_at_default_threshold": _label_at(score, DEFAULT_THRESHOLD),
    }


def build_case_explanation(
    evaluation: Evaluation,
    *,
    metadata: dict[str, Any] | None = None,
    detections: dict[str, Any] | None = None,
    forensics: dict[str, Any] | None = None,
    has_saliency: bool = False,
) -> dict[str, Any]:
    """Explicacion en dos niveles: tecnica y entendible para no especialistas.

    Todo se deriva de la evaluacion, los metadatos y los detectores. No se
    afirma un artefacto que no se haya medido; cuando no hay evidencia
    especifica, se declara que el resultado es una probabilidad global.
    """
    base = explain_evaluation(evaluation, has_saliency=has_saliency)
    metadata = metadata or {}
    detections = detections or {}
    forensics = forensics or {}

    score = evaluation.score
    threshold = evaluation.threshold
    is_fake = evaluation.label == "fake"
    confidence = max(score, 1.0 - score)
    result_word = "fake" if is_fake else "real"
    factors: list[dict[str, Any]] = [
        {
            "key": "model_score",
            "label": "Probabilidad de sintesis",
            "value": f"{score * 100:.1f}%",
            "weight": 1.0,
            "direction": "fake" if is_fake else "real",
            "detail": (
                "El modelo asigna esta probabilidad a que la imagen haya sido "
                "generada o manipulada con IA."
            ),
        },
        {
            "key": "threshold_margin",
            "label": "Margen frente al umbral",
            "value": (
                f"{'+' if score >= threshold else chr(0x2212)}"
                f"{abs(score - threshold) * 100:.1f} pts"
            ),
            "weight": round(min(1.0, abs(score - threshold) / 0.5), 2),
            "direction": "fake" if is_fake else "real",
            "detail": (
                f"El umbral tau es {threshold:.2f}. La etiqueta {result_word} depende "
                "de este margen."
            ),
        },
        {
            "key": "model_confidence",
            "label": "Confianza del modelo",
            "value": f"{confidence * 100:.1f}%",
            "weight": round(confidence, 2),
            "direction": (
                "neutral" if evaluation.low_confidence else ("fake" if is_fake else "real")
            ),
            "detail": (
                "Confianza baja: conviene revision humana."
                if evaluation.low_confidence
                else "La probabilidad maxima supera el piso de confianza configurado."
            ),
        },
    ]

    software = metadata.get("software") or []
    generative = metadata.get("generative_tools") or []
    if software:
        factors.append(
            {
                "key": "metadata_software",
                "label": "Software en metadatos",
                "value": ", ".join(software)[:80],
                "weight": 0.7 if generative else 0.35,
                "direction": "fake" if generative else "neutral",
                "detail": (
                    "Firma de herramienta generativa en metadatos."
                    if generative
                    else "Software de edicion declarado; requiere contexto."
                ),
            }
        )
    if forensics.get("available"):
        index = float(forensics.get("manipulation_index", 0.0))
        factors.append(
            {
                "key": "forensics",
                "label": "Indicios forenses",
                "value": f"indice {index:.2f}",
                "weight": round(index, 2),
                "direction": "fake" if index >= 0.55 else "neutral",
                "detail": ("Zonas con diferencias de compresion o ruido que sugieren retoque."),
            }
        )

    alarming = [
        str(signal.get("label"))
        for signal in detections.values()
        if isinstance(signal, dict) and signal.get("alarming")
    ]
    if alarming:
        factors.append(
            {
                "key": "detections",
                "label": "Detectores con senal",
                "value": ", ".join(alarming),
                "weight": 0.8,
                "direction": "fake",
                "detail": "Al menos un detector especializado marco la imagen como sospechosa.",
            }
        )

    signals = _plain_signals(
        evaluation=evaluation,
        metadata=metadata,
        detections=detections,
        forensics=forensics,
        alarming=alarming,
    )
    human_summary = _human_summary(
        evaluation=evaluation,
        metadata=metadata,
        detections=detections,
        forensics=forensics,
        alarming=alarming,
    )

    limitations = [
        "El score es una probabilidad global de la imagen completa: el modelo no "
        "determina culpabilidad ni fraude.",
        "Los metadatos y el analisis forense aportan indicios contextuales; no son "
        "pruebas concluyentes.",
        "La decision final corresponde al analista y debe considerar el contexto del caso.",
    ]
    unavailable = [
        str(signal.get("label"))
        for signal in detections.values()
        if isinstance(signal, dict) and signal.get("status") == "not_available"
    ]
    if unavailable:
        limitations.append(
            "Capacidades no disponibles en este despliegue: " + ", ".join(unavailable) + "."
        )

    return {
        **base,
        "human_summary": human_summary,
        "factors": factors,
        "signals": signals,
        "confidence": round(confidence, 4),
        "limitations": limitations,
        "result": result_word,
        "threshold": threshold,
        "score": score,
    }


def _plain_signals(
    *,
    evaluation: Evaluation,
    metadata: dict[str, Any],
    detections: dict[str, Any],
    forensics: dict[str, Any],
    alarming: list[str],
) -> list[str]:
    signals: list[str] = []
    if evaluation.label == "fake":
        signals.append(
            "El patron global de la imagen se parece mas a muestras sinteticas que a "
            "fotografias reales."
        )
    if evaluation.low_confidence:
        signals.append("La decision esta cerca de la frontera: el modelo no es concluyente.")
    if metadata.get("generative_tools"):
        signals.append("Los metadatos nombran una herramienta de generacion por IA.")
    if metadata.get("editing_tools") and not metadata.get("generative_tools"):
        signals.append("La imagen declara haber pasado por software de edicion.")
    if forensics.get("available") and float(forensics.get("manipulation_index", 0)) >= 0.3:
        signals.append(
            "El analisis de compresion detecto zonas con un historial distinto, "
            "compatible con retoque o recomposicion."
        )
    if (metadata.get("width") or 0) < 256 or (metadata.get("height") or 0) < 256:
        signals.append("La resolucion es baja y limita el detalle disponible.")
    if alarming:
        signals.append("Detectores especializados marcaron senales: " + ", ".join(alarming) + ".")
    if not signals:
        signals.append(
            "No se identificaron artefactos especificos: el resultado se basa en la "
            "probabilidad global del modelo."
        )
    return signals


def _human_summary(
    *,
    evaluation: Evaluation,
    metadata: dict[str, Any],
    detections: dict[str, Any],
    forensics: dict[str, Any],
    alarming: list[str],
) -> str:
    score = evaluation.score
    threshold = evaluation.threshold
    is_fake = evaluation.label == "fake"
    confidence = max(score, 1.0 - score)
    confidence_text = (
        "alta"
        if confidence >= 0.8 and not evaluation.low_confidence
        else ("moderada" if not evaluation.low_confidence else "baja")
    )
    first = (
        f"El modelo analizo la imagen completa y estimo un {score * 100:.0f}% de "
        f"probabilidad de que haya sido generada o manipulada con IA. "
        f"Como ese valor {'supera' if is_fake else 'no alcanza'} el umbral de decision "
        f"({threshold:.2f}), el caso se clasifica como "
        f"{'FAKE' if is_fake else 'REAL'}. La confianza del modelo es {confidence_text}."
    )
    notes: list[str] = []
    if metadata.get("generative_tools"):
        notes.append(
            "Los metadatos incluyen firmas de herramientas generativas, una senal "
            "contextual relevante."
        )
    elif metadata.get("editing_tools"):
        notes.append(
            "Los metadatos indican paso por software de edicion; no implica por si solo "
            "que el contenido sea falso."
        )
    if forensics.get("available"):
        index = float(forensics.get("manipulation_index", 0))
        if index >= 0.55:
            notes.append(
                "El analisis forense encontro diferencias de compresion o ruido "
                "relativamente altas que merecen revision manual."
            )
        elif index >= 0.3:
            notes.append(
                "El analisis forense muestra indicios moderados de retoque o recomposicion."
            )
        else:
            notes.append("El analisis forense no mostro inconsistencias relevantes.")
    if alarming:
        notes.append("Detectores adicionales marcaron: " + ", ".join(alarming) + ".")
    if evaluation.low_confidence:
        notes.append("El modelo no es concluyente; la revision humana debe pesar mas que el score.")
    return " ".join([first, *notes])
