# Documentación completa del proyecto Antifraude

**Nombre:** Detección Imágenes Antifraude
**Repositorio:** https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude
**Modelo base:** `king1oo1/deepfake-model` (DeepGuard, Apache-2.0)
**Versión documentada:** plataforma completa del repositorio (incluye módulos opcionales)
**Fecha:** 2026-12-14

> Este documento describe el diseño y las funcionalidades implementadas en el
> repositorio. En un despliegue concreto algunas capacidades pueden estar
> deshabilitadas por configuración (correo, OCR, IA generativa) y la propia
> aplicación lo declara como “no disponible” en lugar de simularlas.

---

## 1. Descripción general del proyecto

### 1.1 Objetivo

Construir una plataforma que apoye la revisión antifraude de imágenes:
clasifica una imagen como **Real** o **Fake** (generada o manipulada con IA),
entrega un **score auditable** y organiza el trabajo en casos que un equipo
humano revisa, clasifica y valida.

### 1.2 Problema que resuelve

Las herramientas de fraude reciben imágenes de origen incierto (comprobantes,
documentos, fotos de identidad, capturas). Una persona no puede revisarlas todas
con la misma profundidad ni en el mismo orden. El proyecto:

- prioriza las imágenes con mayor probabilidad de síntesis o manipulación;
- deja trazabilidad de cada análisis y de cada decisión;
- explica el resultado con las señales realmente observadas;
- conserva la decisión final en manos de un analista y de un auditor.

### 1.3 Alcance

Incluye: ingesta local o por URL http(s), clasificación Real/Fake, score y
umbral, explicabilidad, metadatos, análisis forense, detectores conectables,
OCR documental opcional, gestión de casos con revisión por roles, tablero y
analítica, reportes PDF, correo, auditoría, listas de vigilancia, webhooks,
asistente de IA opcional y API REST documentada.

No incluye: entrenamiento de modelos a gran escala, detección en video o audio,
verificación de identidad biométrica, face swap especializado ni decisiones
automáticas de bloqueo o sanción.

### 1.4 Beneficios esperados

- **Priorización**: el analista revisa primero lo más riesgoso o incierto.
- **Trazabilidad**: cada caso conserva evidencia, hashes, historial y actores.
- **Consistencia**: reglas de flujo y permisos iguales para la API y la interfaz.
- **Explicabilidad**: el resultado se explica sin inventar hallazgos.
- **Privacidad**: funciona en local; la IA generativa y el envío externo son opt-in.
- **Mejora continua**: analítica de calidad del modelo y del revisor humano.

### 1.5 Flujo general de funcionamiento

1. Un usuario autorizado inicia sesión.
2. Carga una imagen (archivo o URL) y asigna un responsable.
3. El sistema valida tipo real, tamaño y megapíxeles, y calcula SHA-256 y pHash.
4. Si la evidencia ya existe, avisa y exige confirmación explícita.
5. El modelo estima P(fake); se compara con el umbral (tau) y se calcula la prioridad.
6. Se analizan metadatos, forense (ELA/ruido), detectores y, si está instalado, OCR.
7. Se genera una explicación técnica y otra humana; opcionalmente Grad-CAM.
8. Se guarda la evidencia y se crea un caso auditable asignado a un analista.
9. El analista revisa, comenta, clasifica Real/Fake y cierra o escala con nota.
10. El supervisor atiende escalaciones; el auditor confirma o devuelve el cierre.
11. Administración puede reabrir un cierre definitivo con motivo auditado.
12. El tablero y la analítica miden volumen, riesgo, SLA y calidad de las decisiones.

### 1.6 Tecnologías utilizadas

| Área | Tecnología |
|---|---|
| Lenguaje | Python 3.13+ |
| Entorno y dependencias | `uv` + `uv.lock` (`uv_build`, src-layout) |
| Modelo de IA | `king1oo1/deepfake-model` con `transformers` + PyTorch |
| API | FastAPI + Uvicorn (ASGI, OpenAPI) |
| Persistencia | SQLite (`sqlite3`) con migraciones SQL versionadas |
| Autenticación | PyJWT HS256 en cookie HttpOnly (+ Bearer opcional), `scrypt` |
| MFA | TOTP (RFC 6238) + códigos de recuperación |
| Reportes | `fpdf2` (PDF), `openpyxl` (Excel), `smtplib` (correo) |
| Frontend | SPA vanilla (módulos ES, SVG, CSS), ECharts/ApexCharts/Plotly locales |
| Pruebas | `pytest` + Playwright/Chromium (E2E) |
| Calidad | Ruff, pre-commit, GGA (revisión IA del diff), GitHub Actions |

### 1.7 Arquitectura general

```
api/            FastAPI: routers, DTOs, dependencias, CSRF, cabeceras, errores
services/       casos de uso: análisis, casos, analítica, IA, reportes, auditoría…
repositories/   acceso a SQLite con SQL explícito (sin ORM)
domain/         entidades, enums, permisos, SLA, detectores, contratos de IA
infrastructure/ almacenamiento de evidencia, SMTP, descarga segura de URL, LLM
db/             conexión y migraciones SQL versionadas
web/            SPA vanilla (HTML, CSS, JS y librerías de visualización locales)
container.py    raíz de composición (inyección manual de dependencias)
settings.py     configuración de la plataforma (TOML + entorno)
cli.py          CLI de evaluación y mantenimiento
```

