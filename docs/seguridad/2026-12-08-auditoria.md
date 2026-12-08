# Auditoría de seguridad · 2026-12-08

**Alcance:** perímetro HTTP, sesión, autorización, ingesta de evidencia, persistencia,
reportes y configuración del despliegue.
**Método:** revisión estática dirigida + verificación dinámica local con `TestClient`
sobre una base y un almacenamiento temporales. No se probó contra producción.
**Norma de referencia:** OWASP ASVS 4.0 (nivel 1) y OWASP Top 10 2021.

## Resumen

| Severidad | Abiertos | Corregidos | Aceptados |
|---|---|---|---|
| Crítica | 0 | 0 | 0 |
| Alta | 0 | 0 | 0 |
| Media | 2 | 1 | 1 |
| Baja | 0 | 3 | 5 |

No se encontraron vulnerabilidades críticas ni altas con el alcance actual
(instancia única, red local, un solo inquilino). Los riesgos relevantes son de
**disponibilidad** (bombas de descompresión, límite de intentos), **ventana de
sesión** (JWT sin revocación) y **endurecimiento del despliegue** (TLS, permisos
de archivos, CORS).

## Superficie revisada

| Área | Archivos |
|---|---|
| Sesión y contraseñas | `infrastructure/security.py`, `services/auth_service.py`, `api/routers/auth.py` |
| Autorización | `domain/permissions.py`, `api/deps.py`, `services/case_service.py` |
| Ingesta | `api/uploads.py`, `services/analysis_service.py`, `audit.py`, `infrastructure/storage.py` |
| Cabeceras y CORS | `api/security_headers.py`, `api/app.py`, `settings.py` |
| Reportes y correo | `services/report_service.py`, `infrastructure/mailer.py`, `report.py` |
| Persistencia | `db/database.py`, `db/migrations/*.sql`, `repositories/*.py` |
| Interfaz | `web/js/**`, `web/index.html`, `web/styles.css` |

Rutas públicas verificadas: `/`, `/health`, `/api/health`, `/api/auth/login`,
`/api/docs`, `/api/redoc`, `/api/openapi.json`. El resto exige sesión; las rutas
de escritura exigen además un permiso atómico.

## Hallazgos

### SEC-01 · Documentación interactiva y OpenAPI sin autenticación · Baja · Aceptado

- **Dónde:** `api/app.py` (`docs_url`, `redoc_url`, `openapi_url`).
- **Evidencia:** `GET /api/docs` → `200`, `GET /api/openapi.json` → `200` sin cookie.
- **Impacto:** revela rutas, parámetros, roles y códigos de error. No expone datos
  ni permite escribir; facilita el reconocimiento a un atacante.
- **Remediación:** desactivar Swagger/ReDoc en el despliegue expuesto
  (`docs_url=None`, `redoc_url=None`) o protegerlos con sesión. Para el piloto
  local se mantienen por utilidad operativa.
- **Estado:** aceptado con condición: no exponer la instancia fuera de la red
  local sin desactivar la documentación.

### SEC-02 · Bomba de descompresión por píxeles · Media · Corregido

- **Dónde:** `services/analysis_service.py::_validate`.
- **Evidencia:** un PNG de ~70 bytes con cabecera `10000×9000` (90 MP) se abría
  con `DecompressionBombWarning` (Pillow solo advierte entre 89 y 178 MP). El
  límite de 10 MB no acota la expansión en memoria: la conversión a RGB y el
  análisis forense con `numpy.float32` pueden consumir cientos de MB.
- **Impacto:** agotamiento de memoria/CPU con una subida pequeña (DoS por usuario
  autenticado con `analysis:run`).
- **Remediación aplicada:** tope explícito de **40 MP** antes de la inferencia;
  rechazo con `422` y mensaje estable. Se silencia solo la advertencia de Pillow
  para no ensuciar los logs, porque el rechazo lo decide el tope propio.
