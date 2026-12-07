"""Gestion de usuarios y roles (solo administracion)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...container import Container
from ...domain.models import User
from ...domain.permissions import CASES_ASSIGN, USERS_MANAGE
from ...services.auth_service import public_user
from ..deps import get_container, require
from ..schemas import UserCreateRequest, UserResponse, UserUpdateRequest

router = APIRouter(prefix="/users", tags=["Usuarios"])


@router.get(
    "",
    response_model=list[UserResponse],
    summary="Listar usuarios",
)
def list_users(
    _: User = Depends(require(USERS_MANAGE)),
    container: Container = Depends(get_container),
) -> list[UserResponse]:
    return [UserResponse(**public_user(user)) for user in container.auth.list_users()]


@router.get(
    "/assignable",
    response_model=list[UserResponse],
    summary="Usuarios asignables a casos",
)
def assignable_users(
    _: User = Depends(require(CASES_ASSIGN)),
    container: Container = Depends(get_container),
) -> list[UserResponse]:
    return [
        UserResponse(**public_user(user))
        for user in container.auth.list_users()
        if user.is_active and user.role.value != "auditor"
    ]


@router.post(
    "",
    response_model=UserResponse,
    status_code=201,
    summary="Crear usuario",
)
def create_user(
    payload: UserCreateRequest,
    actor: User = Depends(require(USERS_MANAGE)),
    container: Container = Depends(get_container),
) -> UserResponse:
    created = container.auth.create_user(
        actor,
        email=str(payload.email),
        full_name=payload.full_name,
        role=payload.role,
        password=payload.password,
    )
    return UserResponse(**public_user(created))


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="Actualizar usuario",
)
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    actor: User = Depends(require(USERS_MANAGE)),
    container: Container = Depends(get_container),
) -> UserResponse:
    updated = container.auth.update_user(
        actor,
        user_id,
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        password=payload.password,
    )
    return UserResponse(**public_user(updated))
