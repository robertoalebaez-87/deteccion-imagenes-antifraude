"""Revocacion de tokens JWT por identificador (``jti``)."""

from __future__ import annotations

from datetime import datetime

from ..db.database import Database
from ..domain.clock import to_iso


class TokenRepository:
    """Lista de tokens revocados antes de su expiracion."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def revoke(
        self,
        *,
        jti: str,
        user_id: str,
        expires_at: datetime,
        revoked_at: datetime,
        reason: str = "",
    ) -> None:
        """Registra un token revocado (idempotente)."""
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO revoked_tokens (jti, user_id, expires_at, revoked_at, reason)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (jti) DO NOTHING
                """,
                (
                    jti,
                    user_id,
                    to_iso(expires_at),
                    to_iso(revoked_at),
                    reason[:120],
                ),
            )
            connection.commit()

    def is_revoked(self, jti: str) -> bool:
        """Indica si el token ya fue revocado."""
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM revoked_tokens WHERE jti = ?",
                (jti,),
            ).fetchone()
        return row is not None

    def purge_expired(self, now: datetime) -> int:
        """Elimina revocaciones cuyo token ya expiro; devuelve cuantas."""
        with self._database.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM revoked_tokens WHERE expires_at <= ?",
                (to_iso(now),),
            )
            connection.commit()
            return int(cursor.rowcount or 0)
