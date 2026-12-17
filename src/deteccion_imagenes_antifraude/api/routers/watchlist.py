"""Listas de vigilancia: hashes, dominios y correos de riesgo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from ...container import Container
from ...domain.models import User
from ...domain.permissions import WATCHLIST_MANAGE
from ..deps import get_container, require
from ..schemas import (
    WatchlistEntryRequest,
    WatchlistEntryResponse,
    WatchlistUpdateRequest,
)

router = APIRouter(prefix="/watchlist", tags=["Listas de vigilancia"])


@router.get(
    "",
    response_model=list[WatchlistEntryResponse],
    summary="Listar entradas de vigilancia",
)
def list_entries(
    _: User = Depends(require(WATCHLIST_MANAGE)),
    container: Container = Depends(get_container),
) -> list[WatchlistEntryResponse]:
    return [
        WatchlistEntryResponse(**entry.as_dict()) for entry in container.watchlist.list_entries()
    ]


@router.post(
    "",
    response_model=WatchlistEntryResponse,
    status_code=201,
    summary="Crear una entrada de vigilancia",
)
def create_entry(
    payload: WatchlistEntryRequest,
    user: User = Depends(require(WATCHLIST_MANAGE)),
    container: Container = Depends(get_container),
) -> WatchlistEntryResponse:
    entry = container.watchlist.create(
        entry_type=payload.entry_type,
        value=payload.value,
        label=payload.label,
        actor=user,
    )
    return WatchlistEntryResponse(**entry.as_dict())


@router.patch(
    "/{entry_id}",
    response_model=WatchlistEntryResponse,
    summary="Actualizar una entrada de vigilancia",
)
def update_entry(
    entry_id: int,
    payload: WatchlistUpdateRequest,
    user: User = Depends(require(WATCHLIST_MANAGE)),
    container: Container = Depends(get_container),
) -> WatchlistEntryResponse:
    entry = container.watchlist.update(
        entry_id,
        value=payload.value,
        label=payload.label,
        active=payload.active,
        actor=user,
    )
    return WatchlistEntryResponse(**entry.as_dict())


@router.delete(
    "/{entry_id}",
    status_code=204,
    summary="Eliminar una entrada de vigilancia",
)
def delete_entry(
    entry_id: int,
    user: User = Depends(require(WATCHLIST_MANAGE)),
    container: Container = Depends(get_container),
) -> Response:
    container.watchlist.delete(entry_id, actor=user)
    return Response(status_code=204)


__all__ = ["router"]
