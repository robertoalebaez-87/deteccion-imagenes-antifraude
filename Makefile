# =============================================================================
# Deteccion Imagenes Antifraude — automatización de tareas
# =============================================================================

SHELL := /bin/bash

# En Windows, make debe ejecutar las recetas con Git Bash (rm, find, grep).
ifeq ($(OS),Windows_NT)
  ifneq ($(wildcard C:/PROGRA~1/Git/bin/bash.exe),)
    SHELL := C:/PROGRA~1/Git/bin/bash.exe
  else
    SHELL := sh
  endif
endif

PORT ?= 8000

# Dataset y evaluacion (US-05 / US-06)
DATASET ?= data/raw
PROCESSED ?= data/processed
MANIFEST ?= data/splits_manifest.json
SCORES ?=
SCORES_OUT ?= data/scores.json
SCORES_ARGS ?=
THRESHOLD ?= config/threshold.yaml
REPORT ?= reports/test_frozen.json
SPLIT_ARGS ?=
EVAL_ARGS ?=

# Ingesta de datasets externos (OpenFake, GenImage, CIFAKE, ...)
REAL ?=
FAKE ?=
SOURCE ?=
IMPORT_ARGS ?=
IMPORT_OUTPUT ?= data/raw
IMPORT_MANIFEST ?= data/import_manifest.jsonl

.DEFAULT_GOAL := help
.PHONY: help install dev pre-commit-install pre-commit lint format format-check test test-e2e shots check build clean run serve serve-dev dataset import-dataset scores evaluate

help: ## Muestra esta ayuda
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Sincroniza el entorno virtual e instala dependencias
	uv sync

dev: install pre-commit-install ## Prepara el entorno de desarrollo (sync + hooks)

pre-commit-install: ## Instala los hooks de pre-commit en el repositorio local
	uv run pre-commit install

pre-commit: ## Ejecuta todos los hooks de pre-commit sobre el repositorio
	uv run pre-commit run --all-files

lint: ## Ejecuta Ruff (lint)
	uv run ruff check .

format: ## Formatea el código con Ruff
	uv run ruff format .

format-check: ## Verifica el formato sin modificarlo
	uv run ruff format --check .

test: ## Ejecuta las pruebas
	uv run pytest

test-e2e: ## Ejecuta las pruebas E2E de la SPA (Chromium/Playwright)
	uv run pytest tests/test_ui_e2e.py

shots: ## Genera capturas de todas las vistas para revisión visual (en .deteccion/qa)
	QA_SCREENSHOTS_DIR=.deteccion/qa uv run pytest tests/test_ui_e2e.py -q

check: lint format-check test ## Verificación completa (lint + formato + pruebas)

build: ## Construye el paquete (sdist + wheel)
	uv build

run: ## Evalua una imagen por nombre (make run IMAGEN=foto_local.jpg)
	uv run deteccion-imagenes-antifraude evaluate "$(IMAGEN)"

serve: ## Levanta la plataforma web (make serve PORT=8000)
	uv run uvicorn deteccion_imagenes_antifraude.web:app --host 127.0.0.1 --port $(PORT)

serve-dev: ## Levanta la plataforma con recarga automatica
	uv run uvicorn deteccion_imagenes_antifraude.web:app --host 127.0.0.1 --port $(PORT) --reload

dataset: ## Estandariza y divide Real/Fake en val/test (make dataset DATASET=data/raw)
	uv run python scripts/split_dataset.py --input "$(DATASET)" --output-dir "$(PROCESSED)" --manifest "$(MANIFEST)" $(SPLIT_ARGS)

import-dataset: ## Importa un dataset externo (make import-dataset REAL=... FAKE=... SOURCE=...)
	@test -n "$(REAL)" -a -n "$(FAKE)" -a -n "$(SOURCE)" || { printf 'Faltan REAL/FAKE/SOURCE. Ej.: make import-dataset REAL=datos/real FAKE=datos/fake SOURCE=cifake\n' >&2; exit 2; }
	uv run python scripts/import_dataset.py --real-dir "$(REAL)" --fake-dir "$(FAKE)" --source "$(SOURCE)" --output "$(IMPORT_OUTPUT)" --manifest "$(IMPORT_MANIFEST)" $(IMPORT_ARGS)

scores: ## Calcula scores.json desde el manifiesto (make scores SCORES_OUT=data/scores.json)
	uv run python scripts/score_manifest.py --manifest "$(MANIFEST)" --output "$(SCORES_OUT)" $(SCORES_ARGS)

evaluate: ## Calibra el umbral en val y evalua test (make evaluate SCORES=data/scores.json)
	@test -n "$(SCORES)" || { printf 'Falta SCORES: JSON sha256 -> score. Ej.: make evaluate SCORES=data/scores.json\n' >&2; exit 2; }
	uv run python scripts/evaluate.py --manifest "$(MANIFEST)" --config "$(THRESHOLD)" --report "$(REPORT)" --scores "$(SCORES)" $(EVAL_ARGS)

clean: ## Limpia cachés y artefactos
	rm -rf .pytest_cache .ruff_cache .mypy_cache dist build htmlcov .coverage
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
