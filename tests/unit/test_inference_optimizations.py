"""Optimizaciones de latencia del analisis: cache, recorte y warm-up."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import numpy as np
from PIL import Image

from deteccion_imagenes_antifraude.inference import (
    DEFAULT_MODEL_REVISION,
    Prediction,
    _heatmap_data_url,
    _remember_prediction,
    _take_prediction,
    configure_model_revision,
    model_revision,
)
from deteccion_imagenes_antifraude.services import analysis_service as module
from deteccion_imagenes_antifraude.services.analysis_service import AnalysisService
from deteccion_imagenes_antifraude.settings import Settings


def _service(**kwargs: object) -> AnalysisService:
    """Construye el servicio sin infraestructura: solo interesan los dobles."""
    return AnalysisService(
        settings=Settings(jwt_secret="x" * 32),
        cases=None,  # type: ignore[arg-type]
        case_repository=None,  # type: ignore[arg-type]
        users=None,  # type: ignore[arg-type]
        storage=None,  # type: ignore[arg-type]
        **kwargs,
    )


def test_revision_del_modelo_se_configura() -> None:
    # Arrange / Act
    try:
        configure_model_revision("abc123")
        configurada = model_revision()
    finally:
        configure_model_revision(None)

    # Assert
    assert configurada == "abc123"
    assert model_revision() == DEFAULT_MODEL_REVISION


def test_prediccion_cacheada_se_consume_una_vez(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "imagen.png"
    Image.new("RGB", (8, 8)).save(path)
    prediction = Prediction((0.2, 0.8), {0: "real", 1: "fake"}, "modelo", "local")

    # Act
    _remember_prediction(path, prediction)
    first = _take_prediction(path)
    second = _take_prediction(path)

    # Assert
    assert first == prediction
    assert second is None


def test_heatmap_limita_el_ancho_antes_de_componer() -> None:
    # Arrange
    rgb = Image.new("RGB", (2000, 1000), (10, 20, 30))
    heat = np.linspace(0, 1, 49, dtype=np.float32).reshape(7, 7)

    # Act
    data_url = _heatmap_data_url(heat, rgb)

    # Assert
    header, _, payload = data_url.partition(",")
    assert header == "data:image/png;base64"
    with Image.open(io.BytesIO(base64.b64decode(payload))) as image:
        assert image.format == "PNG"
        assert image.size == (1024, 512)


def test_warm_up_se_omite_con_dobles(monkeypatch) -> None:
    # Arrange
    called: list[bool] = []
    monkeypatch.setattr(module, "warm_up_model", lambda: called.append(True))
    service = _service(evaluator=lambda *_: None, saliency=lambda *_: None)

    # Act
    service.warm_up()

    # Assert
    assert called == []


def test_warm_up_lanza_hilo_con_el_motor_real(monkeypatch) -> None:
    # Arrange
    called: list[bool] = []
    monkeypatch.setattr(module, "warm_up_model", lambda: called.append(True))

    class _Thread:
        def __init__(self, *, target, name, daemon) -> None:
            self._target = target

        def start(self) -> None:
            self._target()

    monkeypatch.setattr(module.threading, "Thread", _Thread)
    service = _service()

    # Act
    service.warm_up()

    # Assert
    assert called == [True]
