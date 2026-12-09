# Evaluación forense de QA de la SPA

**Fecha:** 2026-12-07 · **Alcance:** interfaz web completa de la plataforma
antifraude, servida por FastAPI/uvicorn y ejercitada en un navegador Chromium.

## 1. Método

- **Motor:** Playwright 1.65.3 sobre Chromium. Si el binario empaquetado de
  Playwright no está descargado, la suite usa el canal `chrome` o `msedge`
  instalado en el sistema; si no hay ninguno, se omite en lugar de fallar.
- **Aislamiento:** cada ejecución levanta un servidor uvicorn efímero en un
  puerto libre, con base SQLite y almacenamiento temporales. El modelo, los
  metadatos y el análisis forense se sustituyen por dobles deterministas, de
  forma que el resultado no depende de torch ni del artefacto entrenado.
- **Detección de fallos:** durante cada flujo se registran `pageerror`,
  `console.error` y toda respuesta HTTP `>= 400`. Cualquiera de ellos hace
  fallar la prueba.
- **Viewports:** escritorio `1440×900` y móvil `390×844` (iPhone 12/13).
- **Roles:** administrador, supervisor y auditor (este último en contexto
  aislado, comprobando que no ve acciones de escritura).
- **Evidencia visual opcional:** `QA_SCREENSHOTS_DIR=<ruta> make test-e2e`
  guarda una captura de cuerpo completo por vista.

## 2. Flujos cubiertos

| # | Flujo | Verifica |
|---|-------|----------|
| 1 | Navegación por las seis vistas | Título `h1`, sin esqueletos, sin errores JS/consola/HTTP |
| 2 | Acceso con credenciales erróneas | Mensaje de error visible y accesible |
| 3 | Cambio de contraseña forzado | Modal no descartable, sin botón de cierre |
| 4 | Análisis de imagen | Score, medidor SVG, caso creado, explicación |
| 5 | Rechazo de formato no admitido | Error de validación en la vista |
| 6 | Detalle del caso | Seis pestañas, evidencia, sin imágenes rotas |
| 7 | Observaciones, prioridad y estado | Mutaciones auditables y recarga del detalle |
| 8 | PDF y envío por correo | Descarga `C-*.pdf`; aviso si SMTP no está configurado |
| 9 | Bandeja de casos | Filtro por estado, paginación, exportación CSV |
| 10 | Búsqueda global | Salto a casos con el término aplicado |
| 11 | Equipo | Alta de usuario y refresco de la tabla |
| 12 | Auditor de solo lectura | Sin acciones de estado, nota, riesgo, asignación ni correo |
| 13 | Menú responsive | Apertura/cierre por botón y por `Escape` |
| 14 | Límite de carga | La UI anuncia el límite real del servidor |
| 15 | Cabeceras de seguridad | CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, API `no-store` |
| 16 | Accesibilidad del modal | Pestañas ARIA navegables con flechas/Home/End y foco atrapado |
| 17 | Sin desbordamiento horizontal | Las seis vistas caben en 390 px |

## 3. Hallazgos