Reglas de dependencia: `api → services → repositories/domain`; `services →
infrastructure`; `domain` no importa FastAPI, SQLite ni servicios; solo
`container.py` construye objetos concretos.

### 1.8 Aclaraciones obligatorias sobre el alcance

- El sistema **NO determina automáticamente un fraude**: devuelve un score y
  una prioridad de revisión.
- El sistema **NO reemplaza la revisión humana**: analista, supervisor y
  auditor deciden y validan.
- El sistema **NO constituye peritaje forense**: los indicios contextuales no
  son prueba pericial ni conclusión de culpabilidad.
- El sistema **únicamente genera un score de riesgo para priorizar revisiones**,
  con la imagen y las señales disponibles.

---

## 2. Requerimientos funcionales

Convención: cada RF describe una capacidad observable de la plataforma. “Regla”
resume la política de negocio que la implementación aplica en el servidor.

### 2.1 Acceso, identidad y usuarios

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-001 | Iniciar sesión | Autentica credenciales y, si aplica, segundo factor | Correo, contraseña, OTP | Sesión (cookie/Bearer), usuario y permisos | Bloqueo temporal tras fallos; mensaje genérico ante credenciales inválidas |
| RF-002 | Cerrar sesión | Revoca el token actual y borra la cookie | Sesión | 204 y auditoría | El `jti` se revoca aunque el JWT no haya expirado |
| RF-003 | Consultar perfil | Devuelve usuario, rol y permisos efectivos | Sesión | Usuario y permisos | La UI oculta acciones con la misma matriz que aplica la API |
| RF-004 | Cambiar contraseña | Exige la actual y valida la nueva | Actual, nueva, repetida | Usuario actualizado | Mínimo 10 caracteres, letra y número; distinta de la anterior |
| RF-005 | Activar MFA | Genera secreto y confirma el primer código TOTP | Secreto, código | Códigos de recuperación (una vez) | Solo se activa tras verificar un código válido |
| RF-006 | Desactivar MFA | Exige contraseña y código | Contraseña, OTP | MFA desactivado | Doble comprobación; se audita |
| RF-007 | Códigos de recuperación | Alternativa al TOTP | Código de recuperación | Acceso y consumo del código | Cada código se usa una sola vez y se guarda hasheado |
| RF-008 | Gestionar usuarios | Alta, rol, estado y clave | Formulario administrativo | Usuario y auditoría | Solo administración; nunca se puede quedar la plataforma sin admin activo |
| RF-009 | Cambio de clave inicial | Bloquea la operación hasta cambiar la temporal | Nueva contraseña | Sesión habilitada | `must_change_password` se impone en el servidor |

### 2.2 Ingesta y análisis de imágenes

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-010 | Cargar imagen local | Recibe JPEG/PNG/WebP | Archivo, responsable, tau opcional | Caso creado | Valida MIME, formato real y tope de 40 MP |
| RF-011 | Analizar por URL | Descarga una URL http(s) con defensa SSRF | URL, responsable | Caso con procedencia | Solo http(s), sin credenciales ni destinos privados; timeout y límite |
| RF-012 | Vista previa de URL | Descarga y muestra la imagen antes de crear el caso | URL | Vista previa | Mismas validaciones que RF-011 |
| RF-013 | Analizar lote | Procesa varias imágenes y reporta errores por archivo | Archivos + responsable | Resultado por archivo | Máximo configurable (20 por defecto) |
| RF-014 | Lote asíncrono | Encola el lote y devuelve un identificador | Archivos + responsable | `job_id` | Progreso consultable; jobs interrumpidos se marcan al reiniciar |
| RF-015 | Consultar job | Estado, totales y detalle por ítem | `job_id` | Estado y resultados | Recuperación al reinicio |
| RF-016 | Ajustar tau | Umbral por análisis | `tau` en [0,1] | Registro con ese umbral | Precedencia CLI > entorno > TOML > calibrado > 0.5 |
| RF-017 | Asignar responsable | Obligatorio al crear el caso | Correo del usuario | Caso asignado | Soporte solo asigna a analistas; auditor/soporte no pueden ser responsables |
| RF-018 | Detectar duplicados | Compara SHA-256 antes de evaluar | Imagen | 409 con datos del caso existente | Requiere `confirm_duplicate=true` para crear otro |
| RF-019 | Calcular SHA-256 | Huella exacta de la evidencia | Bytes | Hash | Identidad exacta, índice único por caso |
| RF-020 | Calcular pHash | Huella perceptual de 64 bits | Imagen | Hash y similitud | Tolera recortes/recompresión; es indicio, no prueba |
| RF-021 | Extraer metadatos | EXIF/PNG: cámara, fecha, software, dispositivo | Imagen | Metadatos normalizados | Marca alertas (software de edición, EXIF ausente, fechas inconsistentes) |
| RF-022 | Análisis forense | ELA, ruido y coherencia de compresión | Imagen | Índice e indicios | Contextual, no concluyente |
| RF-023 | Ejecutar detectores | Registro conectable de detectores | Imagen y señales | Señales con estado | Los no disponibles se declaran `not_available` |
| RF-024 | Generar Grad-CAM | Mapa de saliencia de la clase dominante | Imagen | Mapa de calor | Indica atención del modelo, no manipulación |
| RF-025 | Explicar el resultado | Resumen técnico y humano con factores y límites | Evaluación y señales | Explicación estructurada | Nunca se inventan hallazgos |
| RF-026 | Explicar la prioridad | Regla y razones del nivel crítico/alto/medio/bajo | Score, tau, confianza | Desglose determinista | Es prioridad de revisión, no veredicto |
| RF-027 | OCR documental | Reconoce texto y busca inconsistencias | Imagen | Indicios (no el texto completo) | Opcional (`extra document`); si falta, se declara no disponible |
| RF-028 | Lista de vigilancia | Contrasta hash, pHash, URL o correos | Señales del caso | Coincidencias | Solo indica coincidencia; no decide |

