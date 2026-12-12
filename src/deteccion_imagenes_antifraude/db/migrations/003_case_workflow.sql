-- Migracion 003: flujo de clasificacion humana y validacion final del auditor.
--
-- Reconstruye `cases` para:
--   * ampliar el CHECK de estado al flujo vigente:
--     pending, in_review, escalated, closed, definitive, returned;
--   * guardar la clasificacion humana (decision Real/Fake) con su autor;
--   * guardar el rol de quien cerro y el resultado de la validacion del auditor.
--
-- Mapeo de estados heredados:
--   audit           -> in_review  (el flujo nuevo exige clasificacion antes de validar)
--   confirmed_fraud -> definitive (cierre validado por el auditor, decision Fake)
--   discarded       -> definitive (cierre validado por el auditor, decision Real)
--
-- SQLite no permite alterar un CHECK, asi que se reconstruye la tabla
-- conservando filas e indices. Las claves foraneas se desactivan durante el
-- intercambio para no disparar el borrado en cascada de `case_notes`.
PRAGMA foreign_keys = OFF;

CREATE TABLE cases_workflow_migration (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'in_review', 'escalated', 'closed', 'definitive', 'returned')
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
    heatmap_path TEXT,
    closed_by_role TEXT,
    decision TEXT CHECK (decision IS NULL OR decision IN ('real', 'fake')),
    decision_by TEXT,
    decision_by_name TEXT,
    decision_at TEXT,
    audit_validation TEXT CHECK (
        audit_validation IS NULL
        OR audit_validation IN ('pending', 'confirmed', 'rejected')
    ),
    audit_validated_by TEXT,
    audit_validated_by_name TEXT,
    audit_validated_at TEXT,
    audit_validation_note TEXT
);

INSERT INTO cases_workflow_migration (
    id, created_at, updated_at, status, risk_level, result, score, threshold,
    image_hash, image_filename, image_format, image_size_bytes, image_width,
    image_height, model_version, source, low_confidence, recommendation,
    audit_line, retention_days, created_by, created_by_name, assigned_to,
    assigned_to_name, latency_ms, resolution, closed_at, closed_by,
    metadata_json, detections_json, explanation_json, original_path, heatmap_path,
    closed_by_role, decision, decision_by, decision_by_name, decision_at,
    audit_validation, audit_validated_by, audit_validated_by_name,
    audit_validated_at, audit_validation_note
)
SELECT
    id, created_at, updated_at,
    CASE status
        WHEN 'audit' THEN 'in_review'
        WHEN 'confirmed_fraud' THEN 'definitive'
        WHEN 'discarded' THEN 'definitive'
        ELSE status
    END,
    risk_level, result, score, threshold,
    image_hash, image_filename, image_format, image_size_bytes, image_width,
    image_height, model_version, source, low_confidence, recommendation,
    audit_line, retention_days, created_by, created_by_name, assigned_to,
    assigned_to_name, latency_ms,
    CASE WHEN status = 'audit' THEN NULL ELSE resolution END,
    CASE WHEN status = 'audit' THEN NULL ELSE closed_at END,
    CASE WHEN status = 'audit' THEN NULL ELSE closed_by END,
    metadata_json, detections_json, explanation_json, original_path, heatmap_path,
    CASE WHEN status IN ('confirmed_fraud', 'discarded')
        THEN COALESCE((SELECT role FROM users WHERE users.email = cases.closed_by), 'auditor')
        ELSE NULL
    END,
    CASE status
        WHEN 'confirmed_fraud' THEN 'fake'
        WHEN 'discarded' THEN 'real'
        ELSE NULL
    END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded') THEN closed_by ELSE NULL END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded')
        THEN COALESCE(
            (SELECT full_name FROM users WHERE users.email = cases.closed_by),
            closed_by
        )
        ELSE NULL
    END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded') THEN closed_at ELSE NULL END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded') THEN 'confirmed' ELSE NULL END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded') THEN closed_by ELSE NULL END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded')
        THEN COALESCE(
            (SELECT full_name FROM users WHERE users.email = cases.closed_by),
            closed_by
        )
        ELSE NULL
    END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded') THEN closed_at ELSE NULL END,
    CASE WHEN status IN ('confirmed_fraud', 'discarded')
        THEN 'Validacion heredada: cierre emitido por auditoria en el flujo anterior.'
        ELSE NULL
    END
FROM cases;

DROP TABLE cases;

ALTER TABLE cases_workflow_migration RENAME TO cases;

CREATE INDEX IF NOT EXISTS idx_cases_created_at ON cases (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_status ON cases (status);
CREATE INDEX IF NOT EXISTS idx_cases_risk ON cases (risk_level);
CREATE INDEX IF NOT EXISTS idx_cases_result ON cases (result);
CREATE INDEX IF NOT EXISTS idx_cases_assigned ON cases (assigned_to);
CREATE INDEX IF NOT EXISTS idx_cases_image_hash ON cases (image_hash);
CREATE INDEX IF NOT EXISTS idx_cases_score ON cases (score);
CREATE INDEX IF NOT EXISTS idx_cases_validation ON cases (audit_validation);

PRAGMA foreign_keys = ON;
