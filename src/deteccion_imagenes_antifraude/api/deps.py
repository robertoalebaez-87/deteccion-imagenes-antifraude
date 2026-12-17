"""Dependencias de FastAPI: contenedor, sesion y permisos."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..container import Container
from ..domain.errors import AuthenticationError, PermissionDeniedError
from ..domain.models import User
from ..domain.permissions import has_permission
from ..settings import Settings

_bearer = HTTPBearer(auto_error=False, description="JWT emitido por /api/auth/login")


def get_container(request: Request) -> Container:
    """Contenedor construido en `create_app` y guardado en el estado."""
    container: Container | None = getattr(request.app.state, "container", None)
    if container is None:  # pragma: no cover - defensa de configuracion
        raise RuntimeError("la aplicacion no inicializo el contenedor")
    return container


def get_settings(container: Container = Depends(get_container)) -> Settings:
    return container.settings


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    container: Container = Depends(get_container),
) -> User:
    """Resuelve el usuario desde Bearer o desde la cookie httpOnly."""
    token = credentials.credentials if credentials else None
    if not token:
        token = request.cookies.get(container.settings.cookie_name)
    if not token:
        raise AuthenticationError("sesion requerida")
    return container.auth.authenticate(token)


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(permission: str) -> Callable[[User], User]:
    """Fabrica una dependencia que exige un permiso atomico.

    Si la cuenta conserva una contrasena temporal, solo puede consultar su
    perfil y cambiarla: el resto de operaciones queda bloqueado en el servidor.
    """

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.must_change_password:
            raise PermissionDeniedError("debes cambiar la contrasena temporal antes de operar")
        if not has_permission(user.role, permission):
            raise PermissionDeniedError(
                f"el rol {user.role.label.lower()} no tiene el permiso '{permission}'"
            )
        return user

    dependency.__name__ = f"require_{permission.replace(':', '_')}"
    return dependency


def client_meta(request: Request) -> tuple[str | None, str | None]:
    """IP y user-agent del cliente (sin confiar en cabeceras de proxy)."""
    ip = request.client.host if request.client else None
    agent = request.headers.get("user-agent")
    return ip, (agent[:300] if agent else None)
