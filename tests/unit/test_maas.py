"""Pruebas del cliente MaaS (TST-04): sin torch, timeout y normalizacion."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude import maas
from deteccion_imagenes_antifraude.maas import MaasClient, MaasTimeoutError, parse_response


def test_modulo_maas_no_importa_torch() -> None:
    source = Path(maas.__file__).read_text(encoding="utf-8")
    assert "import torch" not in source
    assert "from torch" not in source


@pytest.mark.parametrize(
    ("raw", "expected_fake"),
    [
        ("Verdict: FAKE\nConfidence: 87.3%", 0.873),
        ("Verdict: REAL\nConfidence: 70.0%", 0.30),
        ("Verdict: FAKE\nConfidence: 0%", 0.0),
        ("Verdict: REAL\nConfidence: 100%", 0.0),
    ],
)
def test_normalizacion_esta_en_rango_01(raw: str, expected_fake: float) -> None:
    score = parse_response(raw)
    assert score.probabilities[1] == pytest.approx(expected_fake, abs=1e-9)
    assert 0.0 <= score.probabilities[0] <= 1.0
    assert 0.0 <= score.probabilities[1] <= 1.0
    assert score.probabilities[0] + score.probabilities[1] == pytest.approx(1.0)


def test_respuesta_inesperada_lanza_valueerror() -> None:
    with pytest.raises(ValueError):
        parse_response("esto no es una respuesta valida")


def test_predict_devuelve_score_normalizado(tmp_path: Path) -> None:
    image_path = tmp_path / "muestra.png"
    image_path.write_bytes(b"x")
    client = MaasClient(remote_call=lambda _p, _t: "Verdict: FAKE\nConfidence: 80.0%")
    score = client.predict(image_path, None)
    assert score.probabilities[1] == pytest.approx(0.8)
    assert score.model_version == maas.EXTERNAL_SPACE_NAME


def test_timeout_controlado_levanta_maas_timeout(tmp_path: Path) -> None:
    image_path = tmp_path / "muestra.png"
    image_path.write_bytes(b"x")

    def _slow(_p: Path, _t: str | None) -> str:
        time.sleep(5)
        return "Verdict: FAKE\nConfidence: 90%"

    client = MaasClient(timeout_seconds=0.1, remote_call=_slow)
    with pytest.raises(MaasTimeoutError):
        client.predict(image_path, None)
