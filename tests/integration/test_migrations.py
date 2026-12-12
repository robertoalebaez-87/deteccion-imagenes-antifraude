"""Las migraciones conservan datos y mapean el flujo heredado al vigente."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude.db.database import (
    MIGRATIONS_DIR,
    Database,
    _apply_script,
)

CASE_ID = "C-20261208-AAAA-BBBB"
FRAUD_ID = "C-20261208-CCCC-DDDD"
DISCARDED_ID = "C-20261208-EEEE-FFFF"


def _seed_initial_schema(database: Database) -> None:
    """Deja la base en el estado de la migracion 001 con tres casos y una nota."""
    with database.connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        connection.commit()
        _apply_script(
            connection,
            "001_initial",
            (MIGRATIONS_DIR / "001_initial.sql").read_text(encoding="utf-8"),
        )
        for case_id, status, result, closed_at, closed_by in (
            (CASE_ID, "in_review", "fake", None, None),
            (FRAUD_ID, "confirmed_fraud", "fake", "2026-12-08T12:00:00Z", "auditor@x.com"),
            (DISCARDED_ID, "discarded", "real", "2026-12-08T13:00:00Z", "auditor@x.com"),
        ):
            connection.execute(
                """
                INSERT INTO cases (
                    id, created_at, updated_at, status, risk_level, result, score,
                    threshold, image_hash, image_filename, image_format, image_size_bytes,
                    image_width, image_height, model_version, source, low_confidence,
                    recommendation, audit_line, retention_days, created_by, created_by_name,
                    closed_at, closed_by
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    case_id,
                    "2026-12-08T10:00:00Z",
                    "2026-12-08T10:00:00Z",
                    status,
                    "high",
                    result,
                    0.9,
                    0.5,
                    "a" * 64,
                    "foto.png",
                    "png",
                    1024,
                    32,
                    32,
                    "modelo@v1",
                    "local",
                    0,
                    "review_priority",
                    1,
                    365,
                    "support@x.com",
                    "Soporte",
                    closed_at,
                    closed_by,
                ),
            )
        connection.execute(
            """
            INSERT INTO case_notes (case_id, author, author_name, note, created_at)
            VALUES (?,?,?,?,?)
            """,
            (CASE_ID, "admin@antifraude.local", "Admin", "Nota previa", "2026-12-08T10:05:00Z"),
        )
        connection.execute(
            """
            INSERT INTO users (id, email, full_name, role, password_hash, created_at)
            VALUES ('u-auditor', 'auditor@x.com', 'Auditora', 'auditor', 'hash',
                    '2026-12-01T00:00:00Z')
            """
        )
        connection.commit()


def test_migrations_preserve_data_and_map_legacy_statuses(tmp_path: Path) -> None:
    # Arrange: base en 001, luego 002, y un caso movido al estado `audit`.
    database = Database(tmp_path / "db.sqlite")
    _seed_initial_schema(database)
    with database.connect() as connection:
        _apply_script(
            connection,
            "002_audit_status",
            (MIGRATIONS_DIR / "002_audit_status.sql").read_text(encoding="utf-8"),
        )
        connection.execute("UPDATE cases SET status = 'audit' WHERE id = ?", (CASE_ID,))
        connection.commit()

    # Act
    applied = database.migrate()

    # Assert
    assert "003_case_workflow" in applied
    assert "004_users_support_role" in applied
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM case_notes").fetchone()[0] == 1
        rows = {
            str(row["id"]): row for row in connection.execute("SELECT * FROM cases ORDER BY id")
        }
        # `audit` vuelve a análisis: el flujo nuevo exige clasificación previa.
        assert rows[CASE_ID]["status"] == "in_review"
        assert rows[CASE_ID]["decision"] is None
        # Los cierres heredados quedan como cierre definitivo validado.
        assert rows[FRAUD_ID]["status"] == "definitive"
        assert rows[FRAUD_ID]["decision"] == "fake"
        assert rows[FRAUD_ID]["audit_validation"] == "confirmed"
        assert rows[FRAUD_ID]["audit_validated_by"] == "auditor@x.com"
        assert rows[DISCARDED_ID]["status"] == "definitive"
        assert rows[DISCARDED_ID]["decision"] == "real"

        # El CHECK vigente rechaza el estado heredado.
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE cases SET status = 'audit' WHERE id = ?", (CASE_ID,))

        # El rol Soporte TI ya es válido.
        connection.execute(
            """
            INSERT INTO users (id, email, full_name, role, password_hash, created_at)
            VALUES ('u-support', 'soporte@x.com', 'Soporte', 'support', 'hash',
                    '2026-12-09T00:00:00Z')
            """
        )
        role = connection.execute("SELECT role FROM users WHERE id = 'u-support'").fetchone()[0]
    assert role == "support"
