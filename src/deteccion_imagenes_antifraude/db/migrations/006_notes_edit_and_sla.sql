-- Migracion 006: edicion de comentarios y tiempos para el SLA.
--
-- * case_notes.edited_at / edited_by: una observacion editada conserva su
--   version vigente y el rastro de la edicion (el historial auditable guarda
--   el antes y el despues).
-- * cases.assigned_at: momento de la primera asignacion del responsable.
--   Permite medir el tiempo de asignacion y de revision del SLA.
--
-- Para los casos existentes se reconstruye assigned_at desde el primer evento
-- 'case.assigned' del historial; si no existe, se usa la fecha de creacion.
ALTER TABLE case_notes ADD COLUMN edited_at TEXT;
ALTER TABLE case_notes ADD COLUMN edited_by TEXT;

ALTER TABLE cases ADD COLUMN assigned_at TEXT;

UPDATE cases
   SET assigned_at = COALESCE(
       (SELECT MIN(event.created_at)
          FROM audit_events AS event
         WHERE event.case_id = cases.id
           AND event.action = 'case.assigned'),
       created_at
   )
 WHERE assigned_to IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_cases_assigned_at ON cases (assigned_at);
