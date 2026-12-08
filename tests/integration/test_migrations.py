"""La migracion 002 amplia el CHECK de estado sin perder datos existentes."""

from __future__ import annotations

from pathlib import Path

from deteccion_imagenes_antifraude.db.database import (
    MIGRATIONS_DIR,
    Database,
    _apply_script,
)

CASE_ID = "C-20261208-AAAA-BBBB"


def _seed_initial_schema(database: Database) -> None:
    """Deja la base en el estado de la migracion 001 con un caso y una nota."""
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
        connection.execute(
            """
            INSERT INTO cases (
                id, created_at, updated_at, status, risk_level, result, score,
                threshold, image_hash, image_filename, image_format, image_size_bytes,
                image_width, image_height, model_version, source, low_confidence,
                recommendation, audit_line, retention_days, created_by, created_by_name
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                CASE_ID,
                "2026-12-08T10:00:00Z",
                "2026-12-08T10:00:00Z",
                "in_review",
                "high",
                "fake",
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
                "admin@antifraude.local",
                "Admin",
            ),
        )
        connection.execute(
            """
            INSERT INTO case_notes (case_id, author, author_name, note, created_at)
            VALUES (?,?,?,?,?)
            """,
            (CASE_ID, "admin@antifraude.local", "Admin", "Nota previa", "2026-12-08T10:05:00Z"),
        )
        connection.commit()


def test_migration_002_keeps_notes_and_allows_audit(tmp_path: Path) -> None:
    # Arrange
    database = Database(tmp_path / "db.sqlite")
    _seed_initial_schema(database)

    # Act
    applied = database.migrate()

    # Assert
    assert "002_audit_status" in applied
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM case_notes").fetchone()[0] == 1
        connection.execute("UPDATE cases SET status = 'audit' WHERE id = ?", (CASE_ID,))
        connection.commit()
        status = connection.execute("SELECT status FROM cases WHERE id = ?", (CASE_ID,)).fetchone()[
            0
        ]
    assert status == "audit"
