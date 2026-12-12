# Contrato — API REST (FastAPI)

> Contrato de entrada/salida de la plataforma antifraude. Refleja los DTOs de
> `src/deteccion_imagenes_antifraude/api/schemas.py` y los routers de
> `src/deteccion_imagenes_antifraude/api/routers/`. La referencia operativa completa
> vive en [`docs/arquitectura-plataforma.md`](../../../docs/arquitectura-plataforma.md).

## 1. Convenciones generales

- **Base**: todas las rutas bajo `/api`, salvo las heredadas (`/predict`, `/metrics`, …).
- **Autenticación**: sesión JWT HS256 en cookie `HttpOnly` + `SameSite=Lax`; también se
  acepta `Authorization: Bearer <token>` para integraciones. La cookie `Secure` es
  configurable (`DETECCION_COOKIE_SECURE`).
- **Permisos**: cada endpoint aplica `require(permission)` según la matriz de
  `domain/permissions.py`. La UI oculta acciones con la misma lista.
- **Documentación interactiva**: Swagger `/api/docs`, ReDoc `/api/redoc`, OpenAPI
  `/api/openapi.json`.
- **Idempotencia / efectos**: la evidencia binaria no se edita ni se borra vía API; el
  historial es append-only. Toda acción sensible audita actor, IP y user-agent.

## 2. Modelo de error

Toda respuesta de error devuelve un cuerpo JSON con la forma:

```json
{ "error": "mensaje legible", "code": 0, "details": {} }
```

- `code` es el código de dominio del error (0 si no aplica).
- `details` (opcional) aporta contexto estructurado (p. ej. el caso coincidente en un 409).
- El cliente (`web/js/api.js`) lee `error`, `detail.error`, `detail` (string) o `details`.

| HTTP | Uso |
|:----:|-----|
| `400` | Entrada inválida o regla de negocio (transición no permitida, clasificación faltante). |
| `401` | Sesión ausente, expirada o token inválido. |
| `403` | Autenticado pero sin permiso para la acción. |
| `404` | Recurso inexistente. |
| `409` | Conflicto: SHA-256 duplicado al analizar (requiere `confirm_duplicate=true`). |
| `413` | Archivo excede `DETECCION_MAX_UPLOAD_BYTES` o el lote excede `DETECCION_MAX_BATCH_FILES`. |
| `422` | Validación de DTO (Pydantic). |

## 3. Autenticación (`/api/auth`)

| Método | Ruta | Entrada | Salida |
|--------|------|---------|--------|
| POST | `/api/auth/login` | `LoginRequest{email, password}` | `SessionResponse{user, expires_at, token_type, access_token?}` |
| POST | `/api/auth/logout` | — | `204` |
| GET | `/api/auth/me` | — | `UserResponse` |
| POST | `/api/auth/password` | `PasswordChangeRequest{current_password, new_password}` | `ApiMessage` |

`UserResponse`: `id`, `email`, `full_name`, `role`, `role_label`, `is_active`,
`created_at`, `last_login_at?`, `must_change_password`, `permissions[]`.

`role ∈ {admin, support, supervisor, analyst, auditor}`.

## 4. Análisis (`/api/analyze`)

| Método | Ruta | Entrada | Salida |
|--------|------|---------|--------|
| POST | `/api/analyze` | `multipart/form-data` (ver abajo) | `AnalyzeResponse` |
| POST | `/api/analyze/url-preview` | `UrlPreviewRequest{url}` | `image/*` (blob) |
| POST | `/api/analyze/batch` | `multipart/form-data` (`images[]`) | `BatchAnalysisResponse` |

**Campos de `POST /api/analyze`** (multipart):

| Campo | Tipo | Obligatorio | Nota |
|-------|------|:-----------:|------|
| `image` | archivo | uno de los dos | Evidencia local JPEG/PNG/WebP. |
| `imagen_url` | string http(s) | uno de los dos | Alternativa por URL; validación anti-SSRF. |
| `assigned_to` | email | **sí** | Responsable obligatorio; sin él no se crea el caso. |
| `tau` | float `[0,1]` | no | Umbral; default configurable (`0.5`). |
| `confirm_duplicate` | bool | no | `true` para forzar alta con SHA-256 repetido. |

`AnalyzeResponse`: `case: CaseDetail`, `record`, `priority`, `explanation`, `metadata`,
`detections`, `forensics`, `latency_ms`, `image_url`, `heatmap_url?`.

Reglas de negocio:

- `image` y `imagen_url` son mutuamente excluyentes.
- Si el SHA-256 ya existe → `409` con los datos del caso coincidente.
- La asignación es obligatoria: un caso sin responsable no puede operarse.

## 5. Casos (`/api/cases`)

