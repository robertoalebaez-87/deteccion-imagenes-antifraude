"""Administracion de webhooks salientes para SIEM y alertas."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from ...container import Container
from ...domain.models import User
from ...domain.permissions import WEBHOOKS_MANAGE
from ..deps import get_container, require
from ..schemas import WebhookRequest, WebhookResponse, WebhookUpdateRequest

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.get(
    "",
    response_model=list[WebhookResponse],
    summary="Listar webhooks",
)
def list_webhooks(
    _: User = Depends(require(WEBHOOKS_MANAGE)),
    container: Container = Depends(get_container),
) -> list[WebhookResponse]:
    return [WebhookResponse(**webhook.as_dict()) for webhook in container.webhooks.list()]


@router.post(
    "",
    response_model=WebhookResponse,
    status_code=201,
    summary="Crear un webhook",
)
def create_webhook(
    payload: WebhookRequest,
    user: User = Depends(require(WEBHOOKS_MANAGE)),
    container: Container = Depends(get_container),
) -> WebhookResponse:
    webhook = container.webhooks.create(
        url=payload.url,
        secret=payload.secret,
        description=payload.description,
        events=payload.events,
        actor=user,
    )
    return WebhookResponse(**webhook.as_dict())


@router.patch(
    "/{webhook_id}",
    response_model=WebhookResponse,
    summary="Actualizar un webhook",
)
def update_webhook(
    webhook_id: int,
    payload: WebhookUpdateRequest,
    user: User = Depends(require(WEBHOOKS_MANAGE)),
    container: Container = Depends(get_container),
) -> WebhookResponse:
    webhook = container.webhooks.update(
        webhook_id,
        url=payload.url,
        secret=payload.secret,
        description=payload.description,
        events=payload.events,
        active=payload.active,
        actor=user,
    )
    return WebhookResponse(**webhook.as_dict())


@router.delete(
    "/{webhook_id}",
    status_code=204,
    summary="Eliminar un webhook",
)
def delete_webhook(
    webhook_id: int,
    user: User = Depends(require(WEBHOOKS_MANAGE)),
    container: Container = Depends(get_container),
) -> Response:
    container.webhooks.delete(webhook_id, actor=user)
    return Response(status_code=204)


__all__ = ["router"]
