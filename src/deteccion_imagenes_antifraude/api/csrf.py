"""Defensa CSRF de origen para peticiones autenticadas por cookie.

``SameSite=Lax`` ya frena la mayoria de los POST entre sitios, pero cuando el
navegador envia ``Origin`` o ``Referer`` se valida que coincida con el ``Host``
de la peticion. Los clientes Bearer (sin cookie de sesion) no se ven afectados.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


class SameOriginMiddleware:
    """Rechaza mutaciones con cookie de sesion y un origen distinto."""

    def __init__(self, app: ASGIApp, *, cookie_name: str) -> None:
        self.app = app
        self.cookie_name = cookie_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in _SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if self.cookie_name not in headers.get("cookie", ""):
            await self.app(scope, receive, send)
            return
        candidate = headers.get("origin") or headers.get("referer")
        if candidate:
            host = headers.get("host", "")
            origin_host = urlsplit(candidate).netloc
            if not host or origin_host.lower() != host.lower():
                response = JSONResponse(
                    {"error": "origen no permitido", "code": 1},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


__all__ = ["SameOriginMiddleware"]