### 2.3 Creación y consulta de casos

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-029 | Crear caso auditable | Persiste el resultado con ID determinista | Evaluación | Caso en revisión | Todo caso nace asignado y auditable |
| RF-030 | Listar y filtrar casos | Por estado, riesgo, resultado, fecha, responsable, hash | Filtros y paginación | Página de casos | Orden por cola inteligente disponible |
| RF-031 | Buscar por hash | Exacto o parcial | Texto | Casos coincidentes | Sin SQL dinámico: cláusulas por lista blanca |
| RF-032 | Consultar detalle | Evidencia, metadatos, detectores, explicación e historial | ID | Detalle completo | Respeta permisos `cases:read` |
| RF-033 | Ver evidencia | Imagen original y mapa de calor autenticados | ID | Bytes de imagen | `Cache-Control: private, no-store` |
| RF-034 | Casos similares | Compara pHash con otros casos | ID, umbral, límite | Lista con similitud | Sin N+1: una consulta de huellas |
| RF-035 | Ajustar prioridad | Cambia el nivel de riesgo | ID, riesgo | Caso actualizado | Supervisión/administración; auditado |
| RF-036 | Asignar o reasignar | Responsable obligatorio | ID, correo | Caso actualizado | No se libera el caso; auditado |
| RF-037 | Acciones masivas | Asignar y cambiar prioridad en lote | IDs y valores | Resumen por caso | Mismos permisos y validaciones que una acción individual |
| RF-038 | Vincular casos | Relaciona evidencias o investigaciones | ID, caso destino, motivo | Vínculo | Requiere permiso y deja evento auditable |
| RF-039 | Registrar retroalimentación | Acuerdo/desacuerdo del analista con el modelo | Acuerdo, etiqueta final, motivo | Feedback vigente | Un registro por caso, editable y auditado |
| RF-040 | Exportar casos | CSV con los filtros activos | Filtros | Archivo CSV | Mismo alcance de permisos |

### 2.4 Flujo de revisión humana

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-041 | Escalar a supervisor | Envía el caso con nota obligatoria | ID, nota | Caso escalado | Solo el nivel responsable |
| RF-042 | Clasificar y cerrar | Decisión Real/Fake y observaciones | ID, decisión, observaciones | Caso cerrado | Clasificación obligatoria; observaciones ≥ 8 caracteres |
| RF-043 | Solicitar auditoría | Escala una duda al auditor | ID, motivo | Evento y estado | Permiso `cases:audit`; motivo obligatorio |
| RF-044 | Validar cierre | Auditor confirma o rechaza | ID, confirmación, motivo | Definitivo o devuelto | Todo cierre espera validación del auditor |
| RF-045 | Reabrir caso | Reapertura de un cierre definitivo | ID, motivo | Caso en revisión | Solo administración (`cases:reopen`), motivo auditado |
| RF-046 | Consultar historial | Eventos del caso con actor y detalle | ID | Lista de eventos | El historial no se edita desde la aplicación |

### 2.5 Observaciones

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-047 | Agregar observación | Nota del analista en el caso | ID, texto | Nota | Se audita autor y fecha |
| RF-048 | Editar observación | Corrige el texto conservando rastro | Nota, nuevo texto | Nota con `edited_at`/`edited_by` | Solo autor o administración; guarda antes/después |
| RF-049 | Sugerencia ortográfica | Detecta palabras y propone correcciones | Texto | Sugerencias | Asistiva: el humano acepta o ignora |

### 2.6 Reportes, tablero y analítica

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-050 | Generar PDF | Reporte del caso con identificación digital | ID | PDF | Hash, pHash, fuente, metadatos, historial y evidencias relacionadas |
| RF-051 | Enviar por correo | Envía PDF + evidencia | ID, destinatarios | Correo/aviso | Si no hay SMTP, la UI lo advierte |
| RF-052 | Tablero ejecutivo | KPIs, actividad, riesgo, SLA y responsables | Ventana temporal | Vista del tablero | El score prioriza; las métricas son operativas |
| RF-053 | Comparar periodos | Variación contra el periodo anterior | Ventana | Deltas y tabla | Sin ventana no se compara |
| RF-054 | Resumen ejecutivo | Lectura automática de cifras del periodo | Filtros | Titular y viñetas | Reglas deterministas, sin IA generativa |
| RF-055 | Inteligencia BI | Resumen, operación, riesgo, modelo, auditoría y tendencias | Filtros globales | Vistas BI | ECharts/Apex/Plotly locales (CSP `self`) |
| RF-056 | Exportar analítica | Reporte ejecutivo | Formato y filtros | PDF/XLSX/CSV | Solo permisos de exportación |
| RF-057 | Alertas operativas | Avisos de SLA, auditoría, duplicados, retención y baja confianza | Estado de los casos | Lista por severidad | Reglas deterministas, sin acciones automáticas |

