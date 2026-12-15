# Arquitectura de la plataforma antifraude

> Documento de referencia de la evolución del MVP al producto operativo.
> La fuente única de verdad sigue siendo [`CONSTITUTION.md`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CONSTITUTION.md).

## 1. Objetivo

Convertir el scoring Real/Fake en una plataforma de revisión antifraude que:

- registre cada análisis como un **caso auditable**;
- permita **revisión humana** con estados, responsables y decisiones motivadas;
- explique el resultado sin inventar evidencia;
- entregue reportes PDF y los envíe por correo;
- separe responsabilidades por rol;
- exponga una API REST documentada y una interfaz web moderna.

El veredicto automático no existe: el score **prioriza** el trabajo humano.

## 2. Capas

```text
api/            FastAPI: routers, DTOs, dependencias, errores HTTP
services/       Casos de uso y reglas de negocio
repositories/   Acceso a SQLite (SQL explícito)
domain/         Entidades, enums, permisos, errores, detectores (sin I/O)
infrastructure/ Almacenamiento de evidencia y correo SMTP
db/             Conexión, migraciones y esquema versionado
web/            SPA vanilla (HTML/CSS/JS)
container.py    Raíz de composición (inyección manual)
settings.py     Configuración de plataforma
```

Reglas de dependencia:

- `api → services → repositories/domain`.
- `services → infrastructure`.
- `domain` no importa FastAPI, SQLite ni servicios.
- Solo `container.py` construye implementaciones concretas.

## 3. Flujo de un análisis

1. El cliente autenticado envía una imagen a `POST /api/analyze` (JPEG/PNG/WebP) e
   indica el **responsable obligatorio** en el campo `assigned_to`. La evidencia
   llega como archivo (`image`) **o** como URL http(s) (`imagen_url`), nunca ambas.
2. `AnalysisService` valida tipo, tamaño y extensión; rechaza contenido incoherente.
   Para URLs, `UrlImageFetcher` descarga previamente el recurso con defensa SSRF.
3. Se evalúa con el modelo (`evaluate_and_audit`) o con un evaluador inyectado.
4. Se analizan metadatos EXIF/PNG, forense digital (ELA + ruido) y detectores.
5. Se construye la explicación con las señales disponibles.
6. Se guarda la evidencia en `.deteccion/cases/{case_id}/` (original, mapa de calor).
7. Se crea el caso con ID determinista `C-YYYYMMDD-HASH-AUDIT`, ya asignado y en
   `in_review`; se auditan `case.created` y `case.assigned`.
8. La respuesta incluye caso, registro, prioridad, explicación, metadatos y detecciones.

Estados del caso (clasificación humana y validación final):

```text
pending → in_review                        (asignación obligatoria del responsable)
in_review → escalated | closed             (analista: escala con nota o clasifica y cierra)
escalated → closed                         (supervisor: clasifica y cierra)
returned → escalated | closed              (nueva revisión tras rechazo del auditor)
closed → definitive | returned             (auditor: confirma o rechaza el cierre)
definitive → in_review                     (reapertura, solo administración)
```

Reglas:

- La **asignación de responsable es obligatoria** al crear el caso; un caso sin
  responsable no puede operarse. Soporte TI solo asigna a analistas; ni auditores
  ni soporte pueden ser responsables.
- La **clasificación humana (Real/Fake)** es obligatoria al cerrar y queda en el
  caso (`decision`, `decision_by`, `decision_at`) separada del resultado del
  modelo. Analista, supervisor y administrador pueden clasificar.
- El cierre exige clasificación y observaciones (mínimo 8 caracteres). **Todo
  cierre queda pendiente de validación del auditor** (`closed`).
- El analista escala a supervisor con **nota obligatoria** (motivo, dudas y
  justificación), visible en `case_notes` además del evento auditable.
- El **auditor** confirma el cierre (`definitive`, "Cierre definitivo") o lo
  rechaza (`returned`) con motivo obligatorio; el caso vuelve a revisión.
- Administración puede clasificar, cerrar en cualquier nivel abierto y reabrir un
  cierre definitivo (`cases:reopen`), con motivo auditado (`case.reopened`).

### Ingesta por URL y trazabilidad

