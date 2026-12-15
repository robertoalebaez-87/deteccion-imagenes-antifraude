# CONSTITUTION — Deteccion Imagenes Antifraude

> **Verdad central del proyecto.** Este documento define el propósito, el alcance, el stack,
> la estructura, las convenciones y el flujo de trabajo de `Deteccion Imagenes Antifraude`. Si algo aquí
> contradice al código, el código manda **y este archivo se actualiza**.

> ⚠️ **Directiva de mantenimiento:** cada vez que se realicen cambios significativos
> (nuevas funcionalidades, cambios arquitectónicos, adición de clases/módulos o ajustes
> de tecnologías), **se debe actualizar este archivo en el mismo commit** para mantener
> la verdad central del proyecto bien documentada.

---

## 0. Identidad del proyecto

| Campo | Valor |
|-------|-------|
| **Nombre** | Deteccion Imagenes Antifraude |
| **Descripción** | Proyecto para reconocimiento de imagenes Real/Fake, que entrega un score auditable con revision humana en antifraude |
| **Repositorio** | https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude |
| **Autoría** | Roberto — roberto_ale.baez@uaovirtual.edu.co |
| **Licencia** | MIT (el proyecto); el modelo base se rige por su propia licencia (ver §3) |
| **Modelo de IA** | `king1oo1/deepfake-model` (licencia Apache-2.0) |
| **Rama principal** | `main` |
| **Estado** | MVP implementado (en calibración) 🧪 |

## 1. Propósito y no-propósito

### Propósito

Detectar si una imagen es **real** o **falsa** (generada o manipulada) y devolver un
**score auditable** que permita **priorizar la revisión humana** en flujos antifraude.
El sistema apoya al analista; no decide por él.

### No-propósito

No es un veredicto automático ni una decisión final de fraude. No reemplaza al revisor
humano ni cubre otros vectores (documentos, texto, identidad o transacciones).

### Regla Human-in-the-Loop

El sistema **nunca bloquea ni sanciona de forma automática**. Toda salida es un
**score auditable** que prioriza la revisión humana; el analista conserva la decisión
final. Está prohibido implementar acciones irreversibles (bloqueos, cierres, rechazos
automáticos) derivadas del score sin intervención humana explícita.

## 2. Alcance

### Dentro del alcance

- Ingesta y preprocesamiento básico de imágenes, por archivo local o por **URL http(s)**
  con protección anti-SSRF (sin redes privadas ni direcciones reservadas), timeout y
  límite de tamaño.
- **Trazabilidad de evidencia:** hash SHA-256 en base de datos, tipo de fuente
  (archivo local / URL externa), URL original, fecha de descarga, nombre y tamaño, con
  **detección de duplicados** que exige confirmación explícita para continuar.
- Clasificación Real/Fake con **score calibrado en [0, 1]** y umbrales configurables.
- Inferencia **local-first** con **respaldo externo MaaS opt-in**: el modelo local
  (`king1oo1/deepfake-model`) es la fuente primaria; un Space de Hugging Face
  (`shoaibliaqat/deepfake-detector-api-v2`, vía `gradio-client`) actúa solo como respaldo
  cuando se habilita explícitamente (`--allow-external` / `external_fallback = true`) y el
  resultado marca `source = "external"`.
- Registro **auditable** por inferencia: hash de la imagen, versión del modelo, umbral y
  marca de tiempo.
- Plataforma web de revisión: casos, historial inmutable, tablero ejecutivo, reportes PDF,
  envío por correo, análisis de metadatos y detección de alteraciones con detectores
  conectables.
- **No retención de imágenes en disco:** el motor de scoring procesa la imagen en memoria
  y **no persiste la imagen original**; solo se conserva su hash SHA-256 y los metadatos
  auditables en el registro (`audit.jsonl`).
- Autenticación por roles (Administrador, Soporte TI, Supervisor, Analista, Auditor) y
  API REST documentada con OpenAPI.
- Gestión de casos con **clasificación humana obligatoria (Real/Fake)** al cerrar y
  **validación final del auditor** (confirmación con cierre definitivo o devolución
  motivada).
