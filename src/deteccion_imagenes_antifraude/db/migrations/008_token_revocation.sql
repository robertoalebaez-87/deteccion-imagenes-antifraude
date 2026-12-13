-- Migracion 008: revocacion de sesiones JWT.
--
-- Los JWT son stateless: cerrar sesion solo borraba la cookie y un token
-- copiado seguia vigente hasta su expiracion. Esta tabla permite revocar por
-- `jti` y se purga cuando el token ya expiro de todos modos.
CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires
    ON revoked_tokens (expires_at);