| ID | Severidad | Hallazgo | Evidencia | Estado |
|----|-----------|----------|-----------|--------|
| F-01 | Alta | Al seleccionar una imagen nueva se mostraba el resultado del análisis anterior, un riesgo de decisión sobre evidencia equivocada. | Resultado previo visible tras cambiar de archivo | **Corregido** (`analyze.js`); la suite exige que el panel de resultado quede vacío al cargar un archivo |
| F-02 | Alta | Ninguna respuesta enviaba cabeceras de seguridad: sin CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy` ni `Permissions-Policy`; la SPA era embebible en un iframe ajeno. | Inspección de cabeceras en `/`, `/api/*` y `/static/*` | **Corregido** (`SecurityHeadersMiddleware`); `tests/test_http_hardening.py` |
| F-03 | Media | Las respuestas autenticadas de la API no marcaban caché, por lo que datos de casos y sesión podían quedar en cachés intermedias. | `/api/auth/me`, `/api/cases` sin `Cache-Control` | **Corregido**: `no-store` en `/api/*` (las imágenes conservan caché privada de 5 min) |
| F-04 | Media | La interfaz anunciaba «hasta 20 MB» y validaba contra 20 MB, mientras el servidor limita a 10 MB por defecto (configurable). El usuario descubría el límite real solo al recibir un error. | Texto «hasta 20.0 MB» con `max_upload_bytes=2 MB` en el servidor de pruebas | **Corregido**: `/api/capabilities` publica `max_upload_bytes` y `max_batch_files`; la vista usa ese valor |
| F-05 | Media | Las pestañas del detalle usaban `role="tab"` sin `aria-selected`, `aria-controls`, `tabindex` ni `role="tabpanel"`, y no respondían al teclado. | Inspección ARIA en el modal de caso | **Corregido** (`cases.js`); prueba E2E con flechas, Home y End |
| F-06 | Media | El foco de teclado escapaba del modal hacia la página de fondo. | 40 pulsaciones de `Tab` terminaban en `BODY` | **Corregido** (trampa de foco en `components.js`); prueba E2E |
| F-07 | Baja | Sin HSTS en despliegues TLS y cookie `Secure` desactivada por defecto. | Cookie `secure=false` sobre HTTP local | **Mitigado**: HSTS se emite cuando `cookie_secure` está activo; documentado para despliegue |
| F-08 | Baja | Los códigos de error de validación llegan con `details` de Pydantic; útil para depurar, pero conviene no exponerlo en producción pública. | Respuesta 422 de `/api/users` | **Aceptado** (API interna) |

### Falsos positivos descartados

- El `<input type="file" hidden>` no tiene etiqueta accesible porque nunca recibe
  foco: la acción se dispara desde el botón «Seleccionar archivo».
- La imagen de vista previa sin `src` hasta cargar un archivo cuenta como
  «rota» en un chequeo ingenuo; se descarta por estar dentro de un contenedor
  oculto.
- El `h1` adicional de la portada de acceso pertenece a `#login`, oculto tras
  autenticarse y fuera del árbol de accesibilidad.

## 4. Riesgos residuales

1. **Límite de intentos en memoria:** el bloqueo de acceso es por correo + IP y
   vive en el proceso; se reinicia con el servicio y no se comparte entre
   workers. Para despliegues multi-proceso requiere almacén compartido.
2. **CSRF:** la sesión es cookie `SameSite=Lax` y las mutaciones usan JSON, lo
   que bloquea formularios cross-site; no hay token CSRF explícito. Aceptable
   para uso interno, revisar si se expone a terceros.
3. **CSP de estilos:** la SPA usa atributos `style` extensamente, por lo que la
   política permite `'unsafe-inline'` en `style-src`. Migrar a clases permitiría
   endurecerla.
4. **Documentación interactiva:** `/api/docs` y `/api/redoc` se sirven sin CSP
   (Swagger UI carga desde CDN) y sin autenticación. Restringirlas en el proxy
   de producción.
5. **Contraste y lectores de pantalla:** se validó semántica y foco, no una
   auditoría WCAG AA completa con axe-core ni prueba con lector de pantalla.
6. **CI:** resuelto. El job `e2e` de `.github/workflows/ci.yml` instala Chromium
   (`uv run playwright install --with-deps chromium`, con caché de navegadores) y
   ejecuta `uv run pytest -m e2e`; el job `quality` corre lint, formato y el resto
   de la suite. Ambos deben estar en verde antes de fusionar a `main`.

## 5. Cómo reproducir

```bash
uv sync
uv run playwright install chromium   # o usar Chrome/Edge del sistema
make test-e2e                        # solo la suite de navegador
uv run pytest                        # suite completa (incluye E2E)
QA_SCREENSHOTS_DIR=salida make test-e2e   # capturas por vista
```

## 6. Correspondencia con las pruebas

- `tests/test_ui_e2e.py`: 17 pruebas de navegador (flujos, roles, responsive,
  cabeceras, accesibilidad y ausencia de errores de consola/red).
- `tests/test_http_hardening.py`: 10 pruebas de contrato HTTP (cabeceras, HSTS,
  caché, cookie, límites de ingesta, rate limit y evidencia privada).
- CI (`.github/workflows/ci.yml`): el job `quality` valida pre-commit, Ruff y la
  suite sin E2E; el job `e2e` instala Chromium y ejecuta las 17 pruebas de navegador.
- Resultado de la última ejecución: **88 pruebas aprobadas** (17 E2E incluidas).
