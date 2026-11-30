"""Deteccion Imagenes Antifraude — prueba de humo."""

from __future__ import annotations

import deteccion_imagenes_antifraude


def test_el_paquete_expone_una_version() -> None:
    # Arrange / Act
    version = getattr(deteccion_imagenes_antifraude, "__version__", None)

    # Assert
    assert version is not None
    assert isinstance(version, str)
