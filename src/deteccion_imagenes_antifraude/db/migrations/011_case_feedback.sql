-- Migracion 011: retroalimentacion del analista sobre el modelo.
--
-- Guarda el acuerdo/desacuerdo, la clasificacion final humana y el motivo.
-- Es una tabla aparte para no alterar la inmutabilidad del registro del caso.
CREATE TABLE IF NOT EXISTS case_feedback (
    case_id TEXT PRIMARY KEY REFERENCES cases (id) ON DELETE CASCADE,
    agreement TEXT NOT NULL CHECK (agreement IN ('agree', 'disagree', 'unsure')),
    final_label TEXT CHECK (
        final_label IS NULL OR final_label IN ('real', 'fake', 'inconclusive')
    ),
    reason TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_by_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_case_feedback_agreement
    ON case_feedback (agreement);
