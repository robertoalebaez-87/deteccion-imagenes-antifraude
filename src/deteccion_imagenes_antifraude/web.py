"""Punto de entrada ASGI de la aplicacion.

Se conserva el modulo historico `web` para que `uvicorn
deteccion_imagenes_antifraude.web:app` siga funcionando. Toda la aplicacion se
construye en `api.app.create_app`.
"""

from __future__ import annotations

from .api.app import create_app

app = create_app()

__all__ = ["app", "create_app"]
