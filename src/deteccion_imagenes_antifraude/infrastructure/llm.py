"""Proveedores de IA de la plataforma.

Por defecto no hay modelo de lenguaje: la aplicacion funciona completa sin IA
generativa y las capacidades que la requieren se declaran no disponibles. El
proveedor local (Ollama) se configura por entorno y se inyecta en la raiz de
composicion, sin tocar los servicios ni la interfaz.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from urllib.parse import urlsplit

from ..domain.ai import AiContext
from ..domain.errors import AiProviderError, ValidationError


class UnavailableProvider:
    """Proveedor nulo: no hay modelo de lenguaje configurado."""

    key = "none"
    label = "Sin proveedor de IA"

    def available(self) -> bool:
        return False

    def complete(self, prompt: str, *, context: AiContext) -> str:
        raise AiProviderError("no hay proveedor de IA configurado")


class OllamaProvider:
    """Cliente minimo de Ollama (`POST /api/generate`), local por defecto."""

    key = "ollama"
    label = "Ollama (local)"

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 60.0,
    ) -> None:
        parsed = urlsplit((base_url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("la URL de Ollama debe ser http o https")
        if not (model or "").strip():
            raise ValidationError("indica el modelo de Ollama")
        if timeout <= 0:
            raise ValidationError("el timeout de IA debe ser mayor que 0")
        self._base_url = base_url.strip().rstrip("/")
        self._model = model.strip()
        self._timeout = timeout

    def available(self) -> bool:
        """Configurado; una caida real se reporta al invocar `complete`."""
        return True

    def complete(self, prompt: str, *, context: AiContext) -> str:
        """Genera texto con el modelo local y devuelve solo la respuesta."""
        body = json.dumps(
            {
                "model": self._model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.2},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self._base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AiProviderError("no se pudo contactar el proveedor de IA local (Ollama)") from exc
        except json.JSONDecodeError as exc:
            raise AiProviderError("Ollama devolvio una respuesta ilegible") from exc
        text = str(payload.get("response") or "").strip()
        if not text:
            raise AiProviderError("Ollama devolvio una respuesta vacia")
        return text


class UnavailableEmbeddingProvider:
    """Proveedor nulo: no hay modelo de embeddings configurado."""

    key = "none"
    label = "Sin embeddings"

    def available(self) -> bool:
        return False

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise AiProviderError("no hay proveedor de embeddings configurado")


class OllamaEmbeddingProvider:
    """Embeddings locales con Ollama (`POST /api/embeddings`)."""

    key = "ollama"
    label = "Ollama (embeddings)"

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 60.0,
    ) -> None:
        parsed = urlsplit((base_url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("la URL de Ollama debe ser http o https")
        if not (model or "").strip():
            raise ValidationError("indica el modelo de embeddings de Ollama")
        if timeout <= 0:
            raise ValidationError("el timeout de IA debe ser mayor que 0")
        self._base_url = base_url.strip().rstrip("/")
        self._model = model.strip()
        self._timeout = timeout

    def available(self) -> bool:
        """Configurado; una caida real se reporta al invocar `embed`."""
        return True

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Vector por texto, en orden; una respuesta invalida es error."""
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        body = json.dumps({"model": self._model, "prompt": text}).encode("utf-8")
        request = urllib.request.Request(
            f"{self._base_url}/api/embeddings",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AiProviderError(
                "no se pudo contactar el proveedor de embeddings local (Ollama)"
            ) from exc
        except json.JSONDecodeError as exc:
            raise AiProviderError("Ollama devolvio embeddings ilegibles") from exc
        vector = payload.get("embedding")
        if not isinstance(vector, list) or not vector:
            raise AiProviderError("Ollama no devolvio un embedding valido")
        return [float(value) for value in vector]


__all__ = [
    "OllamaEmbeddingProvider",
    "OllamaProvider",
    "UnavailableEmbeddingProvider",
    "UnavailableProvider",
]
