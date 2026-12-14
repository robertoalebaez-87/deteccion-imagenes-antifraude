-- Migracion 014: vinculacion explicita entre casos.
--
-- Complementa la similitud por pHash: el analista decide que dos casos
-- pertenecen a la misma investigacion y deja el motivo auditado.
CREATE TABLE IF NOT EXISTS case_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases (id) ON DELETE CASCADE,
    linked_case_id TEXT NOT NULL REFERENCES cases (id) ON DELETE CASCADE,
    reason TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_by_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (case_id <> linked_case_id),
    UNIQUE (case_id, linked_case_id)
);

CREATE INDEX IF NOT EXISTS idx_case_links_case ON case_links (case_id);
CREATE INDEX IF NOT EXISTS idx_case_links_linked ON case_links (linked_case_id);
