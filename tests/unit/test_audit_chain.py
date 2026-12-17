"""Cadena de hashes del historial auditable."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from deteccion_imagenes_antifraude.db.database import Database
from deteccion_imagenes_antifraude.repositories.audit_repository import AuditRepository


def _repository(tmp_path: Path) -> tuple[Database, AuditRepository]:
    database = Database(tmp_path / "audit.db")
    database.migrate()
    return database, AuditRepository(database)


def _add(repo: AuditRepository, *, action: str = "case.created", description: str = "Caso") -> int:
    return repo.add(
        created_at=datetime.now(UTC),
        action=action,
        action_label=action,
        actor="analista@example.com",
        actor_name="Analista",
        case_id="C-20261213-AAAAAA-0001",
        result="ok",
        description=description,
        detail={"score": 0.75, "anidado": {"x": 1}},
        ip_address="127.0.0.1",
        user_agent="pytest",
    )


def test_la_cadena_valida(tmp_path: Path) -> None:
    # Arrange
    _, repo = _repository(tmp_path)
    _add(repo)
    _add(repo, action="case.closed")

    # Act
    result = repo.verify_chain()

    # Assert
    assert result == (True, None)


def test_detecta_un_evento_alterado(tmp_path: Path) -> None:
    # Arrange
    database, repo = _repository(tmp_path)
    first = _add(repo)
    _add(repo, action="case.closed")
    with database.connect() as connection:
        connection.execute(
            "UPDATE audit_events SET description = 'alterado' WHERE id = ?",
            (first,),
        )
        connection.commit()

    # Act
    valid, first_invalid = repo.verify_chain()

    # Assert
    assert valid is False
    assert first_invalid == first


def test_detecta_un_evento_borrado(tmp_path: Path) -> None:
    # Arrange
    database, repo = _repository(tmp_path)
    _add(repo)
    middle = _add(repo, action="case.assigned")
    _add(repo, action="case.closed")
    with database.connect() as connection:
        connection.execute("DELETE FROM audit_events WHERE id = ?", (middle,))
        connection.commit()

    # Act
    valid, _ = repo.verify_chain()

    # Assert
    assert valid is False
