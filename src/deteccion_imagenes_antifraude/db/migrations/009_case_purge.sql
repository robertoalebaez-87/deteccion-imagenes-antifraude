-- Migracion 009: purga de evidencias por retencion.
--
-- `retention_days` se guardaba por caso, pero nada lo aplicaba. `purged_at`
-- marca que la imagen original y el heatmap ya se eliminaron; la fila del caso
-- y su historial se conservan para auditoria.
ALTER TABLE cases ADD COLUMN purged_at TEXT;

CREATE INDEX IF NOT EXISTS idx_cases_purged ON cases (purged_at);