- **Prueba:** `tests/test_http_hardening.py::test_pixel_bomb_is_rejected_before_inference`.
- **Estado:** corregido.

### SEC-03 · JWT sin revocación tras el cierre de sesión · Media · Abierto (mitigado)

- **Dónde:** `infrastructure/security.py`, `services/auth_service.py`, `api/routers/auth.py`.
- **Evidencia:** `logout` solo borra la cookie; el token sigue siendo válido hasta
  `exp` (TTL por defecto 480 min). El claim `jti` se emite pero no se consume.
- **Impacto:** un token robado (XSS de terceros, historial, proxy) funciona hasta
  su expiración. La desactivación de la cuenta y el cambio de rol sí surten efecto
  inmediato porque `authenticate()` recarga el usuario y su rol desde SQLite.
- **Remediación propuesta:** TTL más corto con renovación deslizante, o una
  columna `token_version` en `users` incluida en el JWT y validada en cada
  petición; alternativa: lista de revocación por `jti` en SQLite.
- **Estado:** abierto; riesgo residual aceptado mientras el TTL sea de 8 h y el
  acceso sea local.

### SEC-04 · Límite de intentos en memoria y dependiente de la IP · Media · Abierto

- **Dónde:** `services/auth_service.py` (`_attempts`, `_WINDOW_SECONDS = 300`),
  `api/deps.py::client_meta`.
- **Evidencia:** el contador es un `dict` por proceso. `client_meta` usa
  `request.client.host` y no confía en `X-Forwarded-For`.
- **Impacto:** con varios workers el límite se multiplica; tras un reinicio se
  reinicia. Detrás de un proxy inverso todos los clientes comparten IP (bloqueo
  cruzado) o el proxy oculta la IP real. La clave `correo|IP` también permite
  rotar correos.
- **Remediación propuesta:** almacén compartido (SQLite/Redis) con ventana
  deslizante, límite adicional por IP global y resolución de IP de confianza
  (`ProxyHeadersMiddleware` con lista explícita de proxies).
- **Estado:** abierto; aceptable para una instancia única en red local.

### SEC-05 · Cookie de sesión sin `Secure` por defecto · Media · Aceptado (despliegue)

- **Dónde:** `settings.py` (`cookie_secure=False`), `api/routers/auth.py`.
- **Evidencia:** `Set-Cookie: antifraude_session=<jwt>; HttpOnly; Max-Age=28800;
  Path=/; SameSite=lax` (sin `Secure`). `Strict-Transport-Security` solo se envía
  cuando `DETECCION_COOKIE_SECURE=true`.
- **Impacto:** si la plataforma se expone por HTTP, la cookie viaja en claro.
- **Remediación:** `DETECCION_COOKIE_SECURE=true` y HTTPS obligatorio fuera de
  `127.0.0.1`. Añadir una comprobación de arranque que rechace `cookie_secure=false`
  cuando el host no sea local (pendiente).
- **Estado:** aceptado para el piloto local; incluido en la lista de despliegue.

### SEC-06 · Permisos de archivos sensibles · Baja · Corregido

- **Dónde:** `settings.py::_resolve_jwt_secret`, `audit.py::append_record`.
- **Evidencia:** `Path.write_text` y `open("a")` creaban `jwt.secret` y
  `audit.jsonl` con los permisos del `umask` (habitualmente `0644`).
- **Impacto:** otro usuario local podría leer el secreto de firma (suplantar
  sesiones) o el registro auditable (PII y decisiones).
- **Remediación aplicada:** `chmod(0o600)` de mejor esfuerzo tras crear el secreto
  y tras cada escritura del registro. En Windows `chmod` no aplica ACL completas;
  se documenta el uso de ACL del sistema.
- **Prueba:** `tests/unit/test_audit.py::test_append_record_limita_permisos_del_archivo`
  y `tests/test_http_hardening.py::test_generated_secret_is_owner_only` (POSIX).
- **Estado:** corregido (verificado en CI Linux; en Windows local se omiten).

