"""Conexion SQLite y migraciones versionadas.

SQLite es suficiente para una instancia unica y mantiene el despliegue simple.
El acceso se hace con una conexion corta por operacion y WAL habilitado para
soportar lecturas concurrentes durante los analisis.
"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..domain.clock import to_iso, utc_now

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Database:
    """Fabrica de conexiones y ejecutor de migraciones."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Abre una conexion configurada y la cierra al salir."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        with contextlib.suppress(OSError):
            self.path.chmod(0o600)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        try:
            yield connection
        finally:
            connection.close()

    def migrate(self) -> list[str]:
        """Aplica las migraciones pendientes y devuelve sus versiones."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        applied: list[str] = []
        with self.connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            connection.commit()
            known = {
                str(row["version"])
                for row in connection.execute("SELECT version FROM schema_migrations")
            }
            for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
                version = migration.stem
                if version in known:
                    continue
                script = migration.read_text(encoding="utf-8")
                _apply_script(connection, version, script)
                applied.append(version)
        return applied


def _apply_script(connection: sqlite3.Connection, version: str, script: str) -> None:
    """Ejecuta un script SQL y registra su version en la misma transaccion."""
    statements = _split_statements(script)
    with connection:
        for statement in statements:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (version, to_iso(utc_now())),
        )
    # Una migracion puede desactivar las claves foraneas (reconstruccion de una
    # tabla); al cerrar su transaccion se restauran para las siguientes.
    connection.execute("PRAGMA foreign_keys = ON")


def _split_statements(script: str) -> list[str]:
    """Divide un script en sentencias respetando literales de SQLite."""
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement and statement != ";":
                statements.append(statement)
            buffer = ""
    remainder = buffer.strip()
    if remainder and remainder != ";":
        statements.append(remainder)
    return statements