- `UrlImageFetcher` (`infrastructure/url_fetcher.py`) solo acepta `http`/`https`,
  rechaza credenciales en la URL y hosts locales, resuelve el dominio y bloquea
  cualquier destino no global (loopback, redes privadas, link-local, multicast,
  reservadas, `0.0.0.0`). Conecta a la IP validada conservando Host/SNI (evita DNS
  rebinding), revalida cada redirección (máx. 3) y aplica timeout y límite de
  tamaño (`DETECCION_URL_FETCH_TIMEOUT_SECONDS` y `DETECCION_MAX_UPLOAD_BYTES`).
- El contenido descargado se valida por MIME declarado y por el formato real
  (JPEG/PNG/WebP con Pillow), y luego sigue **el mismo flujo** que un archivo local.
- Cada caso guarda el SHA-256 del contenido (`image_hash`), el tipo de fuente
  (`evidence_source`: `local`/`url`), la URL original, la fecha de descarga, el
  nombre y el tamaño del archivo.
- Antes de evaluar, si el SHA-256 ya existe el alta se rechaza (`409`) con los
  datos del caso coincidente (número, fecha, responsable, resultado); solo se
  crea otro caso con `confirm_duplicate=true`.

## 4. Roles y permisos

| Rol | Nivel | Alcance |
|-----|-------|---------|
| Administrador | — | Todo: usuarios, configuración, casos, clasificación, cierre, reportes, auditoría y reapertura. |
| Soporte TI | — | Carga imágenes, crea casos, asigna solo a analistas y consulta su estado; no cierra ni valida. |
| Analista | 1 | Revisa el caso asignado, clasifica (Real/Fake), cierra o escala a supervisor con nota obligatoria. |
| Supervisor | 2 | Recibe la escalación, clasifica, cierra, comenta, ajusta prioridad y reasigna. |
| Auditor | 3 | Autoridad final: revisa los cierres y los confirma (cierre definitivo) o devuelve con motivo. |

La matriz vive en `domain/permissions.py`. La API aplica `require(permission)` y la UI
oculta acciones con la misma lista de permisos.

## 5. Persistencia

- SQLite mediante `sqlite3` (sin ORM).
- Migraciones SQL versionadas en `src/deteccion_imagenes_antifraude/db/migrations/`.
- Tablas principales: `users`, `cases`, `case_notes`, `audit_events`, `schema_migrations`.
- El historial es **append-only** desde la aplicación: no se exponen endpoints de edición
  ni borrado.
- La evidencia binaria no vive en la base: se guarda por caso y se sirve autenticada.
- `cases` identifica la evidencia con `image_hash` (SHA-256), `perceptual_hash`
  (pHash de similitud visual), `evidence_source`, `source_url` y `downloaded_at`,
  con índices por hash, pHash y URL de origen. `assigned_at` y `closed_at`
  alimentan el SLA.
- `case_notes` conserva `edited_at`/`edited_by`: la edición del texto no borra el
  rastro, y el historial auditable guarda el antes y el después.

Variables relevantes:

| Variable | Default |
|----------|---------|
| `DETECCION_DATABASE_PATH` | `.deteccion/antifraude.db` |
| `DETECCION_STORAGE_DIR` | `.deteccion/cases` |
| `DETECCION_SECRET_FILE` | `.deteccion/jwt.secret` |
| `DETECCION_JWT_SECRET` | generado si falta |
| `DETECCION_JWT_TTL_MINUTES` | `480` |
| `DETECCION_MAX_UPLOAD_BYTES` | `10485760` |
| `DETECCION_MAX_BATCH_FILES` | `20` |
| `DETECCION_COOKIE_SECURE` | `false` |

El umbral operativo se lee de `config/threshold.yaml` (fuente única) y cada caso lo
registra en su línea auditable. La analítica usa ese mismo valor, y
`/api/capabilities` publica el umbral activo, el del reporte congelado y si
coinciden; el arranque advierte cuando difieren. Las métricas congeladas se marcan
como **muestra insuficiente** con menos de 30 casos: la interfaz muestra la
advertencia en lugar de presentar porcentajes como desempeño medido.

## 6. API

Documentación interactiva:

