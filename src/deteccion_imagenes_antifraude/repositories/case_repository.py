"""Repositorio de casos antifraude."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso
from ..domain.enums import (
    AuditValidation,
    CaseResult,
    CaseStatus,
    EvidenceSource,
    RiskLevel,
)
from ..domain.models import Case, CaseNote

# Columnas que el flujo de revision puede modificar. El repositorio las escribe
# con SQL explicito y rechaza cualquier nombre fuera de esta lista.
_WORKFLOW_COLUMNS = frozenset(
    {
        "status",
        "updated_at",
        "resolution",
        "closed_at",
        "closed_by",
        "closed_by_role",
        "decision",
        "decision_by",
        "decision_by_name",
        "decision_at",
        "audit_validation",
        "audit_validated_by",
        "audit_validated_by_name",
        "audit_validated_at",
        "audit_validation_note",
    }
)

_SORT_CLAUSES = {
    "newest": "created_at DESC",
    "oldest": "created_at ASC",
    "score_desc": "score DESC, created_at DESC",
    "score_asc": "score ASC, created_at DESC",
    "risk": (
        "CASE risk_level WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'medium' THEN 2 ELSE 3 END ASC, created_at DESC"
    ),
    # Cola inteligente: prioridad por riesgo, luego antiguedad y score.
    "queue": (
        "CASE risk_level WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'medium' THEN 2 ELSE 3 END ASC, created_at ASC, score DESC"
    ),
    "updated": "updated_at DESC",
}


@dataclass(frozen=True, slots=True)
class HashCandidate:
    """Proyeccion ligera de un caso para comparar huellas perceptuales."""

    case_id: str
    perceptual_hash: str
    created_at: datetime
    assigned_to_name: str | None
    status: str
    result: str
    decision: str | None


@dataclass(frozen=True, slots=True)
class PurgeCandidate:
    """Caso cuya evidencia supero su periodo de retencion."""

    case_id: str
    created_at: datetime
    retention_days: int
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class CaseQuery:
    """Filtros de consulta de casos."""

    status: str | None = None
    risk: str | None = None
    result: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    search: str | None = None
    assigned_to: str | None = None
    image_hash: str | None = None
    min_score: float | None = None
    max_score: float | None = None
    sort: str = "newest"
    page: int = 1
    page_size: int = 25

    @property
    def offset(self) -> int:
        return max(0, (self.page - 1) * self.page_size)


class CaseRepository:
    """Acceso a casos, observaciones y agregados del tablero."""

    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ CRUD
    def exists(self, case_id: str) -> bool:
        with self._database.connect() as connection:
            row = connection.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone()
        return row is not None

    def create(self, case: Case) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO cases (
                    id, created_at, updated_at, status, risk_level, result, score,
                    threshold, image_hash, image_filename, image_format,
                    image_size_bytes, image_width, image_height, model_version,
                    source, low_confidence, recommendation, audit_line,
                    retention_days, created_by, created_by_name, assigned_to,
                    assigned_to_name, assigned_at, latency_ms, resolution, closed_at,
                    closed_by, closed_by_role, decision, decision_by, decision_by_name,
                    decision_at, audit_validation, audit_validated_by,
                    audit_validated_by_name, audit_validated_at,
                    audit_validation_note, evidence_source, source_url,
                    downloaded_at, perceptual_hash, metadata_json, detections_json,
                    explanation_json, original_path, heatmap_path
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    case.id,
                    to_iso(case.created_at),
                    to_iso(case.updated_at),
                    case.status.value,
                    case.risk_level.value,
                    case.result.value,
                    case.score,
                    case.threshold,
                    case.image_hash,
                    case.image_filename,
                    case.image_format,
                    case.image_size_bytes,
                    case.image_width,
                    case.image_height,
                    case.model_version,
                    case.source,
                    int(case.low_confidence),
                    case.recommendation,
                    case.audit_line,
                    case.retention_days,
                    case.created_by,
                    case.created_by_name,
                    case.assigned_to,
                    case.assigned_to_name,
                    to_iso(case.assigned_at),
                    case.latency_ms,
                    case.resolution,
                    to_iso(case.closed_at),
                    case.closed_by,
                    case.closed_by_role,
                    case.decision.value if case.decision else None,
                    case.decision_by,
                    case.decision_by_name,
                    to_iso(case.decision_at),
                    case.audit_validation.value if case.audit_validation else None,
                    case.audit_validated_by,
                    case.audit_validated_by_name,
                    to_iso(case.audit_validated_at),
                    case.audit_validation_note,
                    case.evidence_source.value,
                    case.source_url,
                    to_iso(case.downloaded_at),
                    case.perceptual_hash,
                    _dump(case.metadata),
                    _dump(case.detections),
                    _dump(case.explanation),
                    case.original_path,
                    case.heatmap_path,
                ),
            )
            connection.commit()

    def get(self, case_id: str) -> Case | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        return _case_from_row(row) if row else None

    def find_by_hash(self, image_hash: str) -> Case | None:
        """Caso mas reciente con el mismo SHA-256 (deteccion de duplicados)."""
        with self._database.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM cases
                 WHERE image_hash = ?
                 ORDER BY created_at DESC, id DESC
                 LIMIT 1
                """,
                (image_hash.strip().lower(),),
            ).fetchone()
        return _case_from_row(row) if row else None

    def count_by_hash(self, image_hash: str) -> int:
        """Cuantos casos existen con el mismo SHA-256."""
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM cases WHERE image_hash = ?",
                (image_hash.strip().lower(),),
            ).fetchone()
        return int(row["total"])

    def hash_candidates(self, exclude_case_id: str) -> list[HashCandidate]:
        """Huellas perceptuales de todos los demas casos en una sola consulta."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT id, perceptual_hash, created_at, assigned_to_name,
                       status, result, decision
                  FROM cases
                 WHERE perceptual_hash IS NOT NULL AND id <> ?
                """,
                (exclude_case_id,),
            ).fetchall()
        return [
            HashCandidate(
                case_id=str(row["id"]),
                perceptual_hash=str(row["perceptual_hash"]),
                created_at=parse_iso(row["created_at"]) or datetime.min,
                assigned_to_name=(
                    str(row["assigned_to_name"]) if row["assigned_to_name"] else None
                ),
                status=str(row["status"]),
                result=str(row["result"]),
                decision=str(row["decision"]) if row["decision"] else None,
            )
            for row in rows
        ]

    def cases_without_perceptual_hash(self) -> list[tuple[str, str | None]]:
        """(id, ruta de la imagen original) de los casos sin pHash."""
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT id, original_path FROM cases WHERE perceptual_hash IS NULL"
            ).fetchall()
        return [
            (str(row["id"]), str(row["original_path"]) if row["original_path"] else None)
            for row in rows
        ]

    def set_perceptual_hash(self, case_id: str, perceptual_hash: str) -> None:
        """Guarda la huella perceptual de un caso existente (backfill)."""
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE cases SET perceptual_hash = ? WHERE id = ?",
                (perceptual_hash, case_id),
            )
            connection.commit()

    def list(self, query: CaseQuery) -> tuple[list[Case], int]:
        where, params = _where(query)
        order = _SORT_CLAUSES.get(query.sort, _SORT_CLAUSES["newest"])
        with self._database.connect() as connection:
            total_row = connection.execute(
                f"SELECT COUNT(*) AS total FROM cases{where}", params
            ).fetchone()
            rows = connection.execute(
                f"SELECT * FROM cases{where} ORDER BY {order} LIMIT ? OFFSET ?",
                [*params, query.page_size, query.offset],
            ).fetchall()
        return [_case_from_row(row) for row in rows], int(total_row["total"])

    def iter_all(self, query: CaseQuery) -> list[Case]:
        where, params = _where(query)
        order = _SORT_CLAUSES.get(query.sort, _SORT_CLAUSES["newest"])
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM cases{where} ORDER BY {order}", params
            ).fetchall()
        return [_case_from_row(row) for row in rows]

    def purge_candidates(self, now: datetime, *, limit: int = 100) -> list[PurgeCandidate]:
        """Casos sin purgar cuya retencion ya vencio, del mas antiguo al mas nuevo."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT id, created_at, retention_days
                  FROM cases
                 WHERE purged_at IS NULL
                 ORDER BY created_at ASC
                 LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        candidates: list[PurgeCandidate] = []
        for row in rows:
            created = parse_iso(row["created_at"])
            if created is None:
                continue
            days = int(row["retention_days"])
            expires = _purge_expiry(created, days)
            if expires <= now:
                candidates.append(
                    PurgeCandidate(
                        case_id=str(row["id"]),
                        created_at=created,
                        retention_days=days,
                        expires_at=expires,
                    )
                )
        return candidates

    def mark_purged(self, case_ids: list[str], now: datetime) -> int:
        """Marca evidencias eliminadas y borra sus rutas; no toca el historial."""
        if not case_ids:
            return 0
        placeholders = ", ".join("?" for _ in case_ids)
        with self._database.connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE cases
                   SET purged_at = ?, original_path = NULL, heatmap_path = NULL
                 WHERE id IN ({placeholders}) AND purged_at IS NULL
                """,
                [to_iso(now), *case_ids],
            )
            connection.commit()
            return int(cursor.rowcount or 0)

    def update_workflow(self, case_id: str, **fields: Any) -> Case | None:
        """Actualiza columnas del flujo de revision (lista blanca explicita)."""
        unknown = set(fields) - _WORKFLOW_COLUMNS
        if unknown:
            raise ValueError(f"columnas de flujo no soportadas: {sorted(unknown)}")
        if not fields:
            return self.get(case_id)
        payload = {name: _serialize(value) for name, value in fields.items()}
        assignments = ", ".join(f"{name} = ?" for name in payload)
        with self._database.connect() as connection:
            connection.execute(
                f"UPDATE cases SET {assignments} WHERE id = ?",
                [*payload.values(), case_id],
            )
            connection.commit()
        return self.get(case_id)

    def update_risk(self, case_id: str, *, risk: RiskLevel, updated_at: datetime) -> Case | None:
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE cases SET risk_level = ?, updated_at = ? WHERE id = ?",
                (risk.value, to_iso(updated_at), case_id),
            )
            connection.commit()
        return self.get(case_id)

    def assign(
        self,
        case_id: str,
        *,
        email: str | None,
        full_name: str | None,
        updated_at: datetime,
    ) -> Case | None:
        with self._database.connect() as connection:
            connection.execute(
                """
                UPDATE cases
                   SET assigned_to = ?, assigned_to_name = ?, updated_at = ?,
                       assigned_at = COALESCE(assigned_at, ?)
                 WHERE id = ?
                """,
                (email, full_name, to_iso(updated_at), to_iso(updated_at), case_id),
            )
            connection.commit()
        return self.get(case_id)

    # -------------------------------------------------------------- notas
    def add_note(
        self,
        *,
        case_id: str,
        author: str,
        author_name: str,
        note: str,
        created_at: datetime,
    ) -> CaseNote:
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO case_notes (case_id, author, author_name, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (case_id, author, author_name, note, to_iso(created_at)),
            )
            connection.commit()
            note_id = int(cursor.lastrowid or 0)
        return CaseNote(
            id=note_id,
            case_id=case_id,
            author=author,
            author_name=author_name,
            note=note,
            created_at=created_at,
        )

    def notes(self, case_id: str) -> list[CaseNote]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM case_notes WHERE case_id = ? ORDER BY created_at ASC",
                (case_id,),
            ).fetchall()
        return [_note_from_row(row) for row in rows]

    def get_note(self, note_id: int) -> CaseNote | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM case_notes WHERE id = ?", (note_id,)).fetchone()
        return _note_from_row(row) if row else None

    def update_note(
        self,
        note_id: int,
        *,
        note: str,
        edited_by: str,
        edited_at: datetime,
    ) -> CaseNote | None:
        """Actualiza el texto de una observacion dejando rastro de la edicion."""
        with self._database.connect() as connection:
            connection.execute(
                """
                UPDATE case_notes
                   SET note = ?, edited_by = ?, edited_at = ?
                 WHERE id = ?
                """,
                (note, edited_by, to_iso(edited_at), note_id),
            )
            connection.commit()
        return self.get_note(note_id)

    # ----------------------------------------------------------- agregados
    def aggregates(self, query: CaseQuery) -> dict[str, Any]:
        """Metricas del tablero ejecutivo para el filtro vigente."""
        where, params = _where(query)
        with self._database.connect() as connection:
            row = connection.execute(
                f"""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                    SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                    SUM(CASE WHEN low_confidence = 1 THEN 1 ELSE 0 END) AS low_confidence,
                    SUM(CASE WHEN source = 'external' THEN 1 ELSE 0 END) AS external,
                    SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical,
                    SUM(CASE WHEN risk_level = 'high' THEN 1 ELSE 0 END) AS high,
                    SUM(CASE WHEN risk_level = 'medium' THEN 1 ELSE 0 END) AS medium,
                    SUM(CASE WHEN risk_level = 'low' THEN 1 ELSE 0 END) AS low,
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
                    SUM(CASE WHEN status = 'in_review' THEN 1 ELSE 0 END) AS in_review,
                    SUM(CASE WHEN status = 'escalated' THEN 1 ELSE 0 END) AS escalated,
                    SUM(CASE WHEN status = 'closed' THEN 1 ELSE 0 END) AS closed,
                    SUM(CASE WHEN status = 'definitive' THEN 1 ELSE 0 END) AS definitive,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END) AS returned,
                    SUM(CASE WHEN audit_validation = 'pending' THEN 1 ELSE 0 END)
                        AS pending_validation,
                    SUM(CASE WHEN audit_validation = 'rejected' THEN 1 ELSE 0 END)
                        AS rejected,
                    SUM(CASE WHEN status IN ('pending', 'in_review', 'escalated', 'returned')
                        THEN 1 ELSE 0 END) AS open_cases,
                    AVG(score) AS mean_score,
                    AVG(latency_ms) AS avg_latency_ms,
                    AVG(CASE WHEN closed_at IS NOT NULL
                        THEN (julianday(closed_at) - julianday(created_at)) * 86400.0
                        END) AS avg_close_seconds
                FROM cases{where}
                """,
                params,
            ).fetchone()
            by_day = connection.execute(
                f"""
                SELECT substr(created_at, 1, 10) AS day,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                       SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical
                  FROM cases{where}
                 GROUP BY day
                 ORDER BY day ASC
                """,
                params,
            ).fetchall()
            by_month = connection.execute(
                f"""
                SELECT substr(created_at, 1, 7) AS month,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                       AVG(score) AS mean_score
                  FROM cases{where}
                 GROUP BY month
                 ORDER BY month ASC
                """,
                params,
            ).fetchall()
            score_bins = connection.execute(
                f"""
                SELECT MIN(CAST(score * 10 AS INTEGER), 9) AS bin, COUNT(*) AS total
                  FROM cases{where}
                 GROUP BY bin
                """,
                params,
            ).fetchall()
        return {
            "totals": dict(row) if row else {},
            "by_day": [dict(item) for item in by_day],
            "by_month": [dict(item) for item in by_month],
            "score_bins": {int(item["bin"]): int(item["total"]) for item in score_bins},
        }

    def recent(self, limit: int = 8) -> list[Case]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM cases ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_case_from_row(row) for row in rows]


