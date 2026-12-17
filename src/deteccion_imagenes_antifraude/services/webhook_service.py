"""Webhooks salientes: gestion, encolado desde auditoría y entrega con reintentos."""

from __future__ import annotations

import hashlib
import hmac
import json
import ssl
from collections.abc import Callable
from datetime import datetime, timedelta

from ..domain.clock import utc_now
from ..domain.enums import AuditAction
from ..domain.errors import NotFoundError, ValidationError
from ..domain.models import User
from ..infrastructure.net_guard import (
    PinnedHTTPConnection,
    PinnedHTTPSConnection,
    ensure_public_host,
    parse_target,
    resolve_address,
)
from ..repositories.webhook_repository import Delivery, Webhook, WebhookRepository
from .audit_service import AuditService

Sender = Callable[[str, bytes, dict[str, str]], int]

MAX_ATTEMPTS = 5
BASE_BACKOFF_SECONDS = 30
MAX_BACKOFF_SECONDS = 3600
MAX_EVENTS = 50
MAX_DELIVERIES = 100


class WebhookService:
    """CRUD y worker de entregas firmadas."""

    def __init__(
        self,
        repository: WebhookRepository,
        audit: AuditService,
        sender: Sender | None = None,
    ) -> None:
        self._repository = repository
        self._audit = audit
        self._sender = sender or _post_json

    # ------------------------------------------------------------- gestion
    def list(self) -> list[Webhook]:
        return self._repository.list_webhooks()

    def create(
        self,
        *,
        url: str,
        secret: str,
        description: str,
        events: list[str],
        actor: User,
    ) -> Webhook:
        clean_url = _validate_url(url)
        clean_secret = _validate_secret(secret)
        clean_events = _validate_events(events)
        webhook = self._repository.create_webhook(
            url=clean_url,
            secret=clean_secret,
            description=_validate_description(description),
            events=clean_events,
            created_by=actor.email,
            now=utc_now(),
        )
        # Solo eventos nuevos: el historial previo se puede exportar por SIEM.
        webhook = (
            self._repository.update_webhook(
                webhook.id,
                last_audit_id=self._audit.max_id(),
            )
            or webhook
        )
        self._audit.record(
            AuditAction.WEBHOOK_CREATED,
            actor=actor,
            result="ok",
            description=f"Webhook creado: {webhook.url}",
            detail={
                "url": webhook.url,
                "events": list(webhook.events),
                "description": webhook.description,
            },
        )
        return webhook

    def update(
        self,
        webhook_id: int,
        *,
        url: str | None = None,
        secret: str | None = None,
        description: str | None = None,
        events: list[str] | None = None,
        active: bool | None = None,
        actor: User,
    ) -> Webhook:
        current = self._repository.get_webhook(webhook_id)
        if current is None:
            raise NotFoundError(f"webhook no encontrado: {webhook_id}")
        fields: dict[str, object] = {}
        if url is not None:
            fields["url"] = _validate_url(url)
        if secret is not None:
            fields["secret"] = _validate_secret(secret)
        if description is not None:
            fields["description"] = _validate_description(description)
        if events is not None:
            fields["events_json"] = json.dumps(list(_validate_events(events)))
        if active is not None:
            fields["active"] = bool(active)
        updated = self._repository.update_webhook(webhook_id, **fields)
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"webhook no encontrado: {webhook_id}")
        self._audit.record(
            AuditAction.WEBHOOK_UPDATED,
            actor=actor,
            result="ok",
            description=f"Webhook actualizado: {updated.url}",
            detail={
                "id": updated.id,
                "url": updated.url,
                "events": list(updated.events),
                "active": updated.active,
                "secret_rotated": secret is not None,
            },
        )
        return updated

    def delete(self, webhook_id: int, *, actor: User) -> None:
        current = self._repository.get_webhook(webhook_id)
        if current is None:
            raise NotFoundError(f"webhook no encontrado: {webhook_id}")
        if not self._repository.delete_webhook(webhook_id):
            raise NotFoundError(f"webhook no encontrado: {webhook_id}")
        self._audit.record(
            AuditAction.WEBHOOK_DELETED,
            actor=actor,
            result="ok",
            description=f"Webhook eliminado: {current.url}",
            detail={"id": current.id, "url": current.url},
        )

    # --------------------------------------------------------------- worker
    def run_once(
        self, *, limit: int = MAX_DELIVERIES, now: datetime | None = None
    ) -> dict[str, int]:
        """Encola eventos nuevos y entrega lo pendiente."""
        moment = now or utc_now()
        enqueued = self.enqueue_from_audit(now=moment)
        result = self.deliver_pending(limit=limit, now=moment)
        result["enqueued"] = enqueued
        return result

    def enqueue_from_audit(self, *, now: datetime | None = None, limit: int = 100) -> int:
        """Convierte eventos de auditoría nuevos en entregas por webhook."""
        moment = now or utc_now()
        total = 0
        for webhook in self._repository.list_webhooks():
            if not webhook.active:
                continue
            events = self._audit.stream_since(webhook.last_audit_id, limit)
            if not events:
                continue
            for event in events:
                if webhook.events and event.action not in webhook.events:
                    continue
                payload = json.dumps(event.as_dict(), ensure_ascii=False, sort_keys=True)
                if self._repository.enqueue(
                    webhook_id=webhook.id,
                    audit_id=event.id,
                    event=event.action,
                    payload=payload,
                    now=moment,
                ):
                    total += 1
            self._repository.update_webhook(webhook.id, last_audit_id=events[-1].id)
        return total

    def deliver_pending(
        self, *, limit: int = MAX_DELIVERIES, now: datetime | None = None
    ) -> dict[str, int]:
        """Intenta entregar la cola pendiente respetando el backoff."""
        moment = now or utc_now()
        delivered = retried = failed = 0
        for delivery in self._repository.pending(moment, limit):
            body = delivery.payload.encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "X-Antifraude-Event": delivery.event,
                "X-Antifraude-Delivery": str(delivery.id),
                "X-Antifraude-Signature": _signature(delivery.secret, body),
                "User-Agent": "AntifraudeWebhook/1.0",
            }
            status: int | None = None
            error = ""
            try:
                status = int(self._sender(delivery.url, body, headers))
            except Exception as exc:  # la red no debe tumbar el worker
                error = str(exc)
            if status is not None and 200 <= status < 300:
                self._repository.mark_delivered(delivery.id, response_status=status, now=moment)
                delivered += 1
                continue
            attempts = delivery.attempts + 1
            retry_at = (
                moment
                + timedelta(
                    seconds=min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * 2 ** (attempts - 1))
                )
                if attempts < MAX_ATTEMPTS
                else None
            )
            self._repository.mark_failed(
                delivery.id,
                attempts=attempts,
                response_status=status,
                error=error or f"HTTP {status}",
                next_attempt_at=retry_at,
            )
            if retry_at is None:
                failed += 1
            else:
                retried += 1
        return {"delivered": delivered, "retried": retried, "failed": failed}