- Swagger UI: `/api/docs`
- ReDoc: `/api/redoc`
- OpenAPI: `/api/openapi.json`

Rutas nuevas bajo `/api`:

| Método | Ruta | Propósito |
|--------|------|-----------|
| POST | `/auth/login` | Iniciar sesión (cookie HttpOnly o Bearer). |
| POST | `/auth/logout` | Cerrar sesión. |
| GET | `/auth/me` | Usuario y permisos efectivos. |
| POST | `/auth/password` | Cambiar contraseña propia. |
| POST | `/analyze` | Analizar una imagen (archivo o URL http(s)) y crear el caso con responsable obligatorio; 409 si el SHA-256 ya existe. |
| POST | `/analyze/url-preview` | Descargar una URL con las mismas validaciones y devolver la vista previa. |
| POST | `/analyze/batch` | Analizar un lote con responsable obligatorio y errores por archivo. |
| GET | `/cases` | Listar/filtrar/paginar casos (responsable `assigned_to`, alias `responsable`; hash `hash` exacto o parcial). |
| GET | `/cases/export` | Exportar CSV con los mismos filtros. |
| GET | `/cases/responsibles` | Responsables disponibles para el filtro de la bandeja. |
| GET | `/cases/{id}` | Detalle con evidencia e historial. |
| GET | `/cases/{id}/image` | Imagen original autenticada. |
| GET | `/cases/{id}/heatmap` | Mapa de calor autenticado. |
| GET | `/cases/{id}/similar` | Casos visualmente similares por pHash (umbral y límite configurables). |
| GET | `/cases/{id}/notes` | Observaciones. |
| POST | `/cases/{id}/notes` | Agregar observación. |
| PATCH | `/cases/{id}/notes/{note_id}` | Editar una observación propia (o cualquiera, administración). |
| POST | `/cases/{id}/status` | Transición: escalar, clasificar/cerrar o reabrir (motivo y clasificación auditables). |
| POST | `/cases/{id}/validate` | Validación final del auditor: confirma el cierre o lo devuelve con motivo. |
| POST | `/cases/{id}/risk` | Ajustar prioridad. |
| POST | `/cases/{id}/assign` | Asignar el responsable obligatorio (no se libera). |
| GET | `/cases/{id}/audit` | Historial del caso. |
| GET | `/cases/{id}/report` | PDF del caso. |
| POST | `/send-report` | Enviar PDF + evidencia por correo. |
| GET | `/dashboard` | KPIs, series, semáforo de SLA y rendimiento por responsable. |
| GET | `/analytics/overview` | KPIs, distribuciones, histograma de score y colas de atención del periodo. |
| GET | `/analytics/trends` | Series por día/semana/mes/trimestre, comparación, anomalías y pronóstico simple. |
| GET | `/analytics/risk` | Matriz de riesgo, colas de incertidumbre y reasignaciones. |
| GET | `/analytics/model` | Matriz de confusión contra la clasificación humana, calibración y desacuerdos. |
| GET | `/analytics/audit` | Actividad del historial inmutable, mapa horario y eventos recientes. |
| GET | `/analytics/export/{formato}` | Reporte ejecutivo en `pdf`, `xlsx` o `csv` con los filtros activos. |
| GET | `/audit` | Historial global filtrable. |
| GET | `/audit/actions` | Catálogo de acciones. |
| GET/POST | `/users` | Administración de usuarios. |
| PATCH | `/users/{id}` | Rol, estado o contraseña. |
| GET | `/users/assignable` | Candidatos a responsable. |
| GET | `/health` | Estado del servicio. |
| GET | `/capabilities` | Detectores, correo y catálogos. |

Endpoints heredados conservados: `/predict`, `/predict/batch`, `/metrics`, `/cases`,
`/notes`, `/report/pdf`, `/audit/export`. Ahora exigen sesión y permisos.

## 7. Explicabilidad

`explain.build_case_explanation` produce:

- `human_summary`: resumen legible del resultado.
- `factors`: score, margen frente al umbral, confianza, metadatos y forense.
- `signals`: hallazgos concretos con su fuente.
- `limitations`: límites del análisis (p. ej. detector no disponible).

La explicación **no** afirma texturas sintéticas, rostros alterados ni identidades si las
señales no lo respaldan. Los detectores no disponibles se muestran como `not_available`.

