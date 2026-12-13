"""Defensa CSRF para peticiones autenticadas por cookie.

Combina dos barreras:

* validacion de ``Origin``/``Referer`` contra el ``Host`` de la peticion;
* doble envio: la cookie legible ``antifraude_csrf`` debe coincidir con la
  cabecera ``X-CSRF-Token``.

Los clientes Bearer (sin cookie de sesion) no se ven afectados, igual que el
propio endpoint de login.
"""

from __future__ import annotations

from hmac import compare_digest
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

CSRF_COOKIE_NAME = "antifraude_csrf"
CSRF_HEADER_NAME = "x-csrf-token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
_LOGIN_PATH = "/auth/login"


class SameOriginMiddleware:
    """Rechaza mutaciones con cookie de sesion sin origen y token validos."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        cookie_name: str,
        csrf_cookie_name: str = CSRF_COOKIE_NAME,
    ) -> None:
        self.app = app
        self.cookie_name = cookie_name
        self.csrf_cookie_name = csrf_cookie_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in _SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if str(scope.get("path", "")).endswith(_LOGIN_PATH):
            await self.app(scope, receive, send)
            return
        cookies = _parse_cookies(headers.get("cookie", ""))
        if self.cookie_name not in cookies:
            await self.app(scope, receive, send)
            return
        if headers.get("authorization", "").lower().startswith("bearer "):
            await self.app(scope, receive, send)
            return

        if not self._origin_ok(headers) or not self._token_ok(headers, cookies):
            response = JSONResponse(
                {"error": "origen o token CSRF no valido", "code": 1},
                status_code=403,
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _origin_ok(headers: Headers) -> bool:
        """Permite peticiones sin Origin/Referer (clientes) y exige coincidencia si vienen."""
        candidate = headers.get("origin") or headers.get("referer")
        if not candidate:
            return True
        host = headers.get("host", "")
        return bool(host) and urlsplit(candidate).netloc.lower() == host.lower()

    def _token_ok(self, headers: Headers, cookies: dict[str, str]) -> bool:
        expected = cookies.get(self.csrf_cookie_name, "")
        sent = headers.get(CSRF_HEADER_NAME, "")
        if not expected or not sent:
            return False
        return compare_digest(expected, sent)


def _parse_cookies(raw: str) -> dict[str, str]:
    """Extrae cookies sin lanzar por encabezados malformados."""
    jar = SimpleCookie()
    try:
        jar.load(raw)
    except CookieError:
        return {}
    return {key: morsel.value for key, morsel in jar.items()}


__all__ = ["CSRF_COOKIE_NAME", "CSRF_HEADER_NAME", "SameOriginMiddleware"]
