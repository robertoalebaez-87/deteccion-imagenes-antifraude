"""Endpoints de autenticacion y sesion."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, Response

from ...container import Container
from ...domain.clock import to_iso
from ...services.auth_service import public_user
from ..csrf import CSRF_COOKIE_NAME
from ..deps import CurrentUser, client_meta, get_container
from ..schemas import (
    LoginRequest,
    PasswordChangeRequest,
    SessionResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post(
    "/login",
    response_model=SessionResponse,
    summary="Iniciar sesion",
    description=(
        "Valida credenciales, aplica limite de intentos y emite una cookie httpOnly. "
        "Con `issue_token=true` tambien devuelve un Bearer para integraciones."
    ),
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    issue_token: bool = False,
    container: Container = Depends(get_container),
) -> SessionResponse:
    ip, agent = client_meta(request)
    session = container.auth.login(payload.email, payload.password, ip_address=ip, user_agent=agent)
    settings = container.settings
    response.set_cookie(
        key=settings.cookie_name,
        value=session.token,
        max_age=settings.jwt_ttl_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    # Cookie legible por la SPA para el doble envio CSRF.
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=secrets.token_urlsafe(32),
        max_age=settings.jwt_ttl_minutes * 60,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return SessionResponse(
        user=UserResponse(**public_user(session.user)),
        expires_at=to_iso(session.expires_at) or "",
        access_token=session.token if issue_token else None,
    )


@router.post(
    "/logout",
    response_model=dict[str, str],
    summary="Cerrar sesion",
)
def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    container: Container = Depends(get_container),
) -> dict[str, str]:
    ip, agent = client_meta(request)
    token = request.cookies.get(container.settings.cookie_name)
    if not token:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    container.auth.logout(user, token=token, ip_address=ip, user_agent=agent)
    response.delete_cookie(container.settings.cookie_name, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return {"status": "ok", "message": "Sesion cerrada"}


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Usuario de la sesion",
)
def me(user: CurrentUser) -> UserResponse:
    return UserResponse(**public_user(user))


@router.post(
    "/password",
    response_model=UserResponse,
    summary="Cambiar la contrasena propia",
)
def change_password(
    payload: PasswordChangeRequest,
    user: CurrentUser,
    container: Container = Depends(get_container),
) -> UserResponse:
    updated = container.auth.change_password(user, payload.current_password, payload.new_password)
    return UserResponse(**public_user(updated))