### Mapa de calor

`heatmap.colorize_saliency` convierte el mapa de activación en RGBA: normaliza contra el
percentil 99, realza las zonas tibias con gamma y aplica una paleta de paradas múltiples
(burdeos → ámbar → marfil) que deja transparente el ruido de fondo. La SPA muestra
la imagen original **limpia por defecto** y superpone el mapa con un control de
intensidad que arranca en 0 %, de modo que la foto no queda tapada; la leyenda y el
enlace al mapa completo quedan fuera de la imagen. El visor se usa tanto en el
resultado del análisis como en el detalle del caso. El módulo solo depende de
`numpy`, así que se prueba sin torch ni PIL.

El mapa se calcula con **Grad-CAM** sobre la última capa del encoder visual
(SigLIP ViT): se ponderan las activaciones por el gradiente medio de la clase
ganadora y se remuestrea la rejilla de parches a la resolución real. Si la
arquitectura no expone una capa compatible, se usa el gradiente de la entrada como
respaldo. El detalle del caso ofrece una **vista comparativa** (imagen original,
imagen procesada con el mapa al 100 % y mapa de calor puro) y, a partir del propio
mapa, un resumen de **regiones con mayor activación**, **concentración de atención**
y área activa. Son indicadores de priorización, no conclusiones forenses.

### Similitud visual, metadatos y reporte

- Además del SHA-256 (identidad exacta), cada caso guarda un **pHash de 64 bits**
  (`perceptual.py`, DCT 8×8 sobre 32×32 en grises). La similitud se estima con la
  distancia de Hamming y tolera recortes, reescalados, recompresión y variaciones
  menores. Una sola consulta trae las huellas candidatas y la comparación se hace
  en memoria (sin N+1). Es una señal de priorización: no prueba reutilización.
- Los metadatos EXIF alimentan el detalle con fecha de captura, resolución,
  dimensiones, cámara, dispositivo, lente y software. La pestaña de evidencia
  agrega **alertas forenses** (software de edición, EXIF ausente, inconsistencias y
  similitud elevada con otros casos) y la lista de **casos similares** con su
  porcentaje de coincidencia visual.
- El reporte PDF incluye identificación digital (SHA-256, pHash, fuente, URL y
  fecha de descarga), metadatos, historial, comentarios y **evidencias
  relacionadas**. Los casos existentes sin pHash pueden completarse con
  `uv run python scripts/backfill_phash.py`.

### Asistente de revisión (IA opcional)

- `GET /api/ai/capabilities` y `POST /api/ai/run` ejecutan las capacidades
  registradas en `services/ai_service.py` (contrato en `domain/ai.py`).
- Sin proveedor (`DETECCION_AI_PROVIDER=none`, por defecto) funcionan las
  capacidades deterministas: `explain_case` y `review_chat`, que responde con las
  señales registradas del caso y cita los campos que usó.
- Con `DETECCION_AI_PROVIDER=ollama` (`DETECCION_OLLAMA_URL`,
  `DETECCION_OLLAMA_MODEL`) se habilita `draft_note`, que redacta una observación
  editable a partir del contexto del caso. Nunca se guarda sola: el analista la
  revisa y decide.
- La SPA incluye un panel contextual que sigue el caso abierto y muestra las
  citas; el historial de conversación vive en la sesión del navegador.

### Búsqueda semántica local (RAG)

- `GET /api/ai/search?q=...` recupera casos por significado y
  `POST /api/ai/index` reindexa de forma incremental (`analysis:run`).
- Los vectores se guardan en SQLite (`case_embeddings`, migración 017) como
  float32 y la similitud se calcula con coseno en memoria: sin servidor
  vectorial ni extensiones nativas.
- Los embeddings son opcionales: `DETECCION_EMBEDDING_PROVIDER=ollama` con
  `DETECCION_OLLAMA_EMBEDDING_MODEL`. Sin proveedor, la API y la UI declaran la
  búsqueda como no disponible en lugar de simularla.
- El documento indexado solo contiene campos ya registrados del caso (score,
  estado, resultado, explicación, señales, software y herramientas
  generativas); el hash del documento evita reindexar lo que no cambió.
