-- Migracion 005: procedencia de la evidencia y trazabilidad SHA-256.
--
-- `image_hash` (SHA-256 del contenido) ya existia con su indice. Se agrega:
--   * evidence_source: 'local' (archivo cargado) o 'url' (descarga externa);
--   * source_url: URL original de descarga (NULL para archivo local);
--   * downloaded_at: fecha y hora de la descarga (NULL para archivo local).
-- El indice por `source_url` prepara la busqueda futura por origen.
ALTER TABLE cases
    ADD COLUMN evidence_source TEXT NOT NULL DEFAULT 'local'
    CHECK (evidence_source IN ('local', 'url'));

ALTER TABLE cases ADD COLUMN source_url TEXT;

ALTER TABLE cases ADD COLUMN downloaded_at TEXT;

CREATE INDEX IF NOT EXISTS idx_cases_source_url ON cases (source_url);