### SEC-07 · Evidencia cacheada en el navegador · Baja · Corregido

- **Dónde:** `api/routers/cases.py` (`/image`, `/heatmap`).
- **Evidencia:** las respuestas fijaban `Cache-Control: private, max-age=300`, lo
  que impide que el middleware global aplique `no-store`.
- **Impacto:** la imagen del cliente permanece 5 minutos en la caché del
  navegador, relevante en equipos compartidos.
- **Remediación aplicada:** `Cache-Control: private, no-store`.
- **Prueba:** `tests/test_http_hardening.py::test_case_image_is_private_and_not_sniffable`.
- **Estado:** corregido.

### SEC-08 · CORS con credenciales y orígenes comodín · Baja · Corregido

- **Dónde:** `settings.py::Settings.__post_init__`, `api/app.py`.
- **Evidencia:** si `DETECCION_CORS_ORIGINS` incluía `*`, el middleware se añadía
  con `allow_credentials=True`.
- **Impacto:** un origen comodín con credenciales puede reflejar respuestas
  autenticadas según la implementación del navegador/proxy.
- **Remediación aplicada:** la configuración rechaza `*` y exige `http://` o
  `https://` en cada origen.
- **Prueba:** `tests/test_http_hardening.py::test_settings_reject_wildcard_cors`.
- **Estado:** corregido.

### SEC-09 · CSP con `style-src 'unsafe-inline'` · Baja · Aceptado

- **Dónde:** `api/security_headers.py`.
- **Evidencia:** `script-src 'self'` es estricto, pero los estilos inline de la SPA
  obligan a `'unsafe-inline'`; la CSP solo se aplica al documento `/`.
- **Impacto:** una inyección de estilos podría alterar la interfaz o facilitar
  *clickjacking* visual, no ejecutar script.
- **Remediación propuesta:** mover estilos inline a clases o usar nonce/hash.
- **Estado:** aceptado; el riesgo de ejecución de script sigue cubierto por
  `script-src 'self'` y el escapado sistemático de la SPA.

### SEC-10 · JWT sin claim de audiencia · Baja · Aceptado

- **Dónde:** `infrastructure/security.py`.
- **Evidencia:** se validan `iss`, `exp`, `iat`, `sub` y `role`, con algoritmo
  fijado a HS256; no se emite ni exige `aud`.
- **Impacto:** un token de otro sistema que compartiera el mismo secreto sería
  aceptado. Requiere reutilizar el secreto, escenario improbable.
- **Remediación propuesta:** emitir `aud="antifraude-api"` y exigirlo en
  `jwt.decode`.
- **Estado:** aceptado.

### SEC-11 · Parámetros `scrypt` tomados del hash almacenado · Baja · Aceptado

- **Dónde:** `infrastructure/security.py::verify_password`.
- **Evidencia:** `n`, `r` y `p` se leen del hash autodescriptivo sin límites.
- **Impacto:** si un atacante pudiera escribir en `users.password_hash`, un valor
  enorme provocaría coste de CPU en el login. Requiere compromiso previo de la
  base, que ya sería crítico.
- **Remediación propuesta:** validar rangos (`n ≤ 2**18`, `r ≤ 16`, `p ≤ 4`).
- **Estado:** aceptado.

### SEC-12 · Lote de análisis sin tope agregado · Baja · Aceptado

- **Dónde:** `api/routers/analysis.py::analyze_batch`.
- **Evidencia:** hasta 20 archivos de 10 MB se procesan secuencialmente; Starlette
  los descarga a archivos temporales, pero el disco puede recibir ~200 MB por
  petición.
- **Impacto:** consumo de disco temporal por un usuario con `analysis:run`.
- **Remediación propuesta:** tope agregado de bytes por lote o cuota temporal.
- **Estado:** aceptado para el volumen del piloto.

## Controles verificados (sin hallazgo)

