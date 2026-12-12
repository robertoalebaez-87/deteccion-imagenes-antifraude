"""Pruebas de la descarga segura de evidencias por URL (anti-SSRF)."""

from __future__ import annotations

import socket

import pytest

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