### 2.7 Auditoría y gobierno

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-058 | Historial global | Consulta filtrable de acciones | Filtros | Página de eventos | Incluye actor, IP, user-agent y resultado |
| RF-059 | Catálogo de acciones | Lista de acciones auditables | — | Catálogo | Consistente con el enum del dominio |
| RF-060 | Exportar SIEM | NDJSON incremental | `since_id` | Flujo NDJSON | Solo lectura; no permite alterar el historial |
| RF-061 | Verificar cadena | Comprueba la cadena de hashes | — | Válido / primer inválido | CLI y servicio de auditoría |
| RF-062 | Purga por retención | Elimina evidencias vencidas | Fecha, límite, `apply` | Candidatos o purgados | Conserva el historial y registra `case.purged` |

### 2.8 Administración y sistema

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-063 | Listas de vigilancia | Alta, consulta y baja de entradas | Tipo, valor, motivo | Entrada | Permiso `watchlist:manage` |
| RF-064 | Webhooks | Alta, edición, baja y entrega firmada | URL, secreto, eventos | Entregas con HMAC y reintentos | Solo administración; URL validada |
| RF-065 | Salud y capacidades | Estado del servicio, detectores, correo y límites | — | JSON | La UI valida con los límites reales del servidor |
| RF-066 | Documentación OpenAPI | Swagger, ReDoc y esquema | — | HTML/JSON | `docs_enabled` puede desactivarse en producción |
| RF-067 | API v1 | Contrato delgado para consumidores | Imagen o consulta | JSON estable | `/api/v1/predict` y `/api/v1/health` |
| RF-068 | Endpoints heredados | Compatibilidad del piloto | Requests antiguos | Respuestas equivalentes | Autenticados y con permisos |

### 2.9 Asistente de IA (opcional)

| Código | Nombre | Descripción | Entradas | Salidas | Regla de negocio |
|---|---|---|---|---|---|
| RF-069 | Consultar capacidades IA | Proveedor activo y capacidades disponibles | Sesión | Lista con estado | Sin proveedor, las capacidades que lo requieren se declaran no disponibles |
| RF-070 | Explicar un caso con IA | Respuesta determinista con citas del caso | `case_id` | Texto y citas | No modifica el caso |
| RF-071 | Conversar con el asistente | Preguntas de revisión y conceptos | Pregunta, caso abierto | Respuesta, fuentes y sugerencias | Solo explica/orienta; la decisión es humana |
| RF-072 | Redactar observación con IA | Borrador con el proveedor local | `case_id` | Texto editable | Nunca se guarda solo; requiere aprobación humana |

---

## 3. Requerimientos no funcionales

### 3.1 Seguridad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-001 | Sesión autenticada | JWT HS256 en cookie HttpOnly/SameSite=Lax y Bearer opcional |
| RNF-002 | Contraseñas resistentes | `scrypt` con sal aleatoria y comparación en tiempo constante |
| RNF-003 | Política de contraseñas | Mínimo 10 caracteres, letra y dígito; rechazo de claves comunes |
| RNF-004 | Fuerza bruta | Bloqueo tras 5 fallos en 5 minutos por correo+IP |
| RNF-005 | CSRF | Validación de Origin/Referer + doble envío de token |
| RNF-006 | Autorización | RBAC centralizado en `domain/permissions.py`; la API aplica `require(...)` |
| RNF-007 | Cabeceras HTTP | CSP, X-Frame-Options DENY, nosniff, no-referrer, Permissions-Policy y HSTS condicional |
| RNF-008 | SSRF | Esquema http(s), sin credenciales, bloqueo de destinos no globales, IP fijada y redirecciones revalidadas |
| RNF-009 | Abuso de recursos | Límite de bytes, de lote y tope de 40 MP antes de inferir |
| RNF-010 | Evidencia privada | `Cache-Control: private, no-store` y acceso autenticado |
| RNF-011 | Secretos protegidos | Permisos restringidos para el secreto JWT y el registro (mejor esfuerzo POSIX) |
| RNF-012 | CORS acotado | Rechaza `*` con credenciales y exige http(s) |
| RNF-013 | Transporte seguro | `DETECCION_COOKIE_SECURE=true` + HTTPS para exposición; HSTS en ese modo |

