"""Persistencia de lotes de analisis en segundo plano."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso

_UPDATABLE = frozenset({"status", "processed", "succeeded", "failed", "error", "updated_at"})


@dataclass(frozen=True, slots=True)
class AnalysisJob:
    """Cabecera de un lote."""

    id: str
    status: str
    total: int
    processed: int
    succeeded: int
    failed: int
    created_by: str
    work_dir: str
    error: str | None
    created_at: datetime
    updated_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.id,
            "status": self.status,
            "total": self.total,
            "processed": self.processed,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "created_by": self.created_by,
            "error": self.error,
            "created_at": to_iso(self.created_at),
            "updated_at": to_iso(self.updated_at),
        }


@dataclass(frozen=True, slots=True)
class AnalysisJobItem:
    """Resultado o error de un archivo del lote."""

    id: int
    job_id: str
    filename: str
    status: str
    result: dict[str, Any] | None
    error: str | None
    code: int | None
    updated_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "job_id": self.job_id,
            "filename": self.filename,
            "status": self.status,
            "result": self.result,
            "error": self.error,
            "code": self.code,
            "updated_at": to_iso(self.updated_at),
        }


class AnalysisJobRepository:
    """CRUD de lotes y sus archivos."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def create(
        self,
        *,
        job_id: str,
        total: int,
        created_by: str,
        work_dir: str,
        now: datetime,
    ) -> AnalysisJob:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO analysis_jobs
                    (id, status, total, created_by, work_dir, created_at, updated_at)
                VALUES (?, 'queued', ?, ?, ?, ?, ?)
                """,
                (job_id, int(total), created_by, work_dir, to_iso(now), to_iso(now)),
            )
            connection.commit()
        job = self.get(job_id)
        if job is None:  # pragma: no cover - defensa
            raise sqlite3.DatabaseError("no se pudo leer el lote creado")
        return job

    def add_items(self, job_id: str, filenames: list[str], now: datetime) -> None:
        with self._database.connect() as connection:
            connection.executemany(
                """
                INSERT INTO analysis_job_items (job_id, filename, status, updated_at)
                VALUES (?, ?, 'pending', ?)
                """,
                [(job_id, name, to_iso(now)) for name in filenames],
            )
            connection.commit()

    def get(self, job_id: str) -> AnalysisJob | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM analysis_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
        return _job(row) if row else None

    def items(self, job_id: str) -> list[AnalysisJobItem]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM analysis_job_items WHERE job_id = ? ORDER BY id",
                (job_id,),
            ).fetchall()
        return [_item(row) for row in rows]

    def update(self, job_id: str, **fields: Any) -> AnalysisJob | None:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"campos no soportados: {sorted(unknown)}")
        if not fields:
            return self.get(job_id)
        assignments = ", ".join(f"{name} = ?" for name in fields)
        with self._database.connect() as connection:
            connection.execute(
                f"UPDATE analysis_jobs SET {assignments} WHERE id = ?",
                [*fields.values(), job_id],
            )
            connection.commit()
        return self.get(job_id)

    def update_item(
        self,
        item_id: int,
        *,
        status: str,
        now: datetime,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        code: int | None = None,
    ) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                UPDATE analysis_job_items
                   SET status = ?, result_json = ?, error = ?, code = ?, updated_at = ?
                 WHERE id = ?
                """,
                (
                    status,
                    json.dumps(result, ensure_ascii=False, sort_keys=True)
                    if result is not None
                    else None,
                    error,
                    code,
                    to_iso(now),
                    int(item_id),
                ),
            )
            connection.commit()

    def unfinished(self) -> list[AnalysisJob]:
        """Lotes que quedaron a medias por un reinicio."""
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM analysis_jobs "
                "WHERE status IN ('queued', 'running') ORDER BY created_at"
            ).fetchall()
        return [_job(row) for row in rows]


def _job(row: sqlite3.Row) -> AnalysisJob:
    return AnalysisJob(
        id=str(row["id"]),
        status=str(row["status"]),
        total=int(row["total"]),
        processed=int(row["processed"]),
        succeeded=int(row["succeeded"]),
        failed=int(row["failed"]),
        created_by=str(row["created_by"]),
        work_dir=str(row["work_dir"]),
        error=str(row["error"]) if row["error"] else None,
        created_at=parse_iso(row["created_at"]) or datetime.min,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
    )


def _item(row: sqlite3.Row) -> AnalysisJobItem:
    raw = row["result_json"]
    result: dict[str, Any] | None = None
    if raw:
        try:
            value = json.loads(str(raw))
        except json.JSONDecodeError:
            value = None
        result = value if isinstance(value, dict) else None
    return AnalysisJobItem(
        id=int(row["id"]),
        job_id=str(row["job_id"]),
        filename=str(row["filename"]),
        status=str(row["status"]),
        result=result,
        error=str(row["error"]) if row["error"] else None,
        code=int(row["code"]) if row["code"] is not None else None,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
    )
