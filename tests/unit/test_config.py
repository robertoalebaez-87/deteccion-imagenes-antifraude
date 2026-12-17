"""Carga del umbral calibrado y precedencia de configuracion."""

from __future__ import annotations

from pathlib import Path

import pytest

from deteccion_imagenes_antifraude.config import load_config
from deteccion_imagenes_antifraude.errors import ConfigurationError


def _threshold_file(tmp_path: Path, value: str) -> Path:
    path = tmp_path / "threshold.yaml"
    path.write_text(f"threshold: {value}\ncalibrated_on: val\n", encoding="utf-8")
    return path


def test_usa_el_umbral_calibrado(tmp_path: Path) -> None:
    # Arrange
    path = _threshold_file(tmp_path, "0.83")

    # Act
    config = load_config(
        path=tmp_path / "config.toml",
        threshold_path=path,
        environ={},
    )

    # Assert
    assert config.threshold == pytest.approx(0.83)


def test_el_entorno_prevalece_sobre_el_umbral(tmp_path: Path) -> None:
    # Arrange
    path = _threshold_file(tmp_path, "0.83")

    # Act
    config = load_config(
        threshold_path=path,
        environ={"DETECCION_THRESHOLD": "0.2"},
    )

    # Assert
    assert config.threshold == pytest.approx(0.2)


def test_umbral_no_numerico_es_error_de_configuracion(tmp_path: Path) -> None:
    # Arrange
    path = _threshold_file(tmp_path, "no-es-numero")

    # Act / Assert
    with pytest.raises(ConfigurationError, match="umbral"):
        load_config(threshold_path=path, environ={})


def test_umbral_fuera_de_rango_es_error_de_configuracion(tmp_path: Path) -> None:
    # Arrange
    path = _threshold_file(tmp_path, "1.5")

    # Act / Assert
    with pytest.raises(ConfigurationError):
        load_config(threshold_path=path, environ={})
