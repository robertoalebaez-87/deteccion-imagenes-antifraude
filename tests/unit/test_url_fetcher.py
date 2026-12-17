"""Pruebas de la descarga segura de evidencias por URL (anti-SSRF)."""

from __future__ import annotations

import io
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from deteccion_imagenes_antifraude.domain.errors import ValidationError
from deteccion_imagenes_antifraude.infrastructure.url_fetcher import UrlImageFetcher


@pytest.fixture()
def fetcher() -> UrlImageFetcher:
    return UrlImageFetcher(max_bytes=1024 * 1024, timeout=1.0)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "no-es-una-url",
        "http://",
        "http://example.com:99999/foto.png",
        "file:///etc/passwd",
        "ftp://example.com/foto.png",
        "http://localhost/foto.png",
        "http://127.0.0.1:8000/foto.png",
        "http://0.0.0.0/foto.png",
        "http://10.1.2.3/foto.png",
        "http://172.16.0.5/foto.png",
        "http://192.168.1.10/foto.png",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/foto.png",
        "http://usuario:clave@example.com/foto.png",
    ],
)
def test_bloquea_esquemas_y_destinos_no_permitidos(fetcher: UrlImageFetcher, url: str) -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValidationError):
        fetcher.fetch(url)


def test_bloquea_si_cualquier_resolucion_dns_es_privada(
    fetcher: UrlImageFetcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: el dominio resuelve a una IP pública y a una privada a la vez.
    def fake_getaddrinfo(*args: object, **kwargs: object) -> list[tuple]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 0)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    # Act / Assert
    with pytest.raises(ValidationError) as error:
        fetcher.fetch("http://example.com/foto.png")
    assert "privada" in str(error.value).lower()


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


class _ImageHandler(BaseHTTPRequestHandler):
    """Sirve un PNG si el Accept admite comodín; /bloqueado siempre da 406."""

    def do_GET(self) -> None:
        self.server.seen = dict(self.headers.items())
        if self.path == "/bloqueado" or "*/*" not in self.headers.get("Accept", ""):
            self.send_response(406)
            self.end_headers()
            return
        payload = _png_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture()
def image_server() -> Iterator[ThreadingHTTPServer]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ImageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _open_fetcher() -> UrlImageFetcher:
    """Fetcher que permite loopback solo para esta prueba."""
    return UrlImageFetcher(max_bytes=1024 * 1024, timeout=5.0, address_allowed=lambda _: True)


def test_descarga_con_encabezados_compatibles(image_server: ThreadingHTTPServer) -> None:
    # Arrange
    fetcher = _open_fetcher()
    url = f"http://127.0.0.1:{image_server.server_port}/foto.png"

    # Act
    image = fetcher.fetch(url)

    # Assert
    assert image.content_type == "image/png"
    assert image.payload.startswith(b"\x89PNG")
    assert "*/*" in image_server.seen.get("Accept", "")  # type: ignore[attr-defined]


def test_http_406_explica_la_causa(image_server: ThreadingHTTPServer) -> None:
    # Arrange
    fetcher = _open_fetcher()
    url = f"http://127.0.0.1:{image_server.server_port}/bloqueado"

    # Act / Assert
    with pytest.raises(ValidationError, match="406"):
        fetcher.fetch(url)