- La vista de Explorador ofrece la consulta y la indexación; los resultados
  abren el detalle del caso.

## 8. Detectores

Contrato en `domain/detection.py`:

```python
class Detector(Protocol):
    key: str
    label: str

    def detect(self, context: DetectionContext) -> DetectionSignal: ...
```

Registro por defecto (`services/detectors.py`):

| Detector | Estado | Nota |
|----------|--------|------|
| `ai_generated` | Disponible | Clasificación global del modelo. |
| `deepfake` | Disponible | Indicio global; no verifica identidad. |
| `face_swap` | No disponible | Requiere modelo especializado. |
| `digital_manipulation` | Disponible | ELA, ruido y coherencia de compresión. |
| `suspicious_alteration` | Disponible | Agregado metadatos + forense. |

Para conectar un modelo nuevo: implementar `Detector`, registrarlo en
`build_default_registry` y declarar `available`/`description`. No hace falta tocar la API,
el esquema ni la UI.

## 9. Seguridad

- Contraseñas con `scrypt` y salt por usuario.
- Política mínima: 10 caracteres, al menos una letra y un número.
- Sesión JWT HS256 en cookie `HttpOnly`, `SameSite=Lax`; `Secure` configurable.
- Bloqueo temporal tras intentos fallidos de login.
- Rate limiting en memoria por correo/IP.
- Toda acción sensible exige permiso y registra actor, IP y user-agent.
- La cuenta inicial `admin@antifraude.local` se crea con `must_change_password=true`.
- Ingesta: límite de bytes, validación de formato real con Pillow y **tope de 40 MP**
  antes de inferir para evitar bombas de descompresión.
- Evidencia servida con `Cache-Control: private, no-store`; el secreto JWT y el
  registro `audit.jsonl` se crean con permisos `0600` (POSIX).
- Webhooks salientes con la misma guardia de red que la ingesta
  (`infrastructure/net_guard.py`): solo `http(s)`, sin credenciales, sin hosts
  locales ni direcciones no públicas; cada entrega resuelve el dominio, exige
  que todas sus direcciones sean globales y fija la conexión a la IP validada,
  sin seguir redirecciones.
- CORS rechaza `*` y exige esquemas `http(s)://` cuando se configura.
- En producción: `DETECCION_COOKIE_SECURE=true`, secreto explícito y HTTPS.
- Informe completo y riesgos residuales: [`docs/seguridad/2026-12-08-auditoria.md`](./seguridad/2026-12-08-auditoria.md).

Cabeceras HTTP añadidas por `api/security_headers.py`:

