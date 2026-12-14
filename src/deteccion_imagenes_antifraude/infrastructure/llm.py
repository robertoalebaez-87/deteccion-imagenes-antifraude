"""Proveedores de IA de la plataforma.

Por defecto no hay modelo de lenguaje: la aplicacion funciona completa sin IA
generativa y las capacidades que la requieren se declaran no disponibles. Un
proveedor local (Ollama) o una API compatible se conecta aqui sin tocar los
servicios ni la interfaz.
"""

from __future__ import annotations

from ..domain.ai import AiContext


class UnavailableProvider:
    """Proveedor nulo: no hay modelo de lenguaje configurado."""

    key = "none"
    label = "Sin proveedor de IA"

    def available(self) -> bool:
        return False

    def complete(self, prompt: str, *, context: AiContext) -> str:
        raise RuntimeError("no hay proveedor de IA configurado")


__all__ = ["UnavailableProvider"]
