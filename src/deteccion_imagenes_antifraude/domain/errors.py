"""Errores de aplicacion con codigo HTTP asociado."""

from __future__ import annotations

from typing import Any


class PlatformError(Exception):
    """Error base de la plataforma."""

    status_code = 400
    code = 1

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if code is not None:
            self.code = code


class ValidationError(PlatformError):
    """Datos de entrada invalidos."""

    status_code = 422
    code = 2


class NotFoundError(PlatformError):
    """Recurso inexistente."""

    status_code = 404
    code = 1


class ConflictError(PlatformError):
    """Conflicto con el estado actual del recurso."""

    status_code = 409
    code = 1


class AuthenticationError(PlatformError):
    """Credenciales invalidas o sesion ausente."""

    status_code = 401
    code = 1


class PermissionDeniedError(PlatformError):
    """El rol no posee el permiso requerido."""

    status_code = 403
    code = 1


class RateLimitError(PlatformError):
    """Demasiados intentos en la ventana de tiempo."""

    status_code = 429
    code = 1


class DeliveryError(PlatformError):
    """No se pudo entregar el reporte."""

    status_code = 503
    code = 3


class AiProviderError(PlatformError):
    """El proveedor de IA no respondió o devolvió datos inválidos."""

    status_code = 503
    code = 3


class StorageError(PlatformError):
    """Fallo al persistir evidencia."""

    status_code = 500
    code = 4