def _purge_expiry(created_at: datetime, retention_days: int) -> datetime:
    """Fecha en que la evidencia de un caso deja de retenerse."""
    return created_at + timedelta(days=max(1, int(retention_days)))


def _where(query: CaseQuery) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if query.status:
        clauses.append("status = ?")
        params.append(query.status)
    if query.risk:
        clauses.append("risk_level = ?")
        params.append(query.risk)
    if query.result:
        clauses.append("result = ?")
        params.append(query.result)
    if query.date_from:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(query.date_from)
    if query.date_to:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(query.date_to)
    if query.assigned_to:
        clauses.append("assigned_to = ?")
        params.append(query.assigned_to.strip().lower())
    if query.min_score is not None:
        clauses.append("score >= ?")
        params.append(query.min_score)
    if query.max_score is not None:
        clauses.append("score <= ?")
        params.append(query.max_score)
    if query.search:
        needle = _like_needle(query.search)
        clauses.append(
            "(lower(id) LIKE ? ESCAPE '!' OR lower(image_filename) LIKE ? ESCAPE '!' "
            "OR lower(COALESCE(assigned_to, '')) LIKE ? ESCAPE '!' "
            "OR lower(image_hash) LIKE ? ESCAPE '!')"
        )
        params.extend([needle, needle, needle, needle])
    if query.image_hash:
        needle = _normalize_hash(query.image_hash)
        if len(needle) == 64:
            # Hash completo: igualdad exacta y uso del indice idx_cases_image_hash.
            clauses.append("image_hash = ?")
            params.append(needle)
        elif needle:
            clauses.append("image_hash LIKE ? ESCAPE '!'")
            params.append(_like_needle(needle))
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def _json_default(value: Any) -> Any:
    """Convierte tipos externos (p. ej. IFDRational de PIL) a JSON seguro."""
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return str(value)


