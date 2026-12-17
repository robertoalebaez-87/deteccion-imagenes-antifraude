"""Guardia de red compartida: destinos publicos y conexiones fijadas.

Centraliza la validacion anti-SSRF que usan la ingesta de evidencias por URL y
los webhooks salientes:

* solo se aceptan ``http`` y ``https``;
* se rechazan credenciales embebidas, hosts locales y direcciones literales no
  globales (loopback, redes privadas, link-local, multicast, reservadas);
* el dominio se resuelve y **todas** sus direcciones deben ser globales;
* la conexion se fija a la IP ya validada conservando el Host/SNI del dominio,
  de modo que un cambio de DNS entre la validacion y la conexion no redirija la
  peticion a una red interna.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..domain.errors import ValidationError

_ALLOWED_SCHEMES = frozenset({"http", "https"})

AddressCheck = Callable[[ipaddress.IPv4Address | ipaddress.IPv6Address], bool]


def is_public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Indica si la direccion es enrutable en Internet (no interna ni reservada)."""
    return address.is_global


@dataclass(frozen=True, slots=True)
class NetTarget:
    """URL validada sintacticamente, aun sin resolver DNS."""

    url: str
    scheme: str
    host: str
    port: int
    request_path: str


def parse_target(url: str) -> NetTarget:
    """Valida esquema, host, puerto y credenciales de la URL.

    No hace DNS: un host con nombre se resuelve despues con
    :func:`resolve_address`, que aplica la politica de direcciones.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValidationError("indica la URL")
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
    return NetTarget(
        url=raw,
        scheme=scheme,
        host=host,
        port=port or (443 if scheme == "https" else 80),
        request_path=path,
    )


def ensure_public_host(host: str) -> None:
    """Rechaza una IP literal que no sea global, sin hacer DNS.

    Para nombres de dominio no opina: la politica se aplica al resolver la
    direccion en cada conexion.
    """
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return
    checked = literal.ipv4_mapped if isinstance(literal, ipaddress.IPv6Address) else None
    if not is_public_address(checked or literal):
        raise ValidationError("la URL apunta a una red privada, local o reservada; no se permite")


def resolve_address(
    host: str,
    *,
    address_allowed: AddressCheck | None = None,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Resuelve el dominio y rechaza cualquier destino no permitido.

    ``address_allowed`` es un punto de inyeccion para pruebas; en produccion
    solo se admiten direcciones globales.
    """
    allowed = address_allowed or is_public_address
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
        if not allowed(checked or address):
            raise ValidationError(
                "la URL apunta a una red privada, local o reservada; no se permite"
            )
        addresses.append(address)
    if not addresses:
        raise ValidationError("no se pudo resolver el dominio de la URL")
    return addresses[0]


class PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP que conecta a la IP validada conservando el Host del dominio."""

    def __init__(self, host: str, port: int, address: str, *, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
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


__all__ = [
    "AddressCheck",
    "NetTarget",
    "PinnedHTTPConnection",
    "PinnedHTTPSConnection",
    "ensure_public_host",
    "is_public_address",
    "parse_target",
    "resolve_address",
]
