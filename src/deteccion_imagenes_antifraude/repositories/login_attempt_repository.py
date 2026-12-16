"""Intentos de acceso fallidos para el bloqueo por fuerza bruta."""

from __future__ import annotations

from datetime import datetime

from ..db.database import Database


class LoginAttemptRepository:
    """Ventana deslizante persistente por clave (correo + IP)."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def register(self, key: str, at: datetime) -> None:
        """Anota un intento fallido."""
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO login_attempts (attempt_key, attempted_at) VALUES (?, ?)",
                (key, at.isoformat()),
            )
            connection.commit()

    def recent(self, key: str, since: datetime) -> list[datetime]:
        """Intentos de la clave dentro de la ventana, del más antiguo al más nuevo."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT attempted_at FROM login_attempts
                 WHERE attempt_key = ? AND attempted_at >= ?
                 ORDER BY attempted_at ASC
                """,
                (key, since.isoformat()),
            ).fetchall()
        return [datetime.fromisoformat(str(row["attempted_at"])) for row in rows]

    def clear(self, key: str) -> None:
        """Borra los intentos de una clave tras un acceso correcto."""
        with self._database.connect() as connection:
            connection.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (key,))
            connection.commit()

    def purge(self, before: datetime) -> int:
        """Elimina intentos viejos para que la tabla no crezca sin límite."""
        with self._database.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM login_attempts WHERE attempted_at < ?",
                (before.isoformat(),),
            )
            connection.commit()
            return int(cursor.rowcount or 0)


__all__ = ["LoginAttemptRepository"]
