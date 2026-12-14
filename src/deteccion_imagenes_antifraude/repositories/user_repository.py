"""Repositorio de usuarios."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from ..db.database import Database
from ..domain.clock import parse_iso, to_iso
from ..domain.enums import Role
from ..domain.models import User


class UserRepository:
    """Acceso a la tabla `users`."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def count(self) -> int:
        with self._database.connect() as connection:
            row = connection.execute("SELECT COUNT(*) AS total FROM users").fetchone()
        return int(row["total"])

    def create(
        self,
        *,
        user_id: str,
        email: str,
        full_name: str,
        role: Role,
        password_hash: str,
        must_change_password: bool = False,
        created_at: datetime,
    ) -> User:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO users (
                    id, email, full_name, role, password_hash,
                    is_active, must_change_password, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    user_id,
                    email.strip().lower(),
                    full_name.strip(),
                    role.value,
                    password_hash,
                    int(must_change_password),
                    to_iso(created_at),
                ),
            )
            connection.commit()
        created = self.get_by_id(user_id)
        if created is None:  # pragma: no cover - defensa ante corrupcion
            raise sqlite3.IntegrityError("no se pudo recuperar el usuario creado")
        return created

    def get_by_id(self, user_id: str) -> User | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user_from_row(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
        return _user_from_row(row) if row else None

    def credentials(self, email: str) -> tuple[User, str] | None:
        """Devuelve el usuario y su hash de contrasena para autenticar."""
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
        if row is None:
            return None
        return _user_from_row(row), str(row["password_hash"])

    def list_all(self) -> list[User]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM users ORDER BY created_at ASC, email ASC"
            ).fetchall()
        return [_user_from_row(row) for row in rows]

    def mark_login(self, user_id: str, at: datetime) -> None:
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?", (to_iso(at), user_id)
            )
            connection.commit()

    def update(
        self,
        user_id: str,
        *,
        full_name: str | None = None,
        role: Role | None = None,
        is_active: bool | None = None,
        password_hash: str | None = None,
        must_change_password: bool | None = None,
    ) -> User | None:
        fields: dict[str, Any] = {}
        if full_name is not None:
            fields["full_name"] = full_name.strip()
        if role is not None:
            fields["role"] = role.value
        if is_active is not None:
            fields["is_active"] = int(is_active)
        if password_hash is not None:
            fields["password_hash"] = password_hash
        if must_change_password is not None:
            fields["must_change_password"] = int(must_change_password)
        if fields:
            assignments = ", ".join(f"{name} = ?" for name in fields)
            values = [*fields.values(), user_id]
            with self._database.connect() as connection:
                connection.execute(f"UPDATE users SET {assignments} WHERE id = ?", values)
                connection.commit()
        return self.get_by_id(user_id)

    # --------------------------------------------------------------- MFA
    def mfa_secret(self, user_id: str) -> str | None:
        """Secreto TOTP vigente (aunque aun no este confirmado)."""
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT mfa_secret FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return str(row["mfa_secret"]) if row and row["mfa_secret"] else None

    def set_mfa_secret(self, user_id: str, secret: str) -> None:
        """Guarda un secreto pendiente sin activar el segundo factor."""
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET mfa_secret = ?, mfa_enabled = 0 WHERE id = ?",
                (secret, user_id),
            )
            connection.commit()

    def set_mfa_enabled(self, user_id: str, enabled: bool) -> None:
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET mfa_enabled = ? WHERE id = ?",
                (int(enabled), user_id),
            )
            connection.commit()

    def disable_mfa(self, user_id: str) -> None:
        """Borra secreto, estado y codigos de recuperacion."""
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET mfa_secret = NULL, mfa_enabled = 0 WHERE id = ?",
                (user_id,),
            )
            connection.execute(
                "DELETE FROM mfa_recovery_codes WHERE user_id = ?",
                (user_id,),
            )
            connection.commit()

    def replace_recovery_codes(
        self,
        user_id: str,
        code_hashes: list[str],
        created_at: datetime,
    ) -> None:
        with self._database.connect() as connection:
            connection.execute(
                "DELETE FROM mfa_recovery_codes WHERE user_id = ?",
                (user_id,),
            )
            connection.executemany(
                """
                INSERT INTO mfa_recovery_codes (user_id, code_hash, created_at)
                VALUES (?, ?, ?)
                """,
                [(user_id, code_hash, to_iso(created_at)) for code_hash in code_hashes],
            )
            connection.commit()

    def consume_recovery_code(self, user_id: str, code_hash: str, at: datetime) -> bool:
        """Marca un codigo como usado; devuelve si era valido y estaba libre."""
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE mfa_recovery_codes
                   SET used_at = ?
                 WHERE user_id = ? AND code_hash = ? AND used_at IS NULL
                """,
                (to_iso(at), user_id, code_hash),
            )
            connection.commit()
            return bool(cursor.rowcount)


def _user_from_row(row: sqlite3.Row) -> User:
    return User(
        id=str(row["id"]),
        email=str(row["email"]),
        full_name=str(row["full_name"]),
        role=Role(str(row["role"])),
        is_active=bool(row["is_active"]),
        created_at=parse_iso(row["created_at"]) or datetime.min,
        last_login_at=parse_iso(row["last_login_at"]),
        must_change_password=bool(row["must_change_password"]),
        mfa_enabled=bool(row["mfa_enabled"]),
    )
