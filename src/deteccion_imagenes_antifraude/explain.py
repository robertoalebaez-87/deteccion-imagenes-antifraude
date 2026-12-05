"""Explicacion legible de una evaluacion, derivada de sus propios campos.

No inventa evidencia: traduce a lenguaje natural los numeros que el modelo
produjo (score, umbral, piso de confianza, fuente) y delimita lo que el modelo
no puede afirmar. El registro auditable no cambia: la explicacion es
reproducible a partir de el.
"""

from __future__ import annotations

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
