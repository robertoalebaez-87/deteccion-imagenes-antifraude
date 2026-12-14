"""Proveedor local de Ollama sin red real."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from deteccion_imagenes_antifraude.domain.ai import AiContext
from deteccion_imagenes_antifraude.domain.errors import AiProviderError, ValidationError
from deteccion_imagenes_antifraude.infrastructure.llm import OllamaProvider

CONTEXT = AiContext(capability="draft_note")


class _Response:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._payload


def test_complete_envia_el_prompt_y_devuelve_la_respuesta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    captured: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _Response(json.dumps({"response": "  observación  "}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaProvider(model="qwen3.5:4b", timeout=12.0)

    # Act
    text = provider.complete("hola", context=CONTEXT)

    # Assert
    assert text == "observación"
    assert provider.available() is True
    assert captured["url"] == "http://127.0.0.1:11434/api/generate"
    assert captured["body"]["model"] == "qwen3.5:4b"
    assert captured["body"]["prompt"] == "hola"
    assert captured["body"]["stream"] is False
    assert captured["timeout"] == 12.0


def test_complete_traduce_la_caida_de_red(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None):
        raise urllib.error.URLError("sin conexión")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaProvider(model="qwen3.5:4b")

    # Act / Assert
    with pytest.raises(AiProviderError, match="Ollama"):
        provider.complete("hola", context=CONTEXT)


def test_complete_rechaza_respuesta_vacia(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda request, timeout=None: _Response(json.dumps({"response": " "}).encode("utf-8")),
    )
    provider = OllamaProvider(model="qwen3.5:4b")

    # Act / Assert
    with pytest.raises(AiProviderError, match="vacia"):
        provider.complete("hola", context=CONTEXT)


@pytest.mark.parametrize(
    ("model", "base_url"),
    [("", "http://127.0.0.1:11434"), ("qwen", "ftp://127.0.0.1")],
)
def test_configuracion_invalida(model: str, base_url: str) -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValidationError):
        OllamaProvider(model=model, base_url=base_url)