| Cabecera | Valor | Alcance |
|----------|-------|---------|
| `Content-Security-Policy` | `default-src 'self'` + `frame-ancestors 'none'` + `object-src 'none'` | Documento `/` (no en Swagger/ReDoc) |
| `X-Frame-Options` | `DENY` | Todas las respuestas |
| `X-Content-Type-Options` | `nosniff` | Todas las respuestas |
| `Referrer-Policy` | `no-referrer` | Todas las respuestas |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | Todas las respuestas |
| `Cache-Control` | `no-store` | `/api/*`, `/predict`, `/metrics` sin caché propia |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` | Solo con `DETECCION_COOKIE_SECURE=true` |

La CSP permite `blob:` y `data:` en imágenes (vista previa y mapas de calor) e
`'unsafe-inline'` solo en estilos, porque la SPA usa atributos `style`. La API
publica `max_upload_bytes` y `max_batch_files` en `/api/capabilities` para que la
interfaz valide con el mismo límite que el servidor.

## 10. Interfaz

SPA vanilla sin build step:

- `web/index.html`: login y shell.
- `web/styles.css`: sistema visual editorial (papel cálido, tinta, burdeos).
- `web/js/app.js`: router por hash, sesión, navegación por rol.
- `web/js/api.js`: cliente HTTP y descargas.
- `web/js/charts.js`: línea, dona, barras y medidor SVG.
- `web/js/bi.js`: carga diferida de ECharts/ApexCharts/Plotly, filtros globales, exportaciones, pantalla completa y vistas guardadas.
- `web/js/components.js`: badges, toasts, modales, utilidades.
- `web/js/views/`: tablero, análisis, casos, auditoría, equipo, sistema, inteligencia, analítica y explorador.

Vistas principales:

1. **Tablero:** KPIs, actividad, semáforo de riesgo, distribución de score, recientes.
2. **Analizar:** drag & drop, vista previa, medidor y acciones sobre el caso creado.
3. **Casos:** filtros, paginación, detalle con pestañas (resumen, explicación, detectores,
   metadatos, observaciones, historial) y acciones por permiso.
4. **Auditoría:** historial global filtrable con enlaces a casos.
5. **Equipo:** alta y edición de usuarios (solo administración).
6. **Sistema:** salud, SMTP, roles, detectores y enlaces a Swagger/ReDoc.
7. **Inteligencia (BI):** Resumen, Operación, Riesgo, Auditoría, Analítica IA, Casos
   (explorador) y Tendencias; filtros globales persistentes, tema claro/oscuro,
   drill-through al detalle, exportación PNG, reportes PDF/Excel/CSV y vistas guardadas
   en el navegador.

## 11. Despliegue

```bash
uv sync
make serve            # http://127.0.0.1:8000
make serve PORT=8080
```

El proceso aplica migraciones y crea el administrador inicial al arrancar. Los datos
quedan en `.deteccion/`, ignorado por Git.

## 12. Pruebas

- `tests/test_platform.py`: login, permisos por rol, transiciones, cierre con motivo,
  auditoría, tablero, reporte PDF, exportación y compatibilidad heredada.
- `tests/test_ui_e2e.py`: QA de la SPA con Chromium/Playwright. Recorre todas las
  vistas, analiza una imagen con responsable obligatorio, abre el detalle, agrega
  observaciones, cambia la prioridad, escala por los tres niveles, descarga el PDF,
  filtra casos, exporta el CSV, crea un usuario, valida el cierre por el auditor y el
  menú responsive. Cada prueba falla si el navegador registra errores de JavaScript,
  consola o respuestas 4xx/5xx.
- `tests/test_http_hardening.py`: cabeceras de seguridad, HSTS condicional, caché
  `no-store` de la API, banderas de la cookie de sesión, límites de ingesta,
  rate limit de acceso y cabeceras de la evidencia.
- `docs/qa/evaluacion-forense.md`: informe de la auditoría de QA con hallazgos,
  correcciones y riesgos residuales.
- El evaluador se inyecta con `Container.build(..., evaluator=...)`, de modo que las
  pruebas no dependen de torch ni del artefacto entrenado.
- `make check` ejecuta Ruff + formato + pytest.
- `make test-e2e` ejecuta solo la suite de navegador. Requiere
  `uv run playwright install chromium`; si no hay navegador, las pruebas se omiten.
- La CI (`.github/workflows/ci.yml`) separa la verificación en dos jobs: `quality`
  (pre-commit, Ruff y pytest sin E2E) y `e2e` (instala Chromium con caché y ejecuta
  `uv run pytest -m e2e`). Ambos deben pasar antes de fusionar a `main`.

## 13. Contrato versionado `/api/v1`

La API v1 expone un contrato delgado y tipado, pensado para consumidores
externos, sin reemplazar el contrato rico de la plataforma:

- `GET /api/v1/health` → `SaludResponse` (`status`, `version`, `time`).
- `POST /api/v1/predict` → `PrediccionResponse` (`etiqueta`, `probabilidad` en
  `[0, 1]`, `modelo`). Reutiliza el flujo auditable: crea caso y registro, igual
  que `/api/analyze`, pero responde solo lo esencial.

Regla de contrato: si cambia la forma de estos DTOs, se incrementa la versión
(`__version__`) o se abre una nueva versión de ruta; el prefijo `/api` se mantiene
para compatibilidad.

```mermaid
flowchart LR
  SPA["SPA vanilla<br/>web/"] -->|HTTP/JSON| API["FastAPI<br/>/api + /api/v1"]
  API -->|HTTPS| MAAS["MaaS remoto<br/>modelo Real/Fake"]
  API --> DB[("SQLite<br/>casos, auditoria, evidencia")]
```

Ejecución local:

```bash
make serve   # API en http://127.0.0.1:8000
```