### 3.2 Trazabilidad y auditoría

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-014 | Historial inmutable | Eventos append-only con actor, IP, user-agent, resultado y detalle |
| RNF-015 | Integridad del historial | Cadena de hashes verificable (`verify_audit`) |
| RNF-016 | Trazabilidad de evidencia | SHA-256, pHash, fuente, URL, fecha, nombre y tamaño |
| RNF-017 | Exportación SIEM | NDJSON incremental por `since_id` |
| RNF-018 | Registro de decisiones | Cada transición, cierre, validación y reapertura queda auditada |

### 3.3 Integridad y privacidad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-019 | Retención de datos | Días por caso y purga con evento `case.purged` |
| RNF-020 | Minimización | El texto OCR completo no se persiste; logs sin cuerpos ni imágenes |
| RNF-021 | Confirmación de duplicados | 409 con datos del caso previo; requiere confirmación explícita |
| RNF-022 | Consentimiento de terceros | Respaldo externo desactivado por defecto (opt-in) |

### 3.4 Rendimiento

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-023 | Arranque usable | Carga del modelo en segundo plano (warm-up) |
| RNF-024 | No repetir inferencia | Caché de la predicción usada por Grad-CAM |
| RNF-025 | Lotes largos | Jobs asíncronos persistidos con recuperación |
| RNF-026 | Consultas eficientes | Paginación, agregados SQL y comparación de hashes sin N+1 |
| RNF-027 | Medición | `scripts/benchmark.py` (latencia p95 y capacidad diaria) |

### 3.5 Disponibilidad y recuperación

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-028 | Reinicio seguro | Jobs interrumpidos se marcan como fallidos al arrancar |
| RNF-029 | Health check | `/health` y `/api/health` |
| RNF-030 | Limitación declarada | SQLite y una instancia; el rate limit es por proceso |

### 3.6 Usabilidad y accesibilidad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-031 | Interfaz clara | SPA en español, responsive y con tema claro/oscuro |
| RNF-032 | Accesibilidad | Roles ARIA, foco atrapado en modales, navegación por teclado y contraste verificado parcialmente |
| RNF-033 | Explicabilidad honesta | Solo señales medidas; capacidades ausentes declaradas |
| RNF-034 | Estados honestos | `not_available` en detectores, correo, OCR e IA |

### 3.7 Compatibilidad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-035 | Stack moderno | Python 3.13+, `uv`, Ruff y src-layout |
| RNF-036 | Formatos | JPEG, PNG y WebP validados por contenido real |
| RNF-037 | Integración | API REST/OpenAPI, `/api/v1` y endpoints heredados |
| RNF-038 | Plataformas | Windows y POSIX (las pruebas de permisos POSIX se omiten en Windows) |

### 3.8 Escalabilidad y mantenibilidad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-039 | Límites configurables | Subida, lote, timeout, SLA, retención y correo por entorno/TOML |
| RNF-040 | Arquitectura clara | Capas con reglas de dependencia y raíz de composición única |
| RNF-041 | Esquema evolutivo | 16 migraciones SQL versionadas; sin tablas ad-hoc |
| RNF-042 | Calidad del código | Ruff (lint+formato), pre-commit, GGA y revisiones |
| RNF-043 | Pruebas | pytest unitarias, de integración, de contrato y E2E Playwright; patrón AAA |
| RNF-044 | CI | GitHub Actions: job de calidad y job E2E con Chromium |
| RNF-045 | Documentación | `CONSTITUTION.md` como fuente única, specs y docs por área |

### 3.9 Calidad del modelo y de la referencia humana

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-046 | Modelo fijado | Revisión `d0bb732…` para que el mismo binario dé el mismo score |
| RNF-047 | Reporte con muestra mínima | La UI marca “muestra insuficiente” con menos de 30 casos |
| RNF-048 | Fuentes separadas | Métricas por fuente local/externa |
| RNF-049 | Incertidumbre | Intervalos bootstrap, ECE y Brier sobre la clasificación humana |
| RNF-050 | Calidad del revisor | Kappa, anulaciones, baja confianza, validación del auditor y tiempos |

### 3.10 Observabilidad

| Código | Requerimiento | Implementación |
|---|---|---|
| RNF-051 | Correlación | `request_id` por petición y log JSON estructurado |
| RNF-052 | Errores uniformes | Códigos de error estables y mensajes en español |
| RNF-053 | Metadatos de cliente | IP y user-agent acotados en eventos sensibles |

---

## 4. Módulos del sistema

### M-01 · Núcleo de inferencia y scoring

- **Propósito:** convertir una imagen en un score Real/Fake reproducible.
- **Funcionalidades:** carga del modelo fijado, predicción local, respaldo externo
  opt-in, softmax, agregación de P(fake), etiqueta por umbral, baja confianza y
  versión del modelo.
- **Pantallas asociadas:** Análisis (resultado), detalle del caso.
- **Datos:** probabilidades, score, umbral, etiqueta, versión del modelo.
- **Relación:** alimenta M-02, M-06 y M-07; escribe en el registro auditable.

### M-02 · Ingesta y análisis de evidencia

- **Propósito:** recibir una imagen con garantías y orquestar el análisis.
- **Funcionalidades:** carga local, URL con anti-SSRF, vista previa, lote y lote
  asíncrono, validación de formato/tamaño/megapíxeles, SHA-256, pHash, duplicados,
  metadatos, forense, detectores, OCR y explicación.
