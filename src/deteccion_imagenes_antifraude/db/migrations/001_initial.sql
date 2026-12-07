CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'supervisor', 'analyst', 'auditor')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'in_review', 'escalated', 'confirmed_fraud', 'discarded')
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

CREATE INDEX IF NOT EXISTS idx_cases_created_at ON cases (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_status ON cases (status);
CREATE INDEX IF NOT EXISTS idx_cases_risk ON cases (risk_level);
CREATE INDEX IF NOT EXISTS idx_cases_result ON cases (result);
CREATE INDEX IF NOT EXISTS idx_cases_assigned ON cases (assigned_to);
CREATE INDEX IF NOT EXISTS idx_cases_image_hash ON cases (image_hash);
CREATE INDEX IF NOT EXISTS idx_cases_score ON cases (score);

CREATE TABLE IF NOT EXISTS case_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases (id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    author_name TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes (case_id, created_at);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    action_label TEXT NOT NULL,
    actor TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    case_id TEXT,
    result TEXT NOT NULL,
    description TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_events (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_case ON audit_events (case_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_events (action);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_events (actor);
