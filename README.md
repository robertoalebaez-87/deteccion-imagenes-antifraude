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

**Deteccion Imagenes Antifraude** es un paquete en Python que clasifica imágenes como
**reales** o **falsas** (generadas o manipuladas) y devuelve un **score auditable** —con
metadatos y evidencia— pensado para **priorizar la revisión humana** en procesos antifraude.
No emite un veredicto automático: el analista conserva la decisión final.

> 📘 La verdad técnica central —stack, decisiones, convenciones y flujo— vive en
> [`CONSTITUTION.md`](./CONSTITUTION.md). Es de lectura obligatoria antes de contribuir.

## 📑 Tabla de contenidos

- [Descripción general](#-descripción-general)
- [Estado del proyecto](#-estado-del-proyecto)
- [Stack tecnológico](#-stack-tecnológico)
- [Primeros pasos](#-primeros-pasos)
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

## 🛠️ Stack tecnológico

| Categoría | Tecnología |
|-----------|------------|
| **Lenguaje** | Python 3.13+ |
| **Gestor de paquetes** | [`uv`](https://docs.astral.sh/uv/) |
| **Build backend** | `uv_build` (src-layout) |
| **Testing** | [`pytest`](https://docs.pytest.org/) |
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

### Verificación

```bash
make check   # lint + formato + pruebas
```

> ⚠️ **Regla del proyecto:** toda gestión de dependencias y entornos pasa por `uv`.
> Está **prohibido** `pip` y `requirements.txt`.

## 🖥️ Uso de la CLI

Evalúa una imagen y obtén un score auditable (no bloquea ni sanciona: solo prioriza la revisión):

```bash
uv run deteccion-imagenes-antifraude evaluate ./muestra.jpg
uv run deteccion-imagenes-antifraude evaluate ./muestra.png --format json
uv run deteccion-imagenes-antifraude evaluate ./muestra.webp --tau 0.7
```

Configura `image_dir` (en `.deteccion/config.toml` o `DETECCION_IMAGE_DIR`) para evaluar con solo el
nombre, o usa el atajo `make run IMAGEN=foto_local.jpg`.

La salida en texto es un reporte con veredicto, confianza y porcentajes Real/Fake; el `score` en
`[0,1]`, el modelo, el **tau (umbral)** y la línea del registro auditable (`./.deteccion/audit.jsonl`)
se exponen con `--format json`. El tau (umbral) es ajustable (`--tau`, alias `--threshold`, o
`DETECCION_THRESHOLD` / TOML). Códigos de salida: `0` éxito, `2` entrada inválida, `3` fuentes no
disponibles, `4` error de configuración. El respaldo externo es **opt-in** (`--allow-external`).
Guía completa: [`docs/uso-cli.md`](./docs/uso-cli.md).

## ✅ Calidad y automatización

| Herramienta | Rol |
|-------------|-----|
| [`uv`](https://docs.astral.sh/uv/) | Entornos, dependencias y lockfile determinista. |
| [Ruff](https://docs.astral.sh/ruff/) | Lint y formato. |
| [pre-commit](https://pre-commit.com) | Hooks antes de cada commit. |
| [pytest](https://docs.pytest.org/) | Pruebas unitarias. |

| Comando | Descripción |
|---------|-------------|
| `make help` | Lista los objetivos disponibles. |
| `make dev` | `uv sync` + instala los hooks de pre-commit. |
| `make check` | Verificación completa (lint + formato + pruebas). |
| `make lint` / `make format` | Ruff. |
| `make test` | `pytest`. |
| `make run` | Evalúa una imagen por nombre (`make run IMAGEN=foto_local.jpg`). |
| `make build` | Construye el paquete (sdist + wheel). |

## 🗺️ Arquitectura del proyecto

Mapa de arquitectura interactivo (autocontenido, generado con [Archify](https://github.com/tt-a1i/archify)).
Ábrelo en el navegador: `docs/arquitectura.html`.

<!-- Reemplaza esta línea cuando generes el diagrama real:
[![Arquitectura del proyecto (tema oscuro)](docs/arquitectura.visual-check.2048x1320.dark.png)](docs/arquitectura.html)
-->

> Genera/actualiza con: `npx skills add tt-a1i/archify -g` y luego
> `node bin/archify.mjs deliver architecture docs/arquitectura.json docs/arquitectura.html --quality showcase`.
> El JSON es la fuente versionada; el HTML no se edita a mano.

## 📂 Estructura del repositorio

```text
deteccion-imagenes-antifraude/
├── src/deteccion_imagenes_antifraude/   # código del paquete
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
