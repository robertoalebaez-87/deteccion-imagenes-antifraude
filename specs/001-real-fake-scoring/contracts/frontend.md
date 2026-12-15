# Contrato — Frontend (SPA vanilla)

> Contrato de la interfaz web y de su comunicación con la API. Refleja la SPA en
> `src/deteccion_imagenes_antifraude/web/`. La referencia operativa completa vive en
> [`docs/arquitectura-plataforma.md`](../../../docs/arquitectura-plataforma.md).

## 1. Arquitectura

- **SPA vanilla sin build step**: HTML + CSS + JS (módulos ES) servidos desde `web/`.
- **Router por hash** (`web/js/app.js`): navegación por rol sin recarga completa.
- **Sin CDNs**: bibliotecas de gráficas (ECharts, ApexCharts, Plotly) alojadas en
  `web/vendor/` y cargadas de forma diferida (`web/js/bi.js`). La CSP es
  `script-src 'self'`.
- **Sesión**: cookie `HttpOnly`; el cliente no manipula el token salvo en integraciones.

## 2. Cliente HTTP (`web/js/api.js`)

Contrato de la capa de acceso a datos:

- `credentials: "same-origin"`; `Accept: application/json`.
- `FormData` para subidas (`image`, `images[]`, `imagen_url`) sin `Content-Type` manual.
- JSON para el resto, con `Content-Type: application/json`.
- **Error**: lanza `ApiError{message, status, code, details}`. Lee el error del cuerpo en
  el orden `error` → `detail.error` → `detail` (string) → fallback `HTTP <status>`.
- **Sesión expirada**: un `401` (fuera de login/logout) dispara el evento
  `api:unauthorized`, que el shell enruta al login.
- **Descargas**: los endpoints `blob` (PDF, CSV, XLSX, imágenes) usan `downloadBlob()`.

Métodos del cliente agrupados (1:1 con el contrato de `contracts/api.md`):

- sesión: `login`, `logout`, `me`, `changePassword`.
- sistema: `capabilities`, `health`.
- análisis: `analyze`, `analyzeUrl`, `previewImageUrl`, `analyzeBatch`.
- casos: `cases.list/get/status/validate/risk/assign/notes/addNote/editNote/audit/report/exportCsv/responsibles`.
- `sendReport`, `dashboard`, `analytics.*` (overview/trends/risk/model/audit/exportReport),
  `audit.*`, `users.*`.

## 3. Vistas y sus dependencias

| Vista | Archivo | Datos que consume |
|-------|---------|-------------------|
| Login / shell | `index.html`, `app.js` | `login`, `me` (permisos), `capabilities` |
| Tablero | `views/dashboard.js` | `dashboard` |
| Analizar | `views/analyze.js` | `analyze`, `analyzeUrl`, `previewImageUrl`, `analyzeBatch`, `users.assignable` |
| Casos | `views/cases.js` | `cases.*`, `sendReport` |
| Auditoría | `views/audit.js` | `audit.list`, `audit.actions` |
| Equipo | `views/team.js` | `users.*` |
| Sistema | `views/intelligence.js`? | `health`, `capabilities` |
| Inteligencia (BI) | `views/intelligence.js`, `views/analytics.js` | `analytics.*` |
| Explorador | `views/explorer.js` | `analytics.*` + drill-through a `cases.get` |

## 4. Contrato de presentación

- **Tema**: visual editorial (papel cálido, tinta, burdeos) definido en `styles.css`;
  el BI soporta tema claro/oscuro.
- **Componentes** (`components.js`): badges, toasts, modales y utilidades compartidas.
- **Gráficos** (`charts.js`): línea, dona, barras y medidor SVG; el BI usa las librerías
  de `vendor/`.
- **Permisos**: la UI oculta acciones usando la misma lista de permisos que la API
  (`UserResponse.permissions`); no reimplementa reglas del servidor.

## 5. Restricciones de seguridad (CSP) que el frontend debe respetar

- `script-src 'self'`: **no** se pueden usar CDNs ni `eval`; toda librería vive en `vendor/`.
- `img-src` permite `blob:` y `data:` para vista previa y mapas de calor.
- `style-src` permite `'unsafe-inline'`: la SPA usa atributos `style`.
- `frame-ancestors 'none'` y `object-src 'none'`.
- La evidencia servida usa `Cache-Control: private, no-store`.

## 6. Validación de ingesta en el cliente

- El cliente valida contra `capabilities.max_upload_bytes` y `max_batch_files` antes de
  enviar, replicando los límites del servidor (evita subir lo que el servidor rechazará).
- La vista previa de URL usa `previewImageUrl` (blob) y aplica las mismas validaciones
  anti-SSRF del servidor.

## 7. Garantías del contrato

- Toda petición autenticada falla de forma explícita (`ApiError`) y se muestra como toast;
  un `401` enruta al login.
- Las vistas no acceden a rutas que su rol no puede consumir (la lista de permisos
  gobierna la visibilidad).
- El score prioriza, nunca decide: la UI no ofrece acciones irreversibles; la decisión
  (Real/Fake) siempre la registra un humano con rol autorizado.