| Control | Evidencia |
|---|---|
| SQL parametrizado | `repositories/case_repository.py` usa `?`; el orden se resuelve por lista blanca `_SORT_CLAUSES`. |
| XSS en la SPA | Todo dato dinámico pasa por `esc()`; CSP `script-src 'self'`; sin `innerHTML` con datos sin escapar en las vistas revisadas. |
| Autorización en servidor | `require(permission)` en todas las rutas de escritura; la UI solo oculta botones. |
| IDOR / alcance | `CASES_READ` da acceso a todos los casos; es el modelo de un solo inquilino, no un fallo. |
| Path traversal en evidencia | `CaseStorage.resolve` valida que la ruta resuelta quede dentro de la raíz; `_safe_dir` filtra el ID. |
| Inyección SMTP | `_validate_recipients` y `_header_safe` bloquean CR/LF; TLS con `create_default_context`. |
| Fuerza bruta | Bloqueo tras 5 fallos en 5 minutos (limitación de SEC-04). |
| Hash de contraseñas | `scrypt` con sal aleatoria, comparación en tiempo constante y hash ficticio para correos inexistentes. |
| Cabeceras | `nosniff`, `DENY`, `no-referrer`, `Permissions-Policy`, CSP y HSTS condicional (probado en `test_http_hardening.py`). |
| Registro auditable | `flush` + `fsync` por línea y reconstrucción tolerante a líneas truncadas. |
| Cambio de rol/estado | `authenticate()` recarga el usuario; un rol degradado pierde permisos al instante. |
| Cuenta inicial | `must_change_password=true`; el arranque avisa si sigue la contraseña por defecto. |
| Auto-degradación de admin | `update_user` impide dejar la plataforma sin administrador activo. |

## Cambios de esta iteración con impacto en seguridad

- Nuevo estado `audit` y permiso `cases:audit`: el analista puede **solicitar
  auditoría** con motivo obligatorio; el auditor sigue siendo de solo lectura.
- Reapertura de casos cerrados con permiso `cases:reopen` exclusivo de
  administrador/supervisor, motivo obligatorio y evento `case.reopened`.
- El servidor valida las transiciones; la UI no es la única barrera. Un analista
  que llame a `/status` para reabrir recibe `403`.
- La reapertura limpia `closed_at`, `closed_by` y `resolution`, y deja el motivo
  en el historial auditable.

## Riesgos residuales

| Riesgo | Dueño | Condición de aceptación |
|---|---|---|
| Token válido hasta 8 h tras el robo | Seguridad | Solo red local; revisar antes de exponer |
| Límite de login por proceso | Operación | Instancia única; revisar con más workers |
| Documentación pública | Operación | Desactivar si se publica la instancia |
| Cookie sin `Secure` | Operación | Activar `DETECCION_COOKIE_SECURE` con TLS |
| CSP con estilos inline | Frontend | Reevaluar al migrar a hojas externas |

## Verificación

```text
uv run ruff check .                        → All checks passed!
uv run ruff format --check .               → 141 files already formatted
uv run pytest -m "not e2e"                 → 83 passed, 2 skipped (POSIX en Windows)
uv run pytest -m e2e tests/test_ui_e2e.py  → 19 passed
```

Pruebas nuevas o ajustadas en esta auditoría:

- `tests/test_http_hardening.py::test_pixel_bomb_is_rejected_before_inference`
- `tests/test_http_hardening.py::test_settings_reject_wildcard_cors`
- `tests/test_http_hardening.py::test_generated_secret_is_owner_only`
- `tests/unit/test_audit.py::test_append_record_limita_permisos_del_archivo`
- `tests/test_platform.py::test_analyst_requests_audit_and_supervisor_decides`
  (incluye `status_distribution.audit` y `open_cases` del tablero)
- `tests/test_platform.py::test_closed_case_can_be_reopened_only_by_supervision`
- `tests/test_ui_e2e.py::test_envia_a_auditoria_y_reabre_caso`
- `tests/integration/test_migrations.py::test_migration_002_keeps_notes_and_allows_audit`
