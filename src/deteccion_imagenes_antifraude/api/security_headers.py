"""Cabeceras HTTP de seguridad para la plataforma.

Cada respuesta recibe protecciones de base contra *sniffing*, *clickjacking* y
fugas de referente. La SPA recibe ademas una politica de contenido estricta
(``CSP``) y las respuestas de la API se marcan como no almacenables, de modo que
la evidencia y los datos personales no queden en caches intermedias.

La documentacion interactiva (``/api/docs`` y ``/api/redoc``) queda excluida de
la CSP porque Swagger UI y ReDoc cargan sus recursos desde un CDN.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SPA_CSP = (
    "default-src 'self'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'; object-src 'none'; "
    "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; connect-src 'self'; font-src 'self'"
)

BASE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

DOC_PATHS = frozenset({"/api/docs", "/api/redoc", "/api/openapi.json"})
_API_PREFIXES = ("/api/", "/predict", "/metrics")


def apply_security_headers(message: Message, *, path: str, hsts: bool = False) -> None:
    """Aplica las cabeceras que correspondan al recurso en `path`.

    `message` es el mensaje `http.response.start` de ASGI; se modifica en sitio.
    """
    headers = MutableHeaders(scope=message)
    for key, value in BASE_HEADERS.items():
        headers.setdefault(key, value)
    if hsts:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    if path == "/":
        headers.setdefault("Content-Security-Policy", SPA_CSP)
    if path.startswith(_API_PREFIXES) and "cache-control" not in headers:
        headers["Cache-Control"] = "no-store"
    if path.startswith("/static/") and "cache-control" not in headers:
        # Revalida con ETag: un despliegue no deja JS/CSS viejo en el navegador.
        headers["Cache-Control"] = "no-cache"


class SecurityHeadersMiddleware:
    """Middleware ASGI puro: no altera el cuerpo de las respuestas."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                apply_security_headers(message, path=path, hsts=self.hsts)
            await send(message)

        await self.app(scope, receive, send_with_headers)


__all__ = [
    "BASE_HEADERS",
    "DOC_PATHS",
    "SPA_CSP",
    "SecurityHeadersMiddleware",
    "apply_security_headers",
]
