"""Vinculos explicitos entre casos de la misma investigacion."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso
from ..domain.enums import CaseResult, CaseStatus


@dataclass(frozen=True, slots=True)
class CaseLink:
    """Vinculo con el resumen minimo del caso relacionado."""

    id: int
    case_id: str
    direction: str
    reason: str
    created_by: str
    created_by_name: str
    created_at: datetime
    status: str
    status_label: str
    result: str
    result_label: str
    risk_level: str
    assigned_to_name: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "case_id": self.case_id,
            "direction": self.direction,
            "reason": self.reason,
            "created_by": self.created_by,
            "created_by_name": self.created_by_name,
            "created_at": to_iso(self.created_at),
            "status": self.status,
            "status_label": self.status_label,
            "result": self.result,
            "result_label": self.result_label,
            "risk_level": self.risk_level,
            "assigned_to_name": self.assigned_to_name,
        }


class CaseLinkRepository:
    """CRUD de vinculos sin duplicar pares en ambos sentidos."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def exists_between(self, first: str, second: str) -> bool:
        with self._database.connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM case_links
                 WHERE (case_id = ? AND linked_case_id = ?)
                    OR (case_id = ? AND linked_case_id = ?)
                """,
                (first, second, second, first),
            ).fetchone()
        return row is not None

    def count_for_case(self, case_id: str) -> int:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM case_links WHERE case_id = ? OR linked_case_id = ?",
                (case_id, case_id),
            ).fetchone()
        return int(row["total"])

    def create(
        self,
        *,
        case_id: str,
        linked_case_id: str,
        reason: str,
        author: str,
        author_name: str,
        now: datetime,
    ) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO case_links
                    (case_id, linked_case_id, reason, created_by, created_by_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (case_id, linked_case_id, reason, author, author_name, to_iso(now)),
            )
            connection.commit()
            return int(cursor.lastrowid or 0)

    def delete(self, case_id: str, linked_case_id: str) -> bool:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM case_links
                 WHERE (case_id = ? AND linked_case_id = ?)
                    OR (case_id = ? AND linked_case_id = ?)
                """,
                (case_id, linked_case_id, linked_case_id, case_id),
            )
            connection.commit()
            return bool(cursor.rowcount)

    def for_case(self, case_id: str) -> list[CaseLink]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT link.*,
                       other.id AS other_id,
                       other.status,
                       other.result,
                       other.risk_level,
                       other.assigned_to_name,
                       CASE WHEN link.case_id = ? THEN 'out' ELSE 'in' END AS direction
                  FROM case_links AS link
                  JOIN cases AS other
                    ON other.id = CASE
                         WHEN link.case_id = ? THEN link.linked_case_id
                         ELSE link.case_id
                       END
                 WHERE link.case_id = ? OR link.linked_case_id = ?
                 ORDER BY link.created_at DESC, link.id DESC
                """,
                (case_id, case_id, case_id, case_id),
            ).fetchall()
        return [_link(row) for row in rows]


def _link(row: sqlite3.Row) -> CaseLink:
    status = str(row["status"])
    result = str(row["result"])
    risk = str(row["risk_level"])
    return CaseLink(
        id=int(row["id"]),
        case_id=str(row["other_id"]),
        direction=str(row["direction"]),
        reason=str(row["reason"]),
        created_by=str(row["created_by"]),
        created_by_name=str(row["created_by_name"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        status=status,
        status_label=CaseStatus(status).label,
        result=result,
        result_label=CaseResult(result).label,
        risk_level=risk,
        assigned_to_name=str(row["assigned_to_name"]) if row["assigned_to_name"] else None,
    )
