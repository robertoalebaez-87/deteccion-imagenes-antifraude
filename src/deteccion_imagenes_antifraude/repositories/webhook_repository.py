"""Persistencia de webhooks y de la cola de entregas."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso

_UPDATABLE = frozenset({"url", "secret", "description", "events_json", "active", "last_audit_id"})


@dataclass(frozen=True, slots=True)
class Webhook:
    """Suscripcion saliente configurada por administracion."""

    id: int
    url: str
    secret: str
    description: str
    events: tuple[str, ...]
    active: bool
    last_audit_id: int
    created_by: str
    created_at: datetime
    updated_at: datetime

    def as_dict(self, *, include_secret: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "url": self.url,
            "description": self.description,
            "events": list(self.events),
            "active": self.active,
            "last_audit_id": self.last_audit_id,
            "created_by": self.created_by,
            "created_at": to_iso(self.created_at),
            "updated_at": to_iso(self.updated_at),
        }
        if include_secret:
            data["secret"] = self.secret
        return data


@dataclass(frozen=True, slots=True)
class Delivery:
    """Entrega pendiente o resuelta de un evento a un webhook."""

    id: int
    webhook_id: int
    audit_id: int
    event: str
    payload: str
    status: str
    attempts: int
    response_status: int | None
    error: str | None
    next_attempt_at: datetime | None
    created_at: datetime
    delivered_at: datetime | None
    url: str = ""
    secret: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "webhook_id": self.webhook_id,
            "audit_id": self.audit_id,
            "event": self.event,
            "status": self.status,
            "attempts": self.attempts,
            "response_status": self.response_status,
            "error": self.error,
            "next_attempt_at": to_iso(self.next_attempt_at),
            "created_at": to_iso(self.created_at),
            "delivered_at": to_iso(self.delivered_at),
        }


class WebhookRepository:
    """CRUD de webhooks y cola de entregas con reintentos."""

    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------ webhooks
    def list_webhooks(self) -> list[Webhook]:
        with self._database.connect() as connection:
            rows = connection.execute("SELECT * FROM webhooks ORDER BY id").fetchall()
        return [_webhook(row) for row in rows]

    def get_webhook(self, webhook_id: int) -> Webhook | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM webhooks WHERE id = ?",
                (int(webhook_id),),
            ).fetchone()
        return _webhook(row) if row else None

    def create_webhook(
        self,
        *,
        url: str,
        secret: str,
        description: str,
        events: tuple[str, ...],
        created_by: str,
        now: datetime,
    ) -> Webhook:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO webhooks
                    (url, secret, description, events_json, active, last_audit_id,
                     created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, 0, ?, ?, ?)
                """,
                (
                    url,
                    secret,
                    description,
                    json.dumps(list(events)),
                    created_by,
                    to_iso(now),
                    to_iso(now),
                ),
            )
            connection.commit()
            webhook_id = int(cursor.lastrowid or 0)
        created = self.get_webhook(webhook_id)
        if created is None:  # pragma: no cover - defensa
            raise sqlite3.DatabaseError("no se pudo leer el webhook creado")
        return created

    def update_webhook(self, webhook_id: int, **fields: Any) -> Webhook | None:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"campos no soportados: {sorted(unknown)}")
        if not fields:
            return self.get_webhook(webhook_id)
        payload = {
            name: int(value) if name in {"active", "last_audit_id"} else value
            for name, value in fields.items()
        }
        assignments = ", ".join(f"{name} = ?" for name in payload)
        with self._database.connect() as connection:
            connection.execute(
                f"UPDATE webhooks SET {assignments} WHERE id = ?",
                [*payload.values(), int(webhook_id)],
            )
            connection.commit()
        return self.get_webhook(webhook_id)

    def delete_webhook(self, webhook_id: int) -> bool:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM webhooks WHERE id = ?",
                (int(webhook_id),),
            )
            connection.commit()
            return bool(cursor.rowcount)

    # ----------------------------------------------------------- entregas
    def enqueue(
        self,
        *,
        webhook_id: int,
        audit_id: int,
        event: str,
        payload: str,
        now: datetime,
    ) -> bool:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO webhook_deliveries
                    (webhook_id, audit_id, event, payload_json, status, attempts, created_at)
                VALUES (?, ?, ?, ?, 'pending', 0, ?)
                ON CONFLICT (webhook_id, audit_id) DO NOTHING
                """,
                (int(webhook_id), int(audit_id), event, payload, to_iso(now)),
            )
            connection.commit()
            return bool(cursor.rowcount)

    def pending(self, now: datetime, limit: int = 100) -> list[Delivery]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT delivery.*, webhook.url, webhook.secret
                  FROM webhook_deliveries AS delivery
                  JOIN webhooks AS webhook ON webhook.id = delivery.webhook_id
                 WHERE delivery.status = 'pending'
                   AND (delivery.next_attempt_at IS NULL OR delivery.next_attempt_at <= ?)
                 ORDER BY delivery.id ASC
                 LIMIT ?
                """,
                (to_iso(now), max(1, int(limit))),
            ).fetchall()
        return [_delivery(row) for row in rows]

    def mark_delivered(self, delivery_id: int, *, response_status: int, now: datetime) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                UPDATE webhook_deliveries
                   SET status = 'delivered', attempts = attempts + 1,
                       response_status = ?, error = NULL, delivered_at = ?,
                       next_attempt_at = NULL
                 WHERE id = ?
                """,
                (response_status, to_iso(now), int(delivery_id)),
            )
            connection.commit()

    def mark_failed(
        self,
        delivery_id: int,
        *,
        attempts: int,
        response_status: int | None,
        error: str,
        next_attempt_at: datetime | None,
    ) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                UPDATE webhook_deliveries
                   SET attempts = ?, response_status = ?, error = ?,
                       status = ?, next_attempt_at = ?
                 WHERE id = ?
                """,
                (
                    int(attempts),
                    response_status,
                    error[:500],
                    "pending" if next_attempt_at else "failed",
                    to_iso(next_attempt_at),
                    int(delivery_id),
                ),
            )
            connection.commit()


def _webhook(row: sqlite3.Row) -> Webhook:
    try:
        events = tuple(str(item) for item in json.loads(str(row["events_json"] or "[]")))
    except (json.JSONDecodeError, TypeError):
        events = ()
    return Webhook(
        id=int(row["id"]),
        url=str(row["url"]),
        secret=str(row["secret"]),
        description=str(row["description"]),
        events=events,
        active=bool(row["active"]),
        last_audit_id=int(row["last_audit_id"]),
        created_by=str(row["created_by"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
    )


def _delivery(row: sqlite3.Row) -> Delivery:
    return Delivery(
        id=int(row["id"]),
        webhook_id=int(row["webhook_id"]),
        audit_id=int(row["audit_id"]),
        event=str(row["event"]),
        payload=str(row["payload_json"]),
        status=str(row["status"]),
        attempts=int(row["attempts"]),
        response_status=int(row["response_status"]) if row["response_status"] else None,
        error=str(row["error"]) if row["error"] else None,
        next_attempt_at=parse_iso(row["next_attempt_at"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        delivered_at=parse_iso(row["delivered_at"]),
        url=str(row["url"]),
        secret=str(row["secret"]),
    )