- **Pantallas asociadas:** Analizar.
- **Datos:** bytes de la imagen, hashes, metadatos, señales, explicación.
- **Relación:** usa M-01 y M-03; crea M-06; guarda en M-05.

### M-03 · Detección forense y documental

- **Propósito:** aportar indicios más allá del score global.
- **Funcionalidades:** ELA y coherencia de ruido, alertas de metadatos, detectores
  conectables (`ai_generated`, `deepfake`, `digital_manipulation`,
  `suspicious_alteration`, `face_swap` no disponible), OCR de consistencia.
- **Pantallas asociadas:** pestañas Detectores, Metadatos y Evidencia digital.
- **Datos:** índice de manipulación, señales por detector, campos EXIF/PNG.
- **Relación:** se consume en M-02 y se explica en M-06.

### M-04 · Dominio, identidad y permisos

- **Propósito:** modelar el negocio y autorizar cada acción en un solo lugar.
- **Funcionalidades:** entidades, enums, roles, permisos atómicos, transiciones,
  SLA, errores de plataforma, contratos de detectores e IA.
- **Pantallas asociadas:** todas (la UI usa la misma matriz).
- **Datos:** usuario, rol, permisos, estado, decisión, validación.
- **Relación:** lo usan M-05, M-06, M-08 y M-09.

### M-05 · Persistencia y evidencia

- **Propósito:** guardar casos, notas, auditoría y archivos de forma íntegra.
- **Funcionalidades:** SQLite con migraciones versionadas, repositorios con SQL
  explícito, almacenamiento de evidencia por caso, rutas confinadas, retención y
  purga.
- **Pantallas asociadas:** indirectamente todas.
- **Datos:** 15 tablas permanentes (ver §6) + archivos en `.deteccion/cases/`.
- **Relación:** es la capa de datos de M-06, M-07, M-08 y M-09.

### M-06 · Gestión de casos y flujo humano

- **Propósito:** operar el caso desde el análisis hasta el cierre definitivo.
- **Funcionalidades:** bandeja filtrable, detalle, notas editables, asignación,
  prioridad, acciones masivas, escalación, clasificación, cierre, solicitud de
  auditoría, validación del auditor, reapertura, vinculación, feedback y PDF.
- **Pantallas asociadas:** Casos, detalle del caso.
- **Datos:** caso, notas, historial, decisión humana, validación, SLA.
- **Relación:** consume M-02 y M-04; escribe M-05 y M-08; alimenta M-07.

### M-07 · Tablero y analítica

- **Propósito:** medir la operación, el riesgo y la calidad de las decisiones.
- **Funcionalidades:** KPIs, series diarias/mensuales, semáforo SLA, desempeño por
  responsable, matriz de riesgo, confusión contra decisión humana, calibración,
  intervalos bootstrap, kappa por revisor, deriva, exportación PDF/Excel/CSV,
  resumen ejecutivo y comparación de periodos.
- **Pantallas asociadas:** Tablero, Inteligencia BI (Resumen, Operación, Riesgo,
  Analítica IA, Explorador, Tendencias, Trazabilidad).
- **Datos:** agregados de casos y auditoría.
- **Relación:** lee M-05; presenta M-06 y M-08.

### M-08 · Auditoría y trazabilidad

- **Propósito:** registrar y verificar todo lo que ocurre.
- **Funcionalidades:** registro append-only, cadena de hashes, consulta global,
  catálogo de acciones, detalle por caso, exportación SIEM y verificación CLI.
- **Pantallas asociadas:** Auditoría, Trazabilidad.
- **Datos:** eventos con actor, IP, user-agent, resultado y detalle.
- **Relación:** recibe eventos de todos los módulos; escribe M-05.

### M-09 · Administración y operación

- **Propósito:** configurar la plataforma sin tocar código.
- **Funcionalidades:** usuarios y roles, listas de vigilancia, webhooks,
  capacidades, salud, límites publicados, documentación OpenAPI y configuración
  por entorno/TOML.
- **Pantallas asociadas:** Equipo, Sistema, Listas de vigilancia.
- **Datos:** usuarios, entradas de vigilancia, webhooks, configuración.
- **Relación:** gobierna M-04 y M-05; se observa en M-07.

### M-10 · IA asistida

- **Propósito:** explicar y orientar sin decidir, con IA opcional.
- **Funcionalidades:** contrato `AiCapability`, proveedor nulo u Ollama local,
  `explain_case`, `review_chat` con base de conocimiento y citas, `draft_note`,
  fuentes públicas, retroalimentación y sugerencias. El historial vive en la sesión.
- **Pantallas asociadas:** panel flotante del asistente en la SPA.
- **Datos:** pregunta, contexto del caso, respuesta, citas, fuentes.
- **Relación:** lee M-06; usa M-04; no escribe decisiones.

### M-11 · Interfaz web SPA

- **Propósito:** ofrecer la plataforma operativa en el navegador.
- **Funcionalidades:** login, router por hash, navegación por rol, vistas de
  tablero, análisis, casos, auditoría, equipo, sistema, BI, vigilancia y asistente;
  componentes de modal, toasts, badges, gráficos SVG y librerías locales.
