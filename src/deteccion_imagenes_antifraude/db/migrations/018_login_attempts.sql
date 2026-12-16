-- Migracion 018: intentos de acceso persistentes.
--
-- El bloqueo por fuerza bruta vivia en memoria del proceso: se reiniciaba con
-- el servicio y se multiplicaba por worker. Persistirlo en SQLite mantiene la
-- ventana deslizante entre reinicios y procesos. La clave agrupa correo e IP
-- para no bloquear a todos los usuarios de una misma red.
CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_key TEXT NOT NULL,
    attempted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_login_attempts_key_time
    ON login_attempts (attempt_key, attempted_at);
