-- Migracion 004: nuevo rol Soporte TI.
--
-- El CHECK de `users.role` solo admitia los cuatro roles originales. SQLite no
-- permite alterar un CHECK, asi que se reconstruye la tabla conservando filas.
PRAGMA foreign_keys = OFF;

CREATE TABLE users_support_migration (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (
        role IN ('admin', 'support', 'supervisor', 'analyst', 'auditor')
    ),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

INSERT INTO users_support_migration (
    id, email, full_name, role, password_hash,
    is_active, must_change_password, created_at, last_login_at
)
SELECT
    id, email, full_name, role, password_hash,
    is_active, must_change_password, created_at, last_login_at
FROM users;

DROP TABLE users;

ALTER TABLE users_support_migration RENAME TO users;

PRAGMA foreign_keys = ON;
