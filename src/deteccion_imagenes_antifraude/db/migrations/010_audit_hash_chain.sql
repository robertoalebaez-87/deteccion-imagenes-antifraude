-- Migracion 010: cadena de hashes del historial auditable.
--
-- Cada evento nuevo encadena el hash del evento anterior, de modo que alterar
-- o borrar una fila rompe la verificacion. Las filas previas a esta migracion
-- quedan con NULL y no forman parte de la cadena verificable.
ALTER TABLE audit_events ADD COLUMN prev_hash TEXT;
ALTER TABLE audit_events ADD COLUMN event_hash TEXT;

CREATE INDEX IF NOT EXISTS idx_audit_event_hash ON audit_events (event_hash);
