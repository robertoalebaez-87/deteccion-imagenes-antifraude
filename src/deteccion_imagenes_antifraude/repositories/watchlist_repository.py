"""Persistencia de listas de vigilancia y sus coincidencias."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso


@dataclass(frozen=True, slots=True)
class WatchlistEntry:
    """Entrada configurada por administracion o supervision."""

    id: int
    entry_type: str
    value: str
    label: str
    active: bool
    created_by: str
    created_at: datetime
    updated_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "entry_type": self.entry_type,
            "value": self.value,
            "label": self.label,
            "active": self.active,
            "created_by": self.created_by,
            "created_at": to_iso(self.created_at),
            "updated_at": to_iso(self.updated_at),
        }


@dataclass(frozen=True, slots=True)
class WatchlistHit:
    """Coincidencia registrada entre una entrada y un caso."""

    id: int
    entry_id: int
    case_id: str
    entry_type: str
    value: str
    label: str
    matched_value: str
    created_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "entry_id": self.entry_id,
            "case_id": self.case_id,
            "entry_type": self.entry_type,
            "value": self.value,
            "label": self.label,
            "matched_value": self.matched_value,
            "created_at": to_iso(self.created_at),
        }


_UPDATABLE = frozenset({"value", "label", "active"})


class WatchlistRepository:
    """CRUD de entradas y registro idempotente de coincidencias."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def list_entries(self, *, active_only: bool = False) -> list[WatchlistEntry]:
        clause = " WHERE active = 1" if active_only else ""
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM watchlist_entries{clause} ORDER BY entry_type, value"
            ).fetchall()
        return [_entry(row) for row in rows]

    def get(self, entry_id: int) -> WatchlistEntry | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM watchlist_entries WHERE id = ?",
                (int(entry_id),),
            ).fetchone()
        return _entry(row) if row else None

    def find(self, entry_type: str, value: str) -> WatchlistEntry | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM watchlist_entries WHERE entry_type = ? AND value = ?",
                (entry_type, value),
            ).fetchone()
        return _entry(row) if row else None

    def create(
        self,
        *,
        entry_type: str,
        value: str,
        label: str,
        created_by: str,
        now: datetime,
    ) -> WatchlistEntry:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO watchlist_entries
                    (entry_type, value, label, active, created_by, created_at, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, ?)
                """,
                (entry_type, value, label, created_by, to_iso(now), to_iso(now)),
            )
            connection.commit()
            entry_id = int(cursor.lastrowid or 0)
        created = self.get(entry_id)
        if created is None:  # pragma: no cover - defensa
            raise sqlite3.DatabaseError("no se pudo leer la entrada creada")
        return created

    def update(self, entry_id: int, **fields: Any) -> WatchlistEntry | None:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"campos no soportados: {sorted(unknown)}")
        if not fields:
            return self.get(entry_id)
        payload = {
            name: int(value) if name == "active" else value for name, value in fields.items()
        }
        assignments = ", ".join(f"{name} = ?" for name in payload)
        with self._database.connect() as connection:
            connection.execute(
                f"UPDATE watchlist_entries SET {assignments} WHERE id = ?",
                [*payload.values(), int(entry_id)],
            )
            connection.commit()
        return self.get(entry_id)

    def delete(self, entry_id: int) -> bool:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM watchlist_entries WHERE id = ?",
                (int(entry_id),),
            )
            connection.commit()
            return bool(cursor.rowcount)

    def record_hit(
        self,
        *,
        entry_id: int,
        case_id: str,
        matched_value: str,
        now: datetime,
    ) -> bool:
        """Registra la coincidencia; devuelve si era nueva."""
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO watchlist_hits
                    (entry_id, case_id, matched_value, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (entry_id, case_id) DO NOTHING
                """,
                (int(entry_id), case_id, matched_value, to_iso(now)),
            )
            connection.commit()
            return bool(cursor.rowcount)

    def hits_for_case(self, case_id: str) -> list[WatchlistHit]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT hit.*, entry.entry_type, entry.value, entry.label
                  FROM watchlist_hits AS hit
                  JOIN watchlist_entries AS entry ON entry.id = hit.entry_id
                 WHERE hit.case_id = ?
                 ORDER BY hit.created_at ASC, hit.id ASC
                """,
                (case_id,),
            ).fetchall()
        return [_hit(row) for row in rows]


def _entry(row: sqlite3.Row) -> WatchlistEntry:
    return WatchlistEntry(
        id=int(row["id"]),
        entry_type=str(row["entry_type"]),
        value=str(row["value"]),
        label=str(row["label"]),
        active=bool(row["active"]),
        created_by=str(row["created_by"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
    )


def _hit(row: sqlite3.Row) -> WatchlistHit:
    return WatchlistHit(
        id=int(row["id"]),
        entry_id=int(row["entry_id"]),
        case_id=str(row["case_id"]),
        entry_type=str(row["entry_type"]),
        value=str(row["value"]),
        label=str(row["label"]),
        matched_value=str(row["matched_value"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
    )
