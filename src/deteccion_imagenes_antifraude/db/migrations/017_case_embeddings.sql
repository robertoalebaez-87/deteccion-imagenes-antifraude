-- Migracion 017: embeddings locales para busqueda semantica y RAG.
--
-- Cada fila guarda el vector normalizado de un caso y el hash del texto que lo
-- origino, de modo que reindexar solo recalcule documentos que cambiaron. El
-- vector se almacena como BLOB float32 y la similitud se calcula en memoria
-- (coseno) sobre el conjunto local: no requiere extensiones nativas ni un
-- servidor vectorial aparte.
CREATE TABLE IF NOT EXISTS case_embeddings (
    case_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector BLOB NOT NULL,
    text_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_case_embeddings_model ON case_embeddings (provider, model);
