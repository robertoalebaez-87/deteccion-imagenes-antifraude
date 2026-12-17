"""Sugerencias ortograficas sin autocorreccion."""

from __future__ import annotations

import pytest

from deteccion_imagenes_antifraude.domain.errors import ValidationError
from deteccion_imagenes_antifraude.services.spelling_service import SpellingService


def test_sugiere_palabra_dudosa_con_posicion() -> None:
    # Arrange
    service = SpellingService()

    # Act
    suggestions = service.check("holaa mundo")

    # Assert
    assert suggestions
    assert suggestions[0].word == "holaa"
    assert (suggestions[0].start, suggestions[0].end) == (0, 5)
    assert "hola" in suggestions[0].suggestions


def test_ignora_urls_correos_hashes_y_terminos_del_dominio() -> None:
    # Arrange
    service = SpellingService()
    text = (
        "contacto juan@example.com https://ejemplo.test/foto 9f2c1a77 webhook deepfake antifraude"
    )

    # Act
    suggestions = service.check(text)

    # Assert
    assert suggestions == []


def test_texto_vacio_y_limite() -> None:
    # Arrange
    service = SpellingService()

    # Act / Assert
    assert service.check("   ") == []
    with pytest.raises(ValidationError, match="2000"):
        service.check("a" * 2001)