- **Pantallas asociadas:** todas las de usuario.
- **Datos:** consume la API; no persiste datos del caso salvo la sesión.
- **Relación:** cliente de M-06 a M-10.

### M-12 · CLI y mantenimiento

- **Propósito:** operar tareas fuera de la web.
- **Funcionalidades:** `evaluate`, `purge`, `verify-audit`,
  `deliver-webhooks`, y scripts de dataset, scores, evaluación y benchmark.
- **Pantallas asociadas:** ninguna (terminal).
- **Datos:** imágenes, manifiesto, scores, configuración y reportes.
- **Relación:** usa M-01, M-05, M-07 y M-08.

### M-13 · Calidad, pruebas y documentación

- **Propósito:** sostener la evolución con evidencia.
- **Funcionalidades:** suites unit/integration/contract/E2E, Ruff, pre-commit,
  GGA, CI, specs, model-card, auditoría de seguridad y este documento.
- **Pantallas asociadas:** ninguna.
- **Datos:** código, pruebas y documentación.
- **Relación:** valida M-01 a M-12.

---

## 5. Explicación desde la perspectiva del usuario final

**Acceso.** El usuario entra con su correo y contraseña. Si la cuenta tiene
segundo factor, escribe también el código de su aplicación autenticadora. Si es
su primer ingreso, la plataforma le obliga a cambiar la contraseña antes de
hacer cualquier otra cosa.

**Analizar una imagen.** Desde “Analizar” arrastra una foto o pega una URL.
Elige quién será el responsable del caso. La plataforma le responde con un
semáforo, un porcentaje y una explicación: “el modelo estimó un X % de
probabilidad de que la imagen haya sido generada o manipulada con IA; como
supera el umbral, el caso se clasifica como FAKE”. También le muestra los
metadatos, las alertas forenses y un mapa de calor que indica dónde miró el
modelo. Nada de eso dice “esto es fraude”: dice “esto merece tu atención”.

**¿Por qué este caso?** En el detalle, la pestaña “Explicación” responde en
lenguaje sencillo por qué el caso tiene esa prioridad: si superó el umbral, si
está cerca de él, si el modelo dudó o si algún metadato o detector aportó una
señal. Cada afirmación sale de un dato registrado.

**Bandeja de casos.** Es la lista de trabajo. Se puede filtrar por estado,
riesgo, resultado o responsable, y abrir un caso para verlo completo. El orden
por defecto prioriza el riesgo, luego la antigüedad y luego el score.

**Revisión.** El analista lee la evidencia, agrega observaciones, y decide:
escalar al supervisor con una nota, o clasificar el caso como Real/Fake y
cerrarlo. El supervisor atiende las escalaciones. El auditor revisa los cierres
y los confirma o los devuelve con un motivo. Solo administración puede reabrir
un cierre definitivo.

**Observaciones.** Las notas se pueden corregir, pero la plataforma conserva
quién las editó y cuándo. Un corrector ortográfico sugiere cambios; el humano
decide si los acepta.

**Tablero e inteligencia.** El tablero muestra cuántos casos hay, cuántos son
críticos, cómo va el SLA y cómo rinde cada responsable. La sección de
inteligencia compara periodos, mide si el modelo coincide con las decisiones
humanas, calcula la calibración y advierte cuando la muestra es demasiado
pequeña para concluir.

**Auditoría.** Cualquier persona con permiso puede ver quién hizo qué y cuándo.
El historial no se puede editar desde la aplicación. La cadena de hashes permite
comprobar que nada se alteró por fuera.

**Equipo y sistema.** Administración crea usuarios y asigna roles. “Sistema”
muestra si el correo está configurado, qué detectores hay, qué límites de subida
aplican y si hay proveedor de IA.

**Asistente de revisión.** El botón ✦ abre un panel de ayuda. Si hay un caso
abierto, el asistente lo sabe y responde sobre él: qué significa el score, por
qué tiene esa prioridad, qué metadatos hay, qué revisar primero. También explica
conceptos generales (EXIF, ELA, Grad-CAM, pHash, C2PA) con enlaces a
documentación pública. Si la plataforma tiene Ollama configurado, además puede
redactar un borrador de observación, que el analista revisa y decide guardar.
El asistente nunca cambia el estado de un caso.

**Alertas.** La campana reúne lo que requiere atención: SLA vencido o por
vencer, cierres esperando auditoría, casos críticos antiguos, evidencia
duplicada, retención próxima y baja confianza.

---

## 6. Modelo de datos principal

Tablas creadas por las migraciones versionadas:

| Tabla | Contenido |
|---|---|
| `users` | Usuarios, rol, estado, hash de contraseña, MFA y último acceso |
| `cases` | Caso: score, umbral, resultado, prioridad, decisión humana, validación, hashes, procedencia, evidencia y fechas |
| `case_notes` | Observaciones con autor y marcas de edición |
| `audit_events` | Historial inmutable con actor, IP, user-agent, resultado, detalle y hash encadenado |
| `schema_migrations` | Versiones de migración aplicadas |
| `revoked_tokens` | `jti` revocados hasta su expiración |
| `case_feedback` | Acuerdo/desacuerdo del analista con el modelo |
| `watchlist_entries` | Entradas de vigilancia (hash, pHash, URL, correo) |
| `watchlist_hits` | Coincidencias de una entrada con un caso |
| `mfa_recovery_codes` | Códigos de recuperación hasheados |
| `case_links` | Vínculos entre casos con motivo |
| `webhooks` | Suscriptores, URL, secreto, eventos y cursor de auditoría |
| `webhook_deliveries` | Entregas, intentos, estado HTTP, error y backoff |
| `analysis_jobs` | Lotes asíncronos: estado, totales y progreso |
| `analysis_job_items` | Estado por archivo del lote |

