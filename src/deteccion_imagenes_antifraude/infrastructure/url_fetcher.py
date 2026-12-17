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
import socket
import ssl
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from PIL import Image, UnidentifiedImageError

from ..domain.clock import utc_now
from ..domain.errors import ValidationError

_ALLOWED_SCHEMES = frozenset({"http", "https"})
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
_USER_AGENT = (
    "Mozilla/5.0 (compatible; AntifraudeEvidence/1.0; "
    "+https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude)"
)
# Muchos servidores devuelven 406 si el Accept no admite su tipo real
# (una página HTML, por ejemplo); la validación de imagen ocurre después.
_ACCEPT = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"

AddressCheck = Callable[[ipaddress.IPv4Address | ipaddress.IPv6Address], bool]


@dataclass(frozen=True, slots=True)
class FetchedImage:
    """Imagen descargada y validada, lista para el flujo de analisis."""

    payload: bytes
    filename: str
    content_type: str
    downloaded_at: datetime
    url: str


@dataclass(frozen=True, slots=True)
class _Target:
    url: str
    scheme: str
    host: str
    port: int
    request_path: str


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
        self._address_allowed = address_allowed or (lambda address: address.is_global)

    def fetch(self, url: str) -> FetchedImage:
        """Descarga, valida y devuelve la imagen indicada por la URL."""
        target = _parse_target(url)
        for _ in range(_MAX_REDIRECTS + 1):
            address = self._resolve_address(target.host)
            status, headers, payload = self._download(target, address)
            if status in _REDIRECT_CODES:
                location = headers.get("location")
                if not location:
                    raise ValidationError("la URL redirige sin indicar destino")
                target = _parse_target(urljoin(target.url, location))
                continue
            if status != 200:
                raise ValidationError(_status_message(status))
            return _build_image(target.url, headers, payload, self._max_bytes)
        raise ValidationError("la URL genera demasiadas redirecciones")

    # ------------------------------------------------------------ internos
    def _resolve_address(self, host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
        """Resuelve el dominio y rechaza destinos no permitidos."""
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError) as exc:
            raise ValidationError("no se pudo resolver el dominio de la URL") from exc
        addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
        for info in infos:
            try:
                address = ipaddress.ip_address(str(info[4][0]))
            except ValueError:
                continue
            # Una IPv6 mapeada a IPv4 se valida con la IPv4 subyacente.
            checked = address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) else None
            if not self._address_allowed(checked or address):
                raise ValidationError(
                    "la URL apunta a una red privada, local o reservada; no se permite"
                )
            addresses.append(address)
        if not addresses:
            raise ValidationError("no se pudo resolver el dominio de la URL")
        return addresses[0]

    def _download(
        self,
        target: _Target,
        address: ipaddress.IPv4Address | ipaddress.IPv6Address,
    ) -> tuple[int, dict[str, str], bytes]:
        if target.scheme == "https":
            connection: http.client.HTTPConnection = _PinnedHTTPSConnection(
                target.host,
                target.port,
                str(address),
                timeout=self._timeout,
                context=ssl.create_default_context(),
            )
        else:
            connection = _PinnedHTTPConnection(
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
                    "Accept": _ACCEPT,
                    "Accept-Language": "es,en;q=0.8",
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


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP que conecta a la IP validada conservando el Host del dominio."""

    def __init__(self, host: str, port: int, address: str, *, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS que conecta a la IP validada con SNI y certificado del dominio."""

    def __init__(
        self,
        host: str,
        port: int,
        address: str,
        *,
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _parse_target(url: str) -> _Target:
    """Valida esquema, host y puerto de la URL (aun sin resolver DNS)."""
    raw = (url or "").strip()
    if not raw:
        raise ValidationError("indica la URL de la imagen")
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError("la URL no es valida") from exc
    scheme = parsed.scheme.lower()
    if not scheme and not parsed.netloc:
        raise ValidationError("la URL no es valida: falta el esquema http o https")
    if scheme not in _ALLOWED_SCHEMES:
        raise ValidationError("solo se permiten URLs http o https")
    if parsed.username or parsed.password:
        raise ValidationError("la URL no puede incluir credenciales")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValidationError("la URL no incluye un host valido")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValidationError("la URL apunta a un host local; no se permite")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValidationError("la URL no incluye un host valido") from exc
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return _Target(
        url=raw,
        scheme=scheme,
        host=host,
        port=port or (443 if scheme == "https" else 80),
        request_path=path,
    )


def _status_message(status: int) -> str:
    """Explica el fallo HTTP sin ocultar el código."""
    if status in (401, 403):
        return (
            f"el servidor rechazó la descarga (HTTP {status}): requiere sesión "
            "o bloquea clientes automáticos"
        )
    if status == 406:
        return (
            "el servidor rechazó la petición (HTTP 406): puede que la URL no sea "
            "una imagen directa o que exija navegador/sesión. Descarga la imagen "
            "y súbela como archivo"
        )
    if status == 404:
        return "la URL no existe (HTTP 404)"
    if status == 429:
        return "el servidor limitó las peticiones (HTTP 429); espera e intenta de nuevo"
    return f"no se pudo descargar la imagen (HTTP {status})"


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
