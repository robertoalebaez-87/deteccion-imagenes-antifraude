"""Proveedor de embeddings de Ollama sin red real."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from deteccion_imagenes_antifraude.domain.errors import AiProviderError, ValidationError
from deteccion_imagenes_antifraude.infrastructure.llm import OllamaEmbeddingProvider


class _Response:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._payload


def test_embed_envia_modelo_y_devuelve_vectores(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    captured: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _Response(json.dumps({"embedding": [0.1, 0.2, 0.3]}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaEmbeddingProvider(model="bge-m3")

    # Act
    vectors = provider.embed(["documento", "rostro"])

    # Assert
    assert vectors == [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]]
    assert captured["url"] == "http://127.0.0.1:11434/api/embeddings"
    assert captured["body"]["model"] == "bge-m3"


def test_embed_traduce_caida_de_red(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None):
        raise urllib.error.URLError("sin conexión")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaEmbeddingProvider(model="bge-m3")

    # Act / Assert
    with pytest.raises(AiProviderError, match="embeddings"):
        provider.embed(["texto"])


def test_embed_rechaza_respuesta_sin_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda request, timeout=None: _Response(json.dumps({"embedding": []}).encode("utf-8")),
    )
    provider = OllamaEmbeddingProvider(model="bge-m3")

    # Act / Assert
    with pytest.raises(AiProviderError, match="embedding"):
        provider.embed(["texto"])


@pytest.mark.parametrize(
    ("model", "base_url"),
    [("", "http://127.0.0.1:11434"), ("bge-m3", "ftp://127.0.0.1")],
)
def test_configuracion_invalida(model: str, base_url: str) -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValidationError):
        OllamaEmbeddingProvider(model=model, base_url=base_url)
