"""Repositorio append-only del historial auditable."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso
from ..domain.models import AuditEvent


@dataclass(frozen=True, slots=True)
class AuditQuery:
    """Filtros del historial auditable."""

    case_id: str | None = None
    action: str | None = None
    actor: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    search: str | None = None
    page: int = 1
    page_size: int = 50

    @property
    def offset(self) -> int:
        return max(0, (self.page - 1) * self.page_size)


class AuditRepository:
    """Insert y consulta de eventos auditables."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(
        self,
        *,
        created_at: datetime,
        action: str,
        action_label: str,
        actor: str,
        actor_name: str,
        case_id: str | None,
        result: str,
        description: str,
        detail: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO audit_events (
                    created_at, action, action_label, actor, actor_name, case_id,
                    result, description, detail_json, ip_address, user_agent
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    to_iso(created_at),
                    action,
                    action_label,
                    actor,
                    actor_name,
                    case_id,
                    result,
                    description,
                    json.dumps(detail or {}, ensure_ascii=False, sort_keys=True),
                    ip_address,
                    user_agent,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid or 0)

    def list(self, query: AuditQuery) -> tuple[list[AuditEvent], int]:
        where, params = _where(query)
        with self._database.connect() as connection:
            total_row = connection.execute(
                f"SELECT COUNT(*) AS total FROM audit_events{where}", params
            ).fetchone()
            rows = connection.execute(
                f"""
                SELECT * FROM audit_events{where}
                 ORDER BY created_at DESC, id DESC
                 LIMIT ? OFFSET ?
                """,
                [*params, query.page_size, query.offset],
            ).fetchall()
        return [_event_from_row(row) for row in rows], int(total_row["total"])

    def for_case(self, case_id: str, limit: int = 200) -> list[AuditEvent]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM audit_events
                 WHERE case_id = ?
                 ORDER BY created_at ASC, id ASC
                 LIMIT ?
                """,
                (case_id, limit),
            ).fetchall()
        return [_event_from_row(row) for row in rows]

    def actions(self) -> list[tuple[str, str]]:
        """Acciones distintas registradas, para poblar filtros."""
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT DISTINCT action, action_label FROM audit_events ORDER BY action_label"
            ).fetchall()
        return [(str(row["action"]), str(row["action_label"])) for row in rows]


def _where(query: AuditQuery) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if query.case_id:
        clauses.append("case_id = ?")
        params.append(query.case_id)
    if query.action:
        clauses.append("action = ?")
        params.append(query.action)
    if query.actor:
        clauses.append("actor = ?")
        params.append(query.actor.strip().lower())
    if query.date_from:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(query.date_from)
    if query.date_to:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(query.date_to)
    if query.search:
        needle = f"%{query.search.strip().lower()}%"
        clauses.append(
            "(lower(description) LIKE ? OR lower(actor) LIKE ? OR "
            "lower(COALESCE(case_id, '')) LIKE ?)"
        )
        params.extend([needle, needle, needle])
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def _event_from_row(row: sqlite3.Row) -> AuditEvent:
    try:
        detail = json.loads(str(row["detail_json"] or "{}"))
    except json.JSONDecodeError:
        detail = {}
    return AuditEvent(
        id=int(row["id"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        action=str(row["action"]),
        action_label=str(row["action_label"]),
        actor=str(row["actor"]),
        actor_name=str(row["actor_name"]),
        case_id=str(row["case_id"]) if row["case_id"] else None,
        result=str(row["result"]),
        description=str(row["description"]),
        detail=detail if isinstance(detail, dict) else {},
        ip_address=str(row["ip_address"]) if row["ip_address"] else None,
        user_agent=str(row["user_agent"]) if row["user_agent"] else None,
    )
