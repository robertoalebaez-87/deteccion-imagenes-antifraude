<div align="center">

# Deteccion Imagenes Antifraude

**Proyecto para reconocimiento de imagenes Real/Fake, que entrega un score auditable con revision humana en antifraude**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/actions/workflows/ci.yml/badge.svg)](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/actions/workflows/ci.yml)
[![Managed with uv](https://img.shields.io/badge/managed%20with-uv-de5fe9.svg)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=precommit&logoColor=white)](./.pre-commit-config.yaml)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-fe5196.svg)](https://conventionalcommits.org)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](./CONTRIBUTING.md)

</div>

---

## 📖 Descripción general

**Deteccion Imagenes Antifraude** es una plataforma en Python que clasifica imágenes como
**reales** o **falsas** (generadas o manipuladas) y devuelve un **score auditable** —con
metadatos y evidencia— pensado para **priorizar la revisión humana** en procesos antifraude.
No emite un veredicto automático: el analista conserva la decisión final.

Sobre ese motor, el proyecto incluye una **plataforma operativa** con casos, historial
inmutable, tablero ejecutivo, explicabilidad, reportes PDF, envío por correo, roles y una
API REST documentada.

> 📘 La verdad técnica central —stack, decisiones, convenciones y flujo— vive en
> [`CONSTITUTION.md`](./CONSTITUTION.md). Es de lectura obligatoria antes de contribuir.

> 🌐 **Documentación publicada:** <https://robertoalebaez-87.github.io/deteccion-imagenes-antifraude/>

## 📑 Tabla de contenidos

- [Descripción general](#-descripción-general)
- [Estado del proyecto](#-estado-del-proyecto)
- [Stack tecnológico](#-stack-tecnológico)
- [Primeros pasos](#-primeros-pasos)
- [Plataforma web](#-plataforma-web)
- [Uso de la CLI](#-uso-de-la-cli)
- [Calidad y automatización](#-calidad-y-automatización)
- [Arquitectura del proyecto](#-arquitectura-del-proyecto)
- [Estructura del repositorio](#-estructura-del-repositorio)
- [Flujo de trabajo y contribución](#-flujo-de-trabajo-y-contribución)
- [Licencia](#-licencia)

## 🚧 Estado del proyecto

| Área | Estado |
|------|:------:|
| Estructura del repositorio y entorno (`uv`) | ✅ |
| Constitución técnica y gobernanza | ✅ |
| Primera funcionalidad (evaluación Real/Fake) | ✅ |
| Suite de pruebas | ✅ |
| Casos, auditoría, tablero y reportes | ✅ |
| Roles, autenticación y API REST | ✅ |
| Interfaz web responsive | ✅ |
| Documentación publicada (GitHub Pages) | ✅ |

## 🛠️ Stack tecnológico

| Categoría | Tecnología |
|-----------|------------|
| **Lenguaje** | Python 3.13+ |
| **Gestor de paquetes** | [`uv`](https://docs.astral.sh/uv/) |
| **Build backend** | `uv_build` (src-layout) |
| **API** | [FastAPI](https://fastapi.tiangolo.com/) + Uvicorn |
| **Persistencia** | SQLite (`sqlite3`) con migraciones SQL versionadas |
| **Autenticación** | PyJWT (HS256) + cookie HttpOnly; `scrypt` para contraseñas |
| **Reportes** | `fpdf2` + SMTP |
| **Frontend** | SPA vanilla (ES modules, SVG, CSS) |
| **Testing** | [`pytest`](https://docs.pytest.org/) |
| **E2E de interfaz** | [Playwright](https://playwright.dev/) + Chromium |
| **Linting / Formato** | [Ruff](https://docs.astral.sh/ruff/) |
| **Pre-commit** | [pre-commit](https://pre-commit.com) |
| **CI/CD** | [GitHub Actions](.github/workflows/ci.yml) |

## 🚀 Primeros pasos

### Requisitos previos

- [Python 3.13+](https://www.python.org/downloads/)
- [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
- [Git](https://git-scm.com/)

### Instalación

```bash
git clone git@github.com:robertoalebaez-87/deteccion-imagenes-antifraude.git
cd deteccion-imagenes-antifraude

uv sync
uv run pre-commit install   # equivalente a: make dev
```

Extras opcionales: `uv sync --extra external` (respaldo MaaS) y
`uv sync --extra document` (OCR documental con RapidOCR/ONNX).

### Verificación

```bash
make check   # lint + formato + pruebas
```

> ⚠️ **Regla del proyecto:** toda gestión de dependencias y entornos pasa por `uv`.
> Está **prohibido** `pip` y `requirements.txt`.

## 🌐 Plataforma web

Levanta la aplicación completa (API + interfaz + migraciones automáticas):

```bash
make serve              # http://127.0.0.1:8000
make serve PORT=8080    # otro puerto
```

La primera ejecución crea la base SQLite, aplica las migraciones y siembra la cuenta
inicial:

| Campo | Valor inicial |
|-------|---------------|
| Correo | `admin@antifraude.local` |
| Contraseña | `Antifraude2026!` |

> Cambia la contraseña en el primer ingreso. La cuenta se crea solo si no existe y queda
> marcada con `must_change_password=true`.

### Qué incluye

- **Casos:** bandeja filtrable, detalle con evidencia, mapa de calor, notas e historial.
- **Ingesta de evidencia:** archivo local o URL http(s) con protección anti-SSRF, hash
  SHA-256, trazabilidad del origen y advertencia de duplicados.
- **Auditoría:** registro inmutable de análisis, transiciones, comentarios y envíos.
- **Tablero:** KPIs, actividad diaria, semáforo de riesgo y distribución del score.
- **Inteligencia operativa (BI):** tableros multipágina (Resumen, Operación, Riesgo,
  Auditoría, Analítica IA, Casos y Tendencias) con filtros globales, tema claro/oscuro,
  drill-through, exportación PNG y reportes ejecutivos PDF/Excel/CSV. El score prioriza;
  la decisión sigue siendo humana.
- **Explicabilidad:** factores y señales derivados del score, metadatos y forense; nunca
  se inventan hallazgos. Los detectores no disponibles se declaran como tales.
- **Consistencia documental (OCR):** con el extra `document` se reconoce el texto y se buscan
  totales contradictorios, fechas futuras, campos repetidos con valores distintos o montos
  ilegibles. Sin el extra el detector se declara no disponible; el texto completo nunca se
  persiste, solo los indicios.
- **Reportes:** PDF profesional y envío por correo con evidencia adjunta (si hay SMTP).
- **Roles:** Soporte TI (ingesta y asignación a analistas), Analista → Supervisor →
  Auditor, con asignación obligatoria, clasificación humana Real/Fake al cerrar,
  validación final del auditor y permisos centralizados.
- **API REST:** Swagger en `/api/docs`, ReDoc en `/api/redoc` y OpenAPI en
  `/api/openapi.json`.
- **Lotes asíncronos:** `POST /api/analyze/batch/async` devuelve un `job_id` y el progreso se
  consulta en `GET /api/analyze/jobs/{job_id}`. Los lotes interrumpidos por un reinicio se
  marcan como fallidos.
- **Analítica del modelo:** matriz de confusión y calibración con referencia humana, desempeño
  separado por fuente (local/externo) y lectura de `reports/test_frozen.json` cuando se publica.
- **Calidad de la referencia humana:** por revisor, acuerdo con el modelo, kappa de Cohen,
  anulaciones, baja confianza, validación del auditor y tiempo medio de decisión.
- **Incertidumbre visible:** intervalos bootstrap al 95 % para exactitud, exhaustividad,
  precisión y FPR, más ECE y Brier de la calibración del score.
- **Procedencia:** detección de credenciales C2PA y alerta cuando las fechas EXIF de captura
  y modificación no coinciden.
- **Compatibilidad:** se conservan `/predict`, `/predict/batch`, `/metrics`, `/cases`,
  `/notes`, `/report/pdf` y `/audit/export` (ahora autenticados).

### Configuración

Copia [`.env.example`](./.env.example) como `.env` y ajusta las variables
`DETECCION_*`; la aplicación carga el archivo automáticamente sin sobreescribir el
entorno. Los datos locales (base, evidencia y secreto JWT) viven en `.deteccion/`,
ignorado por Git. La referencia completa está en
[`docs/arquitectura-plataforma.md`](./docs/arquitectura-plataforma.md).

## 🖥️ Uso de la CLI

Evalúa una imagen y obtén un score auditable (no bloquea ni sanciona: solo prioriza la revisión):

```bash
uv run deteccion-imagenes-antifraude evaluate ./muestra.jpg
uv run deteccion-imagenes-antifraude evaluate ./muestra.png --format json
uv run deteccion-imagenes-antifraude evaluate ./muestra.webp --tau 0.7
```

Mantenimiento y trazabilidad:

```bash
uv run deteccion-imagenes-antifraude purge          # simula la purga por retención
uv run deteccion-imagenes-antifraude purge --apply  # elimina evidencias vencidas
uv run deteccion-imagenes-antifraude verify-audit   # verifica la cadena de hashes
uv run deteccion-imagenes-antifraude deliver-webhooks --limit 100
```

Los webhooks salientes se administran en `/api/webhooks` (solo administración). Cada entrega
incluye `X-Antifraude-Event`, `X-Antifraude-Delivery` y `X-Antifraude-Signature`
(HMAC-SHA256 del cuerpo), con reintentos y backoff. Para integraciones de solo lectura, el
SIEM puede consumir `GET /api/audit/siem?since_id=<ultimo-id>` en NDJSON incremental.

Configura `image_dir` (en `.deteccion/config.toml` o `DETECCION_IMAGE_DIR`) para evaluar con solo el
nombre, o usa el atajo `make run IMAGEN=foto_local.jpg`.

La salida en texto es un reporte con veredicto, confianza y porcentajes Real/Fake; el `score` en
`[0,1]`, el modelo, el **tau (umbral)** y la línea del registro auditable (`./.deteccion/audit.jsonl`)
se exponen con `--format json`. El tau (umbral) es ajustable (`--tau`, alias `--threshold`, o
`DETECCION_THRESHOLD` / TOML). Códigos de salida: `0` éxito, `2` entrada inválida, `3` fuentes no
disponibles, `4` error de configuración. El respaldo externo es **opt-in** (`--allow-external`) y
requiere el extra `external` (`uv sync --extra external`); el OCR documental es otro extra
opcional (`uv sync --extra document`). La revisión del modelo se fija con
`DETECCION_MODEL_REVISION` para que el mismo binario produzca el mismo score.
Guía completa: [`docs/uso-cli.md`](./docs/uso-cli.md).

## ✅ Calidad y automatización

| Herramienta | Rol |
|-------------|-----|
| [`uv`](https://docs.astral.sh/uv/) | Entornos, dependencias y lockfile determinista. |
| [Ruff](https://docs.astral.sh/ruff/) | Lint y formato. |
| [pre-commit](https://pre-commit.com) | Hooks antes de cada commit. |
| [pytest](https://docs.pytest.org/) | Pruebas unitarias. |
| [Playwright](https://playwright.dev/) | Pruebas E2E de la interfaz con Chromium. |

| Comando | Descripción |
|---------|-------------|
| `make help` | Lista los objetivos disponibles. |
| `make dev` | `uv sync` + instala los hooks de pre-commit. |
| `make check` | Verificación completa (lint + formato + pruebas). |
| `make lint` / `make format` | Ruff. |
| `make test` | `pytest`. |
| `make test-e2e` | Pruebas E2E con Chromium/Playwright. |
| `make run` | Evalúa una imagen por nombre (`make run IMAGEN=foto_local.jpg`). |
| `make serve` | Levanta la plataforma web (`make serve PORT=8000`). |
| `make serve-dev` | Igual que `serve`, con recarga automática. |
| `make build` | Construye el paquete (sdist + wheel). |
| `make dataset` | Estandariza y divide `Real/Fake` en validación/test (`DATASET=data/raw`). |
| `make scores` | Calcula `scores.json` (`sha256 → score`) desde el manifiesto. |
| `make evaluate` | Calibra el umbral en validación y evalúa test (`SCORES=scores.json`). |

> `make dataset` acepta `DATASET` (entrada), `PROCESSED` y `MANIFEST`; `make scores`
> escribe `SCORES_OUT` (`data/scores.json` por defecto) y acepta `SCORES_ARGS`
> (`--resume`, `--limit`, `--skip-errors`); `make evaluate`
> exige `SCORES` (JSON `sha256 → score`) y acepta `THRESHOLD` y `REPORT`. Los argumentos
> adicionales se pasan con `SPLIT_ARGS` y `EVAL_ARGS`.

> La CI de GitHub Actions valida pre-commit, Ruff y la suite de pruebas, y ejecuta
> la suite E2E en un job dedicado con Chromium instalado y cacheado.

## 🗺️ Arquitectura del proyecto

Diagrama de componentes: la UI solo habla con la API; la API, con el integrador; el integrador, con los módulos.

```mermaid
flowchart LR
  UI["SPA vanilla<br/>web/ (HTML/CSS/JS)"]
  API["FastAPI<br/>api/ (routers + DTOs)"]
  SVC["Integrador<br/>services/analysis_service.py"]
  INF["Inferencia<br/>inference.py"]
  MOD["Módulos<br/>audit · scoring · heatmap · maas"]
  DB[("SQLite<br/>casos y auditoría")]
  EVI[["Evidencia<br/>.deteccion/cases"]]
  MAAS["MaaS remoto<br/>HTTPS"]

  UI -->|HTTP/JSON| API
  API --> SVC
  SVC --> INF
  INF --> MOD
  SVC --> DB
  SVC --> EVI
  INF -.->|respaldo| MAAS
```

Mapa de arquitectura interactivo (autocontenido, generado con [Archify](https://github.com/tt-a1i/archify)).
Ábrelo en el navegador local en `docs/arquitectura.html` o en línea:

- 🌐 **Diagrama publicado:** <https://robertoalebaez-87.github.io/deteccion-imagenes-antifraude/arquitectura.html>
- 📄 **Arquitectura por capas:** [`docs/arquitectura-plataforma.md`](./docs/arquitectura-plataforma.md)

> Regenera con: `npx skills add tt-a1i/archify -g` y luego
> `node bin/archify.mjs finalize architecture docs/arquitectura.json docs/arquitectura.html --quality showcase`.
> El JSON es la fuente versionada; el HTML no se edita a mano.

## 📂 Estructura del repositorio

```text
deteccion-imagenes-antifraude/
├── src/deteccion_imagenes_antifraude/   # código del paquete
│   ├── api/                             # FastAPI (routers, DTOs, dependencias)
│   ├── domain/                          # entidades, permisos, detectores, errores
│   ├── repositories/                    # acceso a SQLite
│   ├── services/                        # casos de uso y reglas de negocio
│   ├── infrastructure/                  # evidencia y correo SMTP
│   ├── db/                              # conexión y migraciones SQL
│   ├── web/                             # SPA (HTML, CSS, JS)
│   ├── container.py                     # raíz de composición
│   ├── settings.py                      # configuración de plataforma
│   └── report.py                        # constructor de PDF
├── tests/                              # pruebas
├── scripts/                            # arnés de exactitud y benchmark
├── specs/                              # especificaciones y planes (Spec-Kit)
├── docs/                               # documentación
├── CONSTITUTION.md                     # verdad central del proyecto
├── README.md                           # este archivo
├── CONTRIBUTING.md                     # guía de contribución
├── Makefile                            # automatización de tareas
├── pyproject.toml                      # metadatos y dependencias (uv)
└── uv.lock                             # lockfile determinista
```

## 🤝 Flujo de trabajo y contribución

> 📘 La guía completa está en [`CONTRIBUTING.md`](./CONTRIBUTING.md). Resumen:

1. Crea una rama: `git checkout -b feat/nombre-corto`.
2. Desarrolla y verifica: `make check`.
3. Commitea con [Conventional Commits](https://www.conventionalcommits.org/): `git commit -m "feat: ..."`.
4. Abre un Pull Request con la plantilla oficial.
5. Mantén `CONSTITUTION.md` actualizado ante cambios arquitectónicos o tecnológicos.

## 📄 Licencia

Distribuido bajo la [Licencia MIT](./LICENSE).

---

<div align="center">
<sub>Hecho con ❤️ por Roberto</sub>
</div>