def _dump(value: dict[str, Any] | None) -> str:
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True, default=_json_default)


def _like_needle(value: str) -> str:
    """Patron LIKE literal (escapa comodines) para busquedas parciales."""
    escaped = value.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def _normalize_hash(value: str) -> str:
    """Normaliza un hash pegado: espacios, mayusculas y prefijo `sha256:`."""
    raw = "".join(value.split()).lower()
    if raw.startswith("sha256:"):
        raw = raw[len("sha256:") :]
    return raw


def _serialize(value: Any) -> Any:
    """Traduce valores del dominio a tipos aceptados por SQLite."""
    if isinstance(value, datetime):
        return to_iso(value)
    if isinstance(value, StrEnum):
        return value.value
    return value


def _loads(value: object) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _note_from_row(row: sqlite3.Row) -> CaseNote:
    return CaseNote(
        id=int(row["id"]),
        case_id=str(row["case_id"]),
        author=str(row["author"]),
        author_name=str(row["author_name"]),
        note=str(row["note"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        edited_at=parse_iso(row["edited_at"]),
        edited_by=str(row["edited_by"]) if row["edited_by"] else None,
    )


def _case_from_row(row: sqlite3.Row) -> Case:
    return Case(
        id=str(row["id"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        updated_at=parse_iso(row["updated_at"]) or datetime.min,
        status=CaseStatus(str(row["status"])),
        risk_level=RiskLevel(str(row["risk_level"])),
        result=CaseResult(str(row["result"])),
        score=float(row["score"]),
        threshold=float(row["threshold"]),
        image_hash=str(row["image_hash"]),
        image_filename=str(row["image_filename"]),
        image_format=str(row["image_format"]),
        image_size_bytes=int(row["image_size_bytes"]),
        image_width=int(row["image_width"]),
        image_height=int(row["image_height"]),
        model_version=str(row["model_version"]),
        source=str(row["source"]),
        low_confidence=bool(row["low_confidence"]),
        recommendation=str(row["recommendation"]),
        audit_line=int(row["audit_line"]),
        retention_days=int(row["retention_days"]),
        created_by=str(row["created_by"]),
        created_by_name=str(row["created_by_name"]),
        assigned_to=str(row["assigned_to"]) if row["assigned_to"] else None,
        assigned_to_name=str(row["assigned_to_name"]) if row["assigned_to_name"] else None,
        assigned_at=parse_iso(row["assigned_at"]),
        latency_ms=float(row["latency_ms"]) if row["latency_ms"] is not None else None,
        resolution=str(row["resolution"]) if row["resolution"] else None,
        closed_at=parse_iso(row["closed_at"]),
        closed_by=str(row["closed_by"]) if row["closed_by"] else None,
        closed_by_role=str(row["closed_by_role"]) if row["closed_by_role"] else None,
        decision=CaseResult(str(row["decision"])) if row["decision"] else None,
        decision_by=str(row["decision_by"]) if row["decision_by"] else None,
        decision_by_name=(str(row["decision_by_name"]) if row["decision_by_name"] else None),
        decision_at=parse_iso(row["decision_at"]),
        audit_validation=(
            AuditValidation(str(row["audit_validation"])) if row["audit_validation"] else None
        ),
        audit_validated_by=(str(row["audit_validated_by"]) if row["audit_validated_by"] else None),
        audit_validated_by_name=(
            str(row["audit_validated_by_name"]) if row["audit_validated_by_name"] else None
        ),
        audit_validated_at=parse_iso(row["audit_validated_at"]),
        audit_validation_note=(
            str(row["audit_validation_note"]) if row["audit_validation_note"] else None
        ),
        evidence_source=EvidenceSource(str(row["evidence_source"])),
        source_url=str(row["source_url"]) if row["source_url"] else None,
        downloaded_at=parse_iso(row["downloaded_at"]),
        perceptual_hash=str(row["perceptual_hash"]) if row["perceptual_hash"] else None,
        metadata=_loads(row["metadata_json"]),
        detections=_loads(row["detections_json"]),
        explanation=_loads(row["explanation_json"]),
        original_path=str(row["original_path"]) if row["original_path"] else None,
        heatmap_path=str(row["heatmap_path"]) if row["heatmap_path"] else None,
    )