Además, la evidencia binaria vive en `.deteccion/cases/{case_id}/` (original y
mapa de calor), nunca dentro de la base, y se sirve autenticada.

---

## 7. Roles y permisos

| Rol | Alcance |
|---|---|
| **Administrador** | Todo: usuarios, configuración, casos, clasificación, cierre, reapertura, reportes, auditoría, vigilancia y webhooks |
| **Soporte TI** | Ingesta y creación de casos; asigna solo a analistas; consulta estado; no cierra ni valida |
| **Analista** | Revisa el caso asignado, comenta, clasifica, cierra o escala con nota |
| **Supervisor** | Recibe escalaciones, clasifica, cierra, reasigna, ajusta prioridad y comenta |
| **Auditor** | Autoridad final: confirma el cierre o lo devuelve con motivo; no asigna ni cambia prioridad |

Los permisos atómicos son: `analysis:run`, `cases:read`, `cases:comment`,
`cases:transition`, `cases:escalate`, `cases:decide`, `cases:audit`,
`cases:reopen`, `cases:assign`, `cases:change_risk`, `reports:generate`,
`reports:send`, `audit:read`, `dashboard:read`, `export:run`, `users:manage`,
`watchlist:manage` y `webhooks:manage`.

---

## 8. Flujo completo de un caso

```
pending → in_review              (asignación obligatoria del responsable)
in_review → escalated | closed   (analista escala con nota o clasifica y cierra)
escalated → closed               (supervisor clasifica y cierra)
returned → escalated | closed    (nueva revisión tras rechazo del auditor)
closed → definitive | returned   (auditor confirma o rechaza)
definitive → in_review           (reapertura, solo administración)
```

Reglas clave:

- Todo cierre exige clasificación humana Real/Fake y observaciones.
- Todo cierre queda pendiente de validación del auditor.
- Cada transición, nota, edición, asignación y cambio de riesgo queda auditada.
- El score nunca cambia el estado por sí solo.

---

## 9. Limitaciones y riesgos conocidos

- **Modelo:** probabilidad global de la imagen; puede degradarse en dominios distintos al entrenamiento (documentos, capturas, recapturas).
- **Datos de referencia:** el conjunto local es muy pequeño. La última evaluación congelada (3 casos) no es concluyente y así se muestra.
- **Calibración:** pendiente de ampliar; el umbral operativo es 0.50, no el 0.94 del reporte congelado.
- **Escala:** SQLite y una instancia; el límite de intentos de login es por proceso.
- **Exposición:** para publicarla fuera de la red local hacen falta TLS, `cookie Secure`, desactivar la documentación interactiva y revisar CORS/hosts.
- **IA generativa:** opcional; requiere Ollama o un proveedor compatible y no decide nada.
- **Forense:** ELA, ruido y metadatos son indicios contextuales, no peritaje.
- **Retención:** la purga y la entrega de webhooks se ejecutan por CLI o planificador; si no se configuran, quedan pendientes.

---

## 10. Glosario breve

- **Score:** probabilidad estimada de que la imagen sea Fake, en [0, 1].
- **Umbral (tau):** punto de corte para convertir el score en etiqueta.
- **Prioridad:** nivel operativo (crítico/alto/medio/bajo) derivado del score, el umbral y la confianza.
- **SHA-256:** huella exacta del archivo.
- **pHash:** huella perceptual tolerante a cambios menores.
- **EXIF:** metadatos de cámara y software.
- **ELA:** análisis del nivel de error de recompresión.
- **Grad-CAM:** mapa de las zonas que más pesaron en la predicción.
- **C2PA:** credenciales de procedencia firmadas.
- **Kappa:** acuerdo entre clasificadores descontando el azar.
- **ECE/Brier:** medidas de calibración de probabilidades.
- **Human-in-the-loop:** la persona decide, el sistema asiste.

---

## 11. Conclusión

El proyecto es una plataforma operativa de apoyo a la revisión antifraude, no un
veredicto automático. Su valor está en combinar un score auditable, explicaciones
honestas, evidencia conservada con integridad y un flujo de revisión humana con
roles y validación final. La documentación, las pruebas y la analítica de calidad
permiten sostener esa promesa y hacer evidentes sus límites.

---

> **Nota de redacción:** el encargo recibido llegó cortado al final de la
> sección 5 (“Para…”). Completé las secciones 1–5 y añadí modelo de datos, roles,
> flujo, limitaciones, glosario y conclusión. Si faltaban secciones adicionales
> (por ejemplo, plan de pruebas, trazabilidad o presupuesto), indícalas y las
> incorporo.
