-- Migracion 016: lotes de analisis asincronos.
--
-- El lote se procesa en segundo plano para no mantener la peticion HTTP abierta
-- durante veinte inferencias. Cada archivo tiene su fila con resultado o error.
CREATE TABLE IF NOT EXISTS analysis_jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    total INTEGER NOT NULL,
    processed INTEGER NOT NULL DEFAULT 0,
    succeeded INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    work_dir TEXT NOT NULL DEFAULT '',
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analysis_jobs_status
    ON analysis_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_creator
    ON analysis_jobs (created_by, created_at);

CREATE TABLE IF NOT EXISTS analysis_job_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES analysis_jobs (id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'ok', 'error')),
    result_json TEXT,
    error TEXT,
    code INTEGER,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analysis_job_items_job
    ON analysis_job_items (job_id, id);
