"""Descarga segura de evidencias alojadas en Internet.

La ingesta por URL es una superficie clasica de SSRF: un atacante podria pedir
`http://127.0.0.1:8000/...` o una IP de la red interna. Este modulo:

* acepta solo `http` y `https`;
* resuelve el dominio y rechaza cualquier destino no global (loopback, redes
  privadas, link-local, multicast, reservadas, 0.0.0.0, etc.);
* conecta a la IP ya validada (fijada) conservando el Host/SNI del dominio,
  de modo que un cambio de DNS entre la validacion y la conexion no redirija
  la peticion a una red interna;
* revalida cada redireccion;
* impone timeout y limite de tamano;
* valida que el contenido sea realmente una imagen JPEG, PNG o WebP.
"""

from __future__ import annotations

import http.client
import io
import ipaddress
import ssl
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from PIL import Image, UnidentifiedImageError

from ..domain.clock import utc_now
from ..domain.errors import ValidationError
from .net_guard import (
    AddressCheck,
    NetTarget,
    PinnedHTTPConnection,
    PinnedHTTPSConnection,
    parse_target,
    resolve_address,
)

_ALLOWED_MIME = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp"})
_FORMAT_INFO = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 3
_MAX_PIXELS = 40_000_000
_CHUNK = 64 * 1024
_USER_AGENT = "AntifraudeEvidence/1.0"


@dataclass(frozen=True, slots=True)
class FetchedImage:
    """Imagen descargada y validada, lista para el flujo de analisis."""

    payload: bytes
    filename: str
    content_type: str
    downloaded_at: datetime
    url: str


class UrlImageFetcher:
    """Descarga una imagen remota con las garantias descritas en el modulo."""

    def __init__(
        self,
        *,
        max_bytes: int,
        timeout: float = 10.0,
        address_allowed: AddressCheck | None = None,
    ) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes debe ser mayor que 0")
        if timeout <= 0:
            raise ValueError("timeout debe ser mayor que 0")
        self._max_bytes = max_bytes
        self._timeout = timeout
        # Seam de pruebas: en produccion solo se admiten direcciones globales.
        self._address_allowed = address_allowed

    def fetch(self, url: str) -> FetchedImage:
        """Descarga, valida y devuelve la imagen indicada por la URL."""
        target = parse_target(url)
        for _ in range(_MAX_REDIRECTS + 1):
            address = resolve_address(target.host, address_allowed=self._address_allowed)
            status, headers, payload = self._download(target, address)
            if status in _REDIRECT_CODES:
                location = headers.get("location")
                if not location:
                    raise ValidationError("la URL redirige sin indicar destino")
                target = parse_target(urljoin(target.url, location))
                continue
            if status != 200:
                raise ValidationError(f"no se pudo descargar la imagen (HTTP {status})")
            return _build_image(target.url, headers, payload, self._max_bytes)
        raise ValidationError("la URL genera demasiadas redirecciones")

    # ------------------------------------------------------------ internos
    def _download(
        self,
        target: NetTarget,
        address: ipaddress.IPv4Address | ipaddress.IPv6Address,
    ) -> tuple[int, dict[str, str], bytes]:
        if target.scheme == "https":
            connection: http.client.HTTPConnection = PinnedHTTPSConnection(
                target.host,
                target.port,
                str(address),
                timeout=self._timeout,
                context=ssl.create_default_context(),
            )
        else:
            connection = PinnedHTTPConnection(
                target.host,
                target.port,
                str(address),
                timeout=self._timeout,
            )
        try:
            connection.request(
                "GET",
                target.request_path,
                headers={
                    "User-Agent": _USER_AGENT,
                    "Accept": "image/jpeg,image/png,image/webp,image/*",
                    "Accept-Encoding": "identity",
                },
            )
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            payload = self._read_limited(response, headers)
        except TimeoutError as exc:
            raise ValidationError("se agoto el tiempo de descarga de la imagen") from exc
        except ssl.SSLError as exc:
            raise ValidationError("no se pudo verificar el certificado del servidor") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ValidationError("no se pudo conectar con el servidor de la imagen") from exc
        finally:
            connection.close()
        return response.status, headers, payload

    def _read_limited(self, response: http.client.HTTPResponse, headers: dict[str, str]) -> bytes:
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_bytes:
            raise ValidationError(self._size_message())
        chunks: list[bytes] = []
        total = 0
        while chunk := response.read(_CHUNK):
            total += len(chunk)
            if total > self._max_bytes:
                raise ValidationError(self._size_message())
            chunks.append(chunk)
        return b"".join(chunks)

    def _size_message(self) -> str:
        limit_mb = max(1, self._max_bytes // (1024 * 1024))
        return f"la imagen supera el limite de {limit_mb} MB"


def _build_image(
    url: str,
    headers: dict[str, str],
    payload: bytes,
    max_bytes: int,
) -> FetchedImage:
    """Valida MIME y contenido real, y deriva el nombre del archivo."""
    if not payload:
        raise ValidationError("la URL no devolvio contenido")
    declared = headers.get("content-type", "").split(";")[0].strip().lower()
    if declared and declared not in _ALLOWED_MIME:
        raise ValidationError(
            f"el recurso no es una imagen permitida (tipo {declared}); usa JPEG, PNG o WebP"
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(payload)) as image:
                image_format = image.format or ""
                width, height = image.size
                image.verify()
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValidationError("el contenido descargado no es una imagen valida") from exc
    info = _FORMAT_INFO.get(image_format)
    if info is None:
        raise ValidationError("formato no soportado: usa JPEG, PNG o WebP")
    if width * height > _MAX_PIXELS:
        raise ValidationError(
            f"la imagen supera el limite de {_MAX_PIXELS // 1_000_000} megapixeles"
        )
    if len(payload) > max_bytes:  # defensa: el limite ya se aplica al leer
        raise ValidationError("la imagen supera el limite de tamano")
    suffix, content_type = info
    return FetchedImage(
        payload=payload,
        filename=_filename(url, suffix),
        content_type=content_type,
        downloaded_at=utc_now(),
        url=url,
    )


def _filename(url: str, suffix: str) -> str:
    """Nombre legible derivado de la URL, con la extension real del contenido."""
    raw_name = PurePosixPath(unquote(urlsplit(url).path)).name
    cleaned = "".join(char for char in raw_name if char.isprintable())[:120]
    stem = PurePosixPath(cleaned).stem if cleaned else ""
    if stem.startswith("."):
        stem = ""
    return f"{stem or 'evidencia'}{suffix}"
