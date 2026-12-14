"""Base de conocimiento del asistente y sus fuentes públicas."""

from __future__ import annotations

import pytest

from deteccion_imagenes_antifraude.services.knowledge_base import (
    CONCEPTS,
    concept_by_key,
    concept_prompts,
    match_concept,
    related_concepts,
)


def test_cada_concepto_cita_fuentes_publicas() -> None:
    # Arrange / Act / Assert
    assert CONCEPTS
    for concept in CONCEPTS:
        assert concept.sources, concept.key
        assert all(source.url.startswith("https://") for source in concept.sources)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("¿Qué es ELA?", "ela"),
        ("explica el EXIF de la foto", "exif"),
        ("¿qué significan el score y el umbral?", "score-threshold"),
        ("mapa de calor del modelo", "grad-cam"),
        ("¿qué es C2PA?", "c2pa"),
        ("hablame de kappa", "kappa"),
    ],
)
def test_reconoce_conceptos_por_alias(question: str, expected: str) -> None:
    # Arrange / Act
    concept = match_concept(question)

    # Assert
    assert concept is not None
    assert concept.key == expected


@pytest.mark.parametrize("question", ["hola", "explica esto", "dame un resumen"])
def test_no_inventa_un_concepto_si_no_hay_coincidencia(question: str) -> None:
    # Arrange / Act / Assert
    assert match_concept(question) is None


def test_alias_corto_no_coincide_dentro_de_otra_palabra() -> None:
    # "ia" no debe activar el concepto de deepfake dentro de "familia".
    assert match_concept("mi familia") is None


def test_conceptos_relacionados_y_prompts() -> None:
    # Arrange
    concept = concept_by_key("ela")

    # Act
    related = related_concepts(concept, limit=2)
    prompts = concept_prompts(limit=3)

    # Assert
    assert concept is not None
    assert len(related) == 2
    assert all(item.key != "ela" for item in related)
    assert len(prompts) == 3
    assert prompts[0].startswith("¿Qué es ")
