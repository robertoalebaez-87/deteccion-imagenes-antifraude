"""Retroalimentacion del analista sobre la sugerencia del modelo."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso


@dataclass(frozen=True, slots=True)
class CaseFeedback:
    """Acuerdo o desacuerdo registrado para un caso."""

    case_id: str
    agreement: str
    final_label: str | None
    reason: str
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "available": True,
            "case_id": self.case_id,
            "agreement": self.agreement,
            "final_label": self.final_label,
            "reason": self.reason,
            "created_by": self.created_by,
            "created_by_name": self.created_by_name,
            "created_at": to_iso(self.created_at),
            "updated_at": to_iso(self.updated_at),
        }


class FeedbackRepository:
    """Una retroalimentacion vigente por caso (upsert)."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get(self, case_id: str) -> CaseFeedback | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM case_feedback WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        return _from_row(row) if row else None

    def upsert(
        self,
        *,
        case_id: str,
        agreement: str,
        final_label: str | None,
        reason: str,
        author: str,
        author_name: str,
        now: datetime,
    ) -> CaseFeedback:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO case_feedback (
                    case_id, agreement, final_label, reason,
                    created_by, created_by_name, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (case_id) DO UPDATE SET
                    agreement = excluded.agreement,
                    final_label = excluded.final_label,
                    reason = excluded.reason,
                    updated_at = excluded.updated_at
                """,
                (
                    case_id,
                    agreement,
                    final_label,
                    reason,
                    author,
                    author_name,
                    to_iso(now),
                    to_iso(now),
                ),
            )
            connection.commit()
            row = connection.execute(
                "SELECT * FROM case_feedback WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if row is None:  # pragma: no cover - defensa
            raise sqlite3.DatabaseError("no se pudo leer la retroalimentacion guardada")
        return _from_row(row)

    def summary(self) -> dict[str, int]:
        """Conteos por acuerdo para tableros y exportaciones."""
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT agreement, COUNT(*) AS total FROM case_feedback GROUP BY agreement"
            ).fetchall()
        return {str(row["agreement"]): int(row["total"]) for row in rows}


def _from_row(row: sqlite3.Row) -> CaseFeedback:
    return CaseFeedback(
        case_id=str(row["case_id"]),
        agreement=str(row["agreement"]),
        final_label=str(row["final_label"]) if row["final_label"] else None,
        reason=str(row["reason"]),
        created_by=str(row["created_by"]),
        created_by_name=str(row["created_by_name"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
    )
