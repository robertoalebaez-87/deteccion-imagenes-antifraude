-- Nuevo estado `audit` para enviar un caso a revisión del auditor.
--
-- SQLite no permite alterar un CHECK, así que se reconstruye la tabla `cases`
-- conservando filas e índices. Las claves foráneas se desactivan durante el
-- intercambio para no disparar el borrado en cascada de `case_notes`.
PRAGMA foreign_keys = OFF;

CREATE TABLE cases_audit_migration (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'pending', 'in_review', 'audit', 'escalated', 'confirmed_fraud', 'discarded'
        )
    ),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),
    result TEXT NOT NULL CHECK (result IN ('real', 'fake')),
    score REAL NOT NULL,
    threshold REAL NOT NULL,
    image_hash TEXT NOT NULL,
    image_filename TEXT NOT NULL,
    image_format TEXT NOT NULL,
    image_size_bytes INTEGER NOT NULL,
    image_width INTEGER NOT NULL,
    image_height INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    source TEXT NOT NULL,
    low_confidence INTEGER NOT NULL DEFAULT 0,
    recommendation TEXT NOT NULL,
    audit_line INTEGER NOT NULL,
    retention_days INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_by_name TEXT NOT NULL,
    assigned_to TEXT,
    assigned_to_name TEXT,
    latency_ms REAL,
    resolution TEXT,
    closed_at TEXT,
    closed_by TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    detections_json TEXT NOT NULL DEFAULT '{}',
    explanation_json TEXT NOT NULL DEFAULT '{}',
    original_path TEXT,
    heatmap_path TEXT
);

INSERT INTO cases_audit_migration SELECT * FROM cases;

DROP TABLE cases;

ALTER TABLE cases_audit_migration RENAME TO cases;

CREATE INDEX IF NOT EXISTS idx_cases_created_at ON cases (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_status ON cases (status);
CREATE INDEX IF NOT EXISTS idx_cases_risk ON cases (risk_level);
CREATE INDEX IF NOT EXISTS idx_cases_result ON cases (result);
CREATE INDEX IF NOT EXISTS idx_cases_assigned ON cases (assigned_to);
CREATE INDEX IF NOT EXISTS idx_cases_image_hash ON cases (image_hash);
CREATE INDEX IF NOT EXISTS idx_cases_score ON cases (score);

PRAGMA foreign_keys = ON;
