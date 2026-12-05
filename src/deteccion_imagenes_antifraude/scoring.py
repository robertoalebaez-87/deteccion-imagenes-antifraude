"""Calculo de score, etiqueta y recomendacion."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .entities import Label, Recommendation

_FAKE_TOKENS = ("fake", "ai", "artificial", "deepfake", "synthetic", "generated")
_REAL_TOKENS = ("real", "authentic", "genuine")


def clamp_unit(value: float) -> float:
    """Recorta un valor al rango [0, 1]."""
    return max(0.0, min(1.0, float(value)))


def softmax(logits: Sequence[float]) -> list[float]:
    """Convierte logits en probabilidades que suman 1."""
    if not logits:
        raise ValueError("logits no puede estar vacio")
    highest = max(logits)
    exponentials = [math.exp(value - highest) for value in logits]
    total = sum(exponentials)
    return [value / total for value in exponentials]


@dataclass(frozen=True, slots=True)
class ScoringResult:
    """Resultado del scoring: etiqueta, score y recomendacion."""

    label: Label
    score: float
    low_confidence: bool
    recommendation: Recommendation


def aggregate_fake_probability(
    probabilities: Sequence[float], id2label: Mapping[int, str]
) -> float:
    """Suma la probabilidad de las etiquetas asociadas a "fake".

    Si no reconoce ninguna etiqueta, asume un modelo binario (real, fake).
    """
    fake = 0.0
    real = 0.0
    for index, probability in enumerate(probabilities):
        label = id2label.get(index, "").lower()
        if any(token in label for token in _FAKE_TOKENS):
            fake += probability
        elif any(token in label for token in _REAL_TOKENS):
            real += probability
    if fake == 0.0 and real == 0.0:
        fake = probabilities[1] if len(probabilities) > 1 else 0.0
    return clamp_unit(fake)


def score_from_probabilities(
    probabilities: Sequence[float],
    id2label: Mapping[int, str],
    *,
    threshold: float,
    confidence_floor: float,
) -> ScoringResult:
    """Deriva el score, la etiqueta y la recomendacion a partir de probabilidades."""
    score = aggregate_fake_probability(probabilities, id2label)
    label: Label = "fake" if score >= threshold else "real"
    recommendation: Recommendation = "review_priority" if label == "fake" else "standard_flow"
    low_confidence = max(probabilities) < confidence_floor if probabilities else True
    return ScoringResult(label, score, low_confidence, recommendation)


def score_from_logits(
    logits: Sequence[float],
    id2label: Mapping[int, str],
    *,
    threshold: float,
    confidence_floor: float,
) -> ScoringResult:
    """Igual que `score_from_probabilities` pero partiendo de logits."""
    return score_from_probabilities(
        softmax(logits),
        id2label,
        threshold=threshold,
        confidence_floor=confidence_floor,
    )
