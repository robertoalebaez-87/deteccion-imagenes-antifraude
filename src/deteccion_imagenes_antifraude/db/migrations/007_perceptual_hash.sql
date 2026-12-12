-- Migracion 007: huella perceptual (pHash) para similitud visual.
--
-- `perceptual_hash` guarda 64 bits en hexadecimal (16 caracteres). A diferencia
-- del SHA-256 (identidad exacta del contenido), el pHash resiste recortes,
-- reescalados, recompresion y variaciones menores, y permite correlacionar
-- evidencias visualmente parecidas.
--
-- El indice B-tree acelera la igualdad exacta de huellas; la busqueda por
-- similitud (distancia de Hamming) se calcula en memoria sobre las huellas
-- candidatas en una sola consulta.
ALTER TABLE cases ADD COLUMN perceptual_hash TEXT;

CREATE INDEX IF NOT EXISTS idx_cases_perceptual_hash ON cases (perceptual_hash);