- **Inteligencia operativa tipo Power BI/Fabric:** tableros multipágina (Resumen,
  Operación, Riesgo, Auditoría, Analítica IA, Casos y Tendencias) con filtros globales,
  drill-through al caso, exportación de visualizaciones, vistas guardadas y reportes
  ejecutivos en PDF, Excel y CSV. El score solo prioriza la revisión; las métricas
  supervisadas usan la clasificación humana como referencia.

### Fuera del alcance (por ahora)

- Entrenamiento de modelos a gran escala (se parte de un modelo preentrenado).
- Detección en video o audio (deepfakes multimedia).
- Modelos especializados de face swap o verificación de identidad (la arquitectura los
  admite como detectores futuros, pero hoy se declaran como no disponibles).
- Decisiones automáticas de bloqueo o sanción.

## 3. Stack técnico

| Categoría | Tecnología |
|-----------|------------|
| **Lenguaje** | Python 3.13+ |
| **Gestor de paquetes y entorno** | [`uv`](https://docs.astral.sh/uv/) |
| **Build backend** | `uv_build` (src-layout) |
| **Paquete Python** | `deteccion_imagenes_antifraude` |
| **Modelo de IA** | [`king1oo1/deepfake-model`](https://huggingface.co/king1oo1/deepfake-model) — clasificador Real/Fake, licencia **Apache-2.0**, cargado con `transformers` + PyTorch |
| **API** | [FastAPI](https://fastapi.tiangolo.com/) + Uvicorn (ASGI, OpenAPI) |
| **Persistencia** | SQLite (stdlib `sqlite3`) con migraciones SQL versionadas en `db/migrations/` |
| **Autenticación** | PyJWT (HS256) + cookie HttpOnly; contraseñas con `scrypt` |
| **Reportes** | `fpdf2` (PDF), `openpyxl` (Excel) + `smtplib` (correo) |
| **Frontend** | SPA vanilla (ES modules, SVG, CSS) servida por FastAPI |
| **Visualización BI** | ECharts, ApexCharts y Plotly servidos localmente desde `web/vendor/` (CSP `script-src 'self'`) |
| **Testing** | [`pytest`](https://docs.pytest.org/) |
| **E2E de interfaz** | [Playwright](https://playwright.dev/) + Chromium |
| **Linting / Formato** | [Ruff](https://docs.astral.sh/ruff/) |
| **Pre-commit** | [pre-commit](https://pre-commit.com) |
| **Revisión de código con IA** | [GGA](https://github.com/Gentleman-Programming/gentleman-guardian-angel) (`gga` + `.gga`) |
| **CI/CD** | [GitHub Actions](.github/workflows/ci.yml) |
| **Diagramas de arquitectura** | [Archify](https://github.com/tt-a1i/archify) (HTML interactivo en `docs/`) |
| **Dependencias automáticas** | [Dependabot](.github/dependabot.yml) |

> ⚠️ **Regla dura:** toda gestión de dependencias y entornos pasa por `uv`. Está
> **prohibido** `pip` y `requirements.txt`.

## 4. Estructura del repositorio

```text
deteccion-imagenes-antifraude/
├── src/deteccion_imagenes_antifraude/  # código del paquete (src-layout)
│   ├── api/                 # FastAPI: app, routers, DTOs y dependencias
│   ├── domain/              # entidades, enums, permisos y errores (sin I/O)
│   ├── repositories/        # acceso a datos (SQLite), incluido analytics_repository
│   ├── services/            # casos de uso: análisis, auth, casos, reportes, tablero y analítica
│   ├── infrastructure/      # storage de evidencia y correo SMTP
│   ├── db/                  # conexión y migraciones SQL versionadas
│   ├── web/                 # SPA vanilla (HTML, CSS, JS y vendor de visualización)
│   ├── container.py         # raíz de composición (inyección manual)
│   ├── heatmap.py           # colorización del mapa de saliencia
│   ├── settings.py          # configuración de la plataforma
│   ├── report.py            # constructor de PDF
│   └── web.py               # entrada ASGI histórica (`app`)
├── tests/                   # pruebas (pytest)
├── scripts/                 # arnés de exactitud y benchmark
├── specs/                   # especificaciones y planes (Spec-Kit)
├── docs/                    # documentación, ADRs e investigación
├── .github/                 # gobernanza (PR/issue templates, CI, Dependabot, labels)
├── .opencode/rules/         # reglas para agentes (tgrep)
├── AGENTS.md                # contexto para agentes LLM
├── CONSTITUTION.md          # este archivo — verdad central
├── README.md                # puerta de entrada pública
├── CONTRIBUTING.md          # guía de contribución
├── CODE_OF_CONDUCT.md       # código de conducta
├── Makefile                 # automatización de tareas
├── pyproject.toml           # metadatos y dependencias (uv)
├── uv.lock                  # lockfile determinista (versionado)
├── .python-version          # versión de Python fijada
└── .pre-commit-config.yaml  # hooks de calidad
```

### Dependencias entre capas

`api → services → repositories/domain`, y `services → infrastructure`. Ninguna capa
externa importa `api`; el dominio no importa FastAPI ni SQLite. La raíz de composición
(`container.py`) es el único lugar donde se construyen los objetos concretos.

## 5. Convenciones de código

- **Estilo:** [PEP 8](https://peps.python.org/pep-0008/) y [PEP 257](https://peps.python.org/pep-0257/),
  impuesto por **Ruff** (`line-length = 100`, comillas dobles).
- **Tipado:** anotaciones en funciones y firmas públicas.
- **Nomenclatura:** `snake_case` (funciones/variables), `PascalCase` (clases),
  `UPPER_CASE` (constantes).
- **Docstrings:** en módulos, clases y funciones públicas.
- **Pruebas:** `pytest` con el patrón **AAA** (*Arrange · Act · Assert*).
- **E2E de interfaz:** Playwright + Chromium sobre la SPA servida por uvicorn; cada
  prueba falla ante errores de JavaScript, consola o respuestas HTTP 4xx/5xx.
- **Idioma:** UI, comentarios y commits en español; identificadores de código en inglés.
- **Reglas propias:**
  - Toda inferencia devuelve un **score en `[0, 1]`**, una etiqueta y la **versión del
    modelo**; nunca solo un booleano.
  - El score **nunca** dispara acciones irreversibles: la decisión final es humana.
  - Cada resultado se persiste con metadatos auditables (hash de imagen, modelo, umbral,
    timestamp).
  - Los datos de entrada no se versionan; las pruebas usan *fixtures* sintéticos.
  - **Explicabilidad honesta:** la explicación solo usa score, umbral, confianza,
    metadatos, forense y detectores. Nunca se inventan hallazgos (p. ej. texturas
    sintéticas) que las señales no respalden.
  - **Autorización centralizada:** los permisos viven en `domain/permissions.py`; la API
    los aplica con `require(...)` y la UI los oculta con la misma matriz.
  - **Flujo de casos:** analista clasifica y cierra o escala con nota; supervisor
    clasifica y cierra; todo cierre queda pendiente de validación del auditor, quien
    confirma (cierre definitivo) o devuelve con motivo. Soporte TI solo ingesta y
    asigna a analistas. Cada acción se registra con actor, fecha y detalle.
  - **Seguridad verificable:** ingesta (bytes, formato real y tope de 40 MP), sesión,
    evidencia (`private, no-store`), secretos (`0600`) y CORS tienen prueba; los
    hallazgos y riesgos residuales viven en `docs/seguridad/`.
  - **Persistencia:** SQLite con migraciones SQL versionadas; prohibido crear tablas
    ad-hoc desde el código de aplicación. La evidencia vive en `.deteccion/cases/`
    (ignorada por Git).

## 6. Calidad y automatización

| Herramienta | Rol | Comando |
|-------------|-----|---------|
| `uv` | Entornos y dependencias | `uv sync` |
| Ruff | Lint + formato | `make lint` / `make format` |
| `pytest` | Pruebas | `make test` |
| Playwright + Chromium | Pruebas E2E de la SPA | `make test-e2e` |
| `pre-commit` | Hooks antes de cada commit | `make pre-commit` |
| GGA (`gga`) | Revisión del diff staged contra `AGENTS.md` con IA | `gga run` |
| GitHub Actions | CI (pre-commit, Ruff y pytest; E2E en job dedicado) | `.github/workflows/ci.yml` |

Comandos disponibles (`make`):

| Comando | Descripción |
|---------|-------------|
| `make dev` | Sincroniza el entorno e instala hooks de pre-commit. |
| `make check` | Lint + formato + pruebas. |
| `make test-e2e` | Pruebas E2E de la SPA con Chromium/Playwright. |
| `make shots` | Capturas E2E de todas las vistas (escritorio y móvil) en `.deteccion/qa/`. |
| `make serve` | Levanta la plataforma en `http://127.0.0.1:8000`. |
| `make serve PORT=8080` | Levanta la plataforma en otro puerto. |
| `make run IMAGEN=...` | Evalúa una imagen por CLI. |

- Ningún commit se salta los hooks (`--no-verify` está prohibido salvo causa justificada y documentada).
- La **CI debe estar en verde** antes de fusionar un Pull Request.
- Toda dependencia nueva entra con `uv add` / `uv add --dev` (nunca editando `uv.lock` a mano).
- **GGA es una herramienta de sistema, no una dependencia Python.** Se instala aparte
  (ver `AGENTS.md`); el hook `gga` vive en `.pre-commit-config.yaml` y requiere `gga`
  en el `PATH` (en Windows, Git Bash). El provider y el modelo se configuran en `.gga`.

## 7. Repositorio y Git

- **Remoto (SSH):** `git@github.com:robertoalebaez-87/deteccion-imagenes-antifraude.git`
- **Rama principal:** `main`
- **Estrategia de ramas:** `feat/...`, `fix/...`, `docs/...`, `refactor/...`, `test/...`, `chore/...`; integración vía Pull Request.
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/) —
  `feat:`, `fix:`, `docs:`, `refactor:`, `style:`, `test:`, `chore:`.
- **Identidad git:** se resuelve por carpeta vía `includeIf` (ver §11).

## 8. Flujo diario (commit + push)

```bash
# 1. Ver cambios
git status

# 2. Verificación completa (lint + formato + pruebas)
make check

# 3. Agregar y commitear (los hooks se ejecutan solos)
git add -A
git commit -m "tipo: mensaje descriptivo"

# 4. Subir a GitHub
git push
```

## 9. Historial de decisiones técnicas

| Fecha | Decisión | Motivo |
|-------|----------|--------|
| 2026-11-30 | Adoptar `uv` como gestor único de entornos y dependencias | Reproducibilidad; prohibido `pip`/`requirements.txt` |
| 2026-11-30 | Adoptar Ruff (lint + formato) y pre-commit | Calidad automatizada antes de cada commit |
| 2026-11-30 | Adoptar Conventional Commits | Historial legible y automatizable |
| 2026-11-30 | Adoptar licencia MIT y `CONSTITUTION.md` como fuente única de verdad | Claridad legal y operativa |
| 2026-11-30 | Salida = score auditable + revisión humana (no veredicto automático) | Reduce falsos positivos y garantiza trazabilidad antifraude |
| 2026-12-04 | CLI `evaluate` con salida `text`/`json` y códigos `0/2/3/4` | Integración legible y consumible por herramientas (FR-006, FR-009) |
| 2026-12-04 | Registro auditable JSONL append-only con `flush`+`fsync` y reconstrucción tolerante | Garantiza auditoría antes de reportar y tolera escrituras truncadas (FR-005, FR-010) |
| 2026-12-04 | Respaldo externo *opt-in* deshabilitado por defecto | Evita enviar imágenes a terceros sin consentimiento explícito (FR-011) |
| 2026-12-04 | Configuración TOML + entorno con precedencia CLI > entorno > TOML > defaults | Umbral y retención configurables con política clara (FR-004, Q1, Q3) |
| 2026-12-05 | Nombrar el umbral de decisión como **tau (umbral)**; flag `--tau` (alias `--threshold`) y default `0.5` | Terminología explícita y validada contra la card de `king1oo1/deepfake-model` (veredicto `fake` si `fake_prob > 50%`) |
| 2026-12-05 | Adoptar GGA como revisor de IA de los archivos staged, integrado en pre-commit | Detecta desviaciones de `AGENTS.md` antes del commit; el hook bloquea si el modelo reporta `FAILED` |
| 2026-12-06 | Plataforma empresarial sobre el MVP: casos, auditoría, tablero, reportes, roles y API REST | El piloto necesitaba operación real con trazabilidad y revisión humana |
| 2026-12-06 | Persistencia SQLite con migraciones SQL versionadas (sin ORM) | Cero dependencias nuevas, esquema explícito y auditable |
| 2026-12-06 | Autenticación JWT HS256 en cookie HttpOnly + Bearer opcional | Protege la UI y permite integraciones sin exponer el token al JavaScript |
| 2026-12-06 | Detectores conectables con contrato `Detector` y estados honestos (`not_available`) | Permite añadir face swap/deepfake sin cambiar API ni UI, sin inventar evidencia |
| 2026-12-06 | SPA vanilla con módulos ES y gráficos SVG propios | Evita toolchain de frontend y mantiene el despliegue en un solo proceso |
| 2026-12-08 | Estados `audit` y reapertura con permisos `cases:audit`/`cases:reopen`, motivo obligatorio y evento auditable | Permite escalar dudas al auditor y corregir cierres sin perder trazabilidad |
| 2026-12-08 | Visor de evidencia con la foto limpia y mapa de calor a demanda (0 % inicial) | La imagen original no queda tapada; el calor se revela con el control de intensidad |
| 2026-12-08 | Adoptar `king1oo1/deepfake-model` (Apache-2.0) como modelo base Real/Fake | Modelo preentrenado con licencia permisiva, compatible con `transformers` + PyTorch |
| 2026-12-11 | Cadena de revisión de tres niveles (analista → supervisor → auditor), asignación obligatoria y nota obligatoria en cada escalación | El caso nace asignado y solo avanza en orden; el auditor cierra y solo administración reabre |
| 2026-12-11 | Flujo de gestión de casos: clasificación humana obligatoria (Real/Fake) al cerrar, validación final del auditor (confirmar = cierre definitivo; rechazar = devolución motivada) y rol Soporte TI limitado a ingesta y asignación de analistas | El requerimiento funcional separa la decisión de revisión de la autoridad final del auditor y ordena la participación por roles |
| 2026-12-11 | Ingesta de evidencia por URL con defensa SSRF (solo http/https, bloqueo de loopback/redes privadas/reservadas, conexión fijada a la IP validada, timeout y límite), hash SHA-256 y detección de duplicados con confirmación explícita | Evita descargar evidencias a mano y fortalece la trazabilidad antifraude sin abrir superficies de red internas |
| 2026-12-12 | Observaciones editables con rastro auditable (autor o administración), SLA configurable con semáforo y tablero por responsable, cola inteligente (riesgo → antigüedad → score) y Grad-CAM con vista comparativa original/procesada/mapa | La operación necesita medir tiempos, ordenar el trabajo y explicar la priorización sin afirmar fraude |
| 2026-12-12 | pHash de 64 bits para similitud visual (distancia de Hamming, sin N+1), metadatos de cámara/dispositivo, alertas forenses agregadas y reporte PDF con identificación digital y evidencias relacionadas | Detectar reutilización y cambios menores sin depender de la igualdad exacta del SHA-256, manteniendo la decisión en el analista |
| 2026-12-12 | Capa de inteligencia operativa (`/api/analytics/*`) con agregados SQL, filtros compartidos y exportación PDF/Excel/CSV; ECharts, ApexCharts y Plotly alojados en `web/vendor/` | Dashboards multipágina tipo Power BI/Fabric sin CDNs (CSP `script-src 'self'`), sin build step y sin ceder la decisión al modelo |
| 2026-12-13 | Endurecimiento operativo: revisión fija del modelo, umbral calibrado como fuente única, revocación JWT, purga por retención, cadena de hashes de auditoría, defensa CSRF por origen y lectura acotada de subidas | Reduce cambios silenciosos del score, protege datos personales y hace verificable el historial sin alterar el flujo de decisión humana |
| 2026-12-13 | MFA TOTP, listas de vigilancia, vinculación de casos, webhooks firmados con reintentos, exportación SIEM incremental y corrección ortográfica asistida en observaciones | Cierra brechas de seguridad, trazabilidad e integración, y mejora la calidad del registro humano sin cederle la decisión al modelo |
| 2026-12-13 | Lotes de análisis asíncronos con jobs persistidos y recuperación al reinicio; métricas del modelo separadas por fuente y lectura de la evaluación congelada | Evita timeouts en lotes de 20 imágenes y hace explícita la diferencia entre modelo local, respaldo externo y desempeño publicado |
| 2026-12-13 | API versionada `/api/v1` con contrato delgado (`PrediccionResponse`/`SaludResponse`); `/api` se mantiene por compatibilidad | Separa el contrato para consumidores externos del contrato rico de la plataforma y aplica la regla "si cambia el contrato, cambia la versión" |
| 2026-12-14 | Analítica de calidad por revisor (kappa, anulaciones, baja confianza, validación del auditor), intervalos bootstrap y ECE/Brier del score; detección de C2PA y de fechas EXIF inconsistentes | La decisión es humana: hay que medir la referencia, no solo el modelo, y evitar conclusiones con muestras pequeñas |
| 2026-12-14 | OCR documental opcional (extra `document`, RapidOCR/ONNX) como detector de consistencia: totales contradictorios, fechas futuras, campos repetidos y montos ilegibles; el texto completo no se persiste | Convierte documentos editados en indicios concretos sin frenar la instalación base ni exponer datos personales |
| 2026-12-14 | Guardia de red compartida (`infrastructure/net_guard.py`) para ingesta por URL y webhooks salientes; umbral operativo único expuesto en `/api/capabilities` con aviso al arrancar si difiere del congelado; métricas congeladas marcadas como muestra insuficiente con menos de 30 casos | Cierra el SSRF de los webhooks, evita interpretar 3 casos como desempeño del modelo y elimina el `0.5` hardcodeado de la analítica |
| 2026-12-14 | Asistente de revisión con contrato `AiCapability`: capacidades deterministas con citas y proveedor Ollama **opcional** local (`none` por defecto); `draft_note` solo redacta un borrador que el humano aplica | La IA debe explicar y asistir sin decidir ni enviar datos fuera del equipo, y la plataforma sigue funcionando sin modelo de lenguaje |
| 2026-12-14 | Búsqueda semántica local con embeddings de Ollama **opcionales**, vectores en SQLite y reindexación incremental por hash del documento | Recupera casos por significado sin servicios externos ni servidor vectorial, y se degrada honestamente cuando no hay proveedor |

## 10. Notas y tareas pendientes

- [x] Definir el modelo base y el pipeline de inferencia.
- [x] Implementar la CLI/API de scoring auditable.
- [ ] Calibrar umbrales y métricas (ROC-AUC, precisión/recall) sobre el conjunto de referencia.
- [x] Añadir *fixtures* sintéticos y pruebas de inferencia.
- [x] Ejecutar la auditoría de seguridad y fijar los controles con pruebas
  (`docs/seguridad/2026-12-08-auditoria.md`).
- [x] Generar el diagrama de arquitectura con Archify (`docs/arquitectura.html` y
  `docs/arquitectura.json`).
- [ ] Publicar en GitHub y proteger `main` (GitHub Pages ya publica el sitio; queda
  habilitar la regla de protección de rama sobre `main`).

## 11. Configuración local (no trackear)

> Configuración específica de la máquina local. **NO incluir en commits.**

La identidad Git automática está configurada **por carpeta** con `includeIf`:

```ini
# ~/.gitconfig
[includeIf "gitdir/i:C:/Users/Papito/Desktop/deteccion-imagenes-antifraude/"]
    path = C:/Users/Papito/.gitconfig-personal
```

```ini
# ~/.gitconfig-personal
[user]
    name = Roberto
    email = roberto_ale.baez@uaovirtual.edu.co
[core]
    sshCommand = ssh -i C:/Users/Papito/.ssh/id_ed25519 -o IdentitiesOnly=yes
```

La llave pública `~/.ssh/id_ed25519.pub` debe registrarse en GitHub (Settings → SSH and
GPG keys → New SSH key). Guía completa (macOS/Windows) en el skill `jan-project-standard`
→ `references/git-identity.md`.