| Método | Ruta | Entrada | Salida |
|--------|------|---------|--------|
| GET | `/api/cases` | filtros (ver abajo) | `CaseListResponse{total, page, page_size, pages, items[]}` |
| GET | `/api/cases/export` | los mismos filtros | `text/csv` (blob) |
| GET | `/api/cases/responsibles` | — | `ResponsibleOption[]` |
| GET | `/api/cases/{id}` | — | `CaseDetail` |
| GET | `/api/cases/{id}/image` | — | `image/*` (autenticada) |
| GET | `/api/cases/{id}/heatmap` | — | `image/*` (autenticada) |
| GET | `/api/cases/{id}/similar` | umbral/límite opcionales | `SimilarCase[]` |
| GET | `/api/cases/{id}/notes` | — | `CaseNoteResponse[]` |
| POST | `/api/cases/{id}/notes` | `NoteCreateRequest{note}` | `CaseNoteResponse` |
| PATCH | `/api/cases/{id}/notes/{note_id}` | `{note}` | `CaseNoteResponse` |
| POST | `/api/cases/{id}/status` | `StatusChangeRequest{status, reason, decision}` | `CaseDetail` |
| POST | `/api/cases/{id}/validate` | `ValidationRequest{confirmed, reason}` | `CaseDetail` |
| POST | `/api/cases/{id}/risk` | `RiskChangeRequest{risk_level, reason}` | `CaseDetail` |
| POST | `/api/cases/{id}/assign` | `AssignRequest{email}` | `CaseDetail` |
| GET | `/api/cases/{id}/audit` | — | `AuditEventResponse[]` |
| GET | `/api/cases/{id}/report` | — | `application/pdf` (blob) |

**Filtros de `GET /api/cases`**: `assigned_to` (alias `responsable`), `hash` (exacto o
parcial), `status`, `risk_level`, `decision`, `result`, `from`/`to`, `q`, `page`,
`page_size`.

`CaseSummary` (fila) y `CaseDetail` (detalle) exponen: `id`, `status`, `decision`,
`risk_level`, `result`, `score`, `threshold`, `model_version`, `source`,
`low_confidence`, `assigned_to`, `review_level`, `evidence_source`, `perceptual_hash`,
`image_hash`, `image_url`, `heatmap_url`, `explanation`, `detections`, `metadata`,
`sla`, `activation`, `notes`, `history`, `similar_cases`.

Estados: `pending → in_review → escalated|closed → definitive|returned` (cierre requiere
clasificación `decision ∈ {real, fake}` y validación final del auditor).

## 6. Reportes, tablero e inteligencia

| Método | Ruta | Salida |
|--------|------|--------|
| POST | `/api/send-report` | `SendReportResponse` (entrada `SendReportRequest{case_id, recipients, message}`) |
| GET | `/api/dashboard` | `DashboardResponse` |
| GET | `/api/analytics/overview` | `AnalyticsOverviewResponse` |
| GET | `/api/analytics/trends` | `AnalyticsTrendsResponse` |
| GET | `/api/analytics/risk` | `AnalyticsRiskResponse` |
| GET | `/api/analytics/model` | `AnalyticsModelResponse` |
| GET | `/api/analytics/audit` | `AnalyticsAuditResponse` |
| GET | `/api/analytics/export/{pdf\|xlsx\|csv}` | reporte (blob) |

## 7. Auditoría, usuarios y sistema

| Método | Ruta | Salida |
|--------|------|--------|
| GET | `/api/audit` | `AuditListResponse` |
| GET | `/api/audit/actions` | catálogo de acciones |
| GET | `/api/users` | `UserResponse[]` |
| POST | `/api/users` | `UserResponse` (entrada `UserCreateRequest`) |
| PATCH | `/api/users/{id}` | `UserResponse` (entrada `UserUpdateRequest`) |
| GET | `/api/users/assignable` | candidatos a responsable |
| GET | `/api/health` | estado del servicio |
| GET | `/api/capabilities` | `CapabilitiesResponse` |

## 8. Endpoints heredados

`/predict`, `/predict/batch`, `/metrics`, `/cases`, `/notes`, `/report/pdf`,
`/audit/export` se conservan por compatibilidad y ahora exigen sesión y permisos.

## 9. Garantías del contrato

- La salida de cada endpoint exitoso es serializable JSON conforme a los DTOs de
  `api/schemas.py` (o un blob con su `Content-Type` correcto).
- La evidencia (`/image`, `/heatmap`) se sirve con `Cache-Control: private, no-store`.
- Las cabeceras de seguridad (`api/security_headers.py`) se aplican a todas las
  respuestas (CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`).
- `GET /api/capabilities` expone `max_upload_bytes` y `max_batch_files` para que el
  frontend valide con los mismos límites que el servidor.
