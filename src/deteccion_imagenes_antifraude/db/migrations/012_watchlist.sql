-- Migracion 012: listas de vigilancia y coincidencias.
--
-- Una entrada activa puede ser un SHA-256, un pHash, un dominio o un correo.
-- Cada caso guarda como maximo una coincidencia por entrada, de modo que la
-- evidencia queda enlazada sin duplicar filas al reanalizar.
CREATE TABLE IF NOT EXISTS watchlist_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('hash', 'phash', 'domain', 'email')),
    value TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (entry_type, value)
);

CREATE INDEX IF NOT EXISTS idx_watchlist_active
    ON watchlist_entries (active, entry_type);

CREATE TABLE IF NOT EXISTS watchlist_hits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES watchlist_entries (id) ON DELETE CASCADE,
    case_id TEXT NOT NULL REFERENCES cases (id) ON DELETE CASCADE,
    matched_value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (entry_id, case_id)
);

CREATE INDEX IF NOT EXISTS idx_watchlist_hits_case
    ON watchlist_hits (case_id);