def _signature(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _post_json(url: str, body: bytes, headers: dict[str, str]) -> int:
    """Entrega firmada con la conexion fijada a la IP publica validada.

    No sigue redirecciones: un 3xx cuenta como fallo para el reintento con
    backoff, de modo que el destino final nunca se resuelve fuera de la
    guardia anti-SSRF.
    """
    target = parse_target(url)
    address = resolve_address(target.host)
    if target.scheme == "https":
        connection = PinnedHTTPSConnection(
            target.host,
            target.port,
            str(address),
            timeout=10.0,
            context=ssl.create_default_context(),
        )
    else:
        connection = PinnedHTTPConnection(
            target.host,
            target.port,
            str(address),
            timeout=10.0,
        )
    try:
        connection.request("POST", target.request_path, body=body, headers=headers)
        response = connection.getresponse()
        # La respuesta no se usa: se drena un maximo acotado antes de cerrar.
        response.read(64 * 1024)
        return int(response.status)
    finally:
        connection.close()


def _validate_url(value: str) -> str:
    clean = (value or "").strip()
    if len(clean) > 500:
        raise ValidationError("la URL del webhook es demasiado larga")
    # Rechaza credenciales, hosts locales y direcciones literales no publicas;
    # el DNS se revalida en cada entrega.
    target = parse_target(clean)
    ensure_public_host(target.host)
    return target.url


def _validate_secret(value: str) -> str:
    clean = (value or "").strip()
    if not 16 <= len(clean) <= 200:
        raise ValidationError("el secreto del webhook debe tener entre 16 y 200 caracteres")
    return clean


def _validate_description(value: str) -> str:
    clean = " ".join((value or "").split())
    if len(clean) > 120:
        raise ValidationError("la descripcion del webhook no puede superar 120 caracteres")
    return clean


def _validate_events(values: list[str]) -> tuple[str, ...]:
    unique: list[str] = []
    for raw in values or []:
        value = str(raw).strip()
        if not value:
            continue
        try:
            AuditAction(value)
        except ValueError as exc:
            raise ValidationError(f"evento de webhook invalido: {value}") from exc
        if value not in unique:
            unique.append(value)
    if len(unique) > MAX_EVENTS:
        raise ValidationError(f"maximo {MAX_EVENTS} eventos por webhook")
    return tuple(unique)


__all__ = ["Delivery", "Webhook", "WebhookService"]
