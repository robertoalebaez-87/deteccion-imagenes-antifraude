"""Evaluación E2E de la SPA con Chromium y Playwright.

Cubre la navegación por todas las vistas, el análisis de una imagen, el detalle
de un caso, filtros, exportación CSV, alta de usuarios y el menú responsive.
Cada prueba falla si el navegador registra un error de JavaScript, un error de
consola o una respuesta HTTP 4xx/5xx durante el flujo.

Requiere `uv run playwright install chromium`. Si el Chromium de Playwright no
está disponible, se usa Chrome o Edge del sistema (también basados en Chromium);
si no hay ninguno, las pruebas se omiten en lugar de fallar.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
import uvicorn
from PIL import Image

from deteccion_imagenes_antifraude.api.app import create_app
from deteccion_imagenes_antifraude.container import Container
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation, EvaluationOutcome
from deteccion_imagenes_antifraude.infrastructure.url_fetcher import UrlImageFetcher
from deteccion_imagenes_antifraude.settings import Settings

pytestmark = pytest.mark.e2e

_sync_api = pytest.importorskip("playwright.sync_api")
sync_playwright = _sync_api.sync_playwright
expect = _sync_api.expect

ADMIN_EMAIL = "admin@antifraude.local"
ADMIN_PASSWORD = "Antifraude2026!"
NEW_PASSWORD = "Auditoria2026!"
JWT_SECRET = "e2e-secret-1234567890-abcdefghijklmnop"

_HEADINGS = {
    "dashboard": "Pulso de la operación",
    "analyze": "Evaluar una imagen",
    "cases": "Bandeja de revisión",
    "audit": "Historial inmutable",
    "team": "Usuarios y roles",
    "watchlist": "Listas de vigilancia",
    "system": "Capacidades del despliegue",
    "bi": "Inteligencia de la operación",
    "operations": "Operación en tiempo real",
    "risk": "Mapa de riesgo y priorización",
    "model": "Analítica del modelo",
    "trends": "Tendencias y pronóstico",
    "timeline": "Trazabilidad y auditoría",
    "explorer": "Explorador avanzado",
}


# --------------------------------------------------------------------- dobles
def _fake_metadata(path: Path) -> dict[str, object]:
    return {
        "available": True,
        "width": 512,
        "height": 512,
        "megapixels": 0.26,
        "size_bytes": path.stat().st_size,
        "format": "PNG",
        "mode": "RGB",
        "exif_present": False,
        "gps_present": False,
        "icc_profile": False,
        "created_at": "2025-01-15T10:00:00",
        "software": ["Adobe Photoshop 25.0"],
        "generative_tools": [],
        "editing_tools": ["Adobe Photoshop 25.0"],
        "png_text": {},
        "suspicion_score": 0.42,
        "flags": [
            {
                "severity": "warning",
                "label": "Software de edición declarado",
                "detail": "El archivo declara Adobe Photoshop en sus metadatos.",
            }
        ],
    }


def _fake_forensics(path: Path) -> dict[str, object]:
    return {
        "available": True,
        "manipulation_index": 0.34,
        "ela": {"p99_difference": 12.5},
        "noise": {"inconsistency": 0.21},
        "regions": [],
    }


def _fake_saliency(path: Path) -> str:
    buffer = io.BytesIO()
    Image.new("RGBA", (96, 72), (143, 31, 43, 140)).save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _fake_evaluator(path: Path, config: Configuration) -> EvaluationOutcome:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return EvaluationOutcome(
        evaluation=Evaluation(
            image_hash=digest,
            label="fake",
            score=0.91,
            model_version="modelo-de-prueba",
            threshold=config.threshold,
            source="local",
            low_confidence=False,
            recommendation="review_priority",
            created_at=datetime.now(UTC),
            retention_days=365,
        ),
        audit_line=1,
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ------------------------------------------------------------------ servidor
@pytest.fixture(scope="module")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    tmp = tmp_path_factory.mktemp("e2e")
    settings = Settings(
        database_path=tmp / "antifraude.db",
        storage_dir=tmp / "cases",
        secret_file=tmp / "jwt.secret",
        jwt_secret=JWT_SECRET,
        admin_email=ADMIN_EMAIL,
        admin_password=ADMIN_PASSWORD,
        max_upload_bytes=2 * 1024 * 1024,
    )
    container = Container.build(
        settings,
        evaluator=_fake_evaluator,
        saliency=_fake_saliency,
        metadata_analyzer=_fake_metadata,
        forensics_analyzer=_fake_forensics,
        # Doble de prueba: el E2E usa un servidor de imágenes en loopback.
        # La política anti-SSRF real se prueba con el fetcher de producción en
        # tests/unit/test_url_fetcher.py.
        url_fetcher=UrlImageFetcher(
            max_bytes=settings.max_upload_bytes,
            timeout=5.0,
            address_allowed=lambda _address: True,
        ),
    )
    app = create_app(container=container)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("el servidor de pruebas no arrancó")
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_playwright() as playwright:
        instance = None
        for options in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
            try:
                instance = playwright.chromium.launch(**options)
                break
            except Exception:  # pragma: no cover - depende del entorno
                continue
        if instance is None:  # pragma: no cover - depende del entorno
            pytest.skip("Chromium no disponible en este equipo")
        yield instance
        instance.close()


@pytest.fixture(scope="module")
def page(browser: Any, base_url: str) -> Iterator[Any]:
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        locale="es-CO",
        accept_downloads=True,
    )
    current = context.new_page()
    _login(current, base_url)
    yield current
    context.close()


@pytest.fixture(autouse=True)
def _clean_modals(page: Any) -> Iterator[None]:
    """Cierra cualquier modal abierto si una prueba falla a mitad de flujo."""
    yield
    page.evaluate(
        "() => document.querySelectorAll('.modal-backdrop').forEach((node) => node.remove())"
    )


@pytest.fixture()
def browser_errors(page: Any) -> Iterator[list[str]]:
    """Captura errores de JavaScript, consola y respuestas HTTP fallidas."""
    errors: list[str] = []

    def on_pageerror(error: Any) -> None:
        errors.append(f"pageerror: {error}")

    def on_console(message: Any) -> None:
        if message.type == "error":
            errors.append(f"console: {message.text}")

    def on_response(response: Any) -> None:
        if response.status >= 400:
            errors.append(f"http {response.status}: {response.url}")

    page.on("pageerror", on_pageerror)
    page.on("console", on_console)
    page.on("response", on_response)
    yield errors
    page.remove_listener("pageerror", on_pageerror)
    page.remove_listener("console", on_console)
    page.remove_listener("response", on_response)


@pytest.fixture(scope="module")
def sample_image(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("evidencia") / "evidencia.png"
    Image.new("RGB", (320, 240), (90, 120, 150)).save(path)
    return path


class _ImageHandler(BaseHTTPRequestHandler):
    """Sirve una única imagen PNG para probar la ingesta por URL."""

    payload: bytes = b""

    def do_GET(self) -> None:
        if self.path != "/evidencia.png":
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)

    def log_message(self, *args: Any) -> None:
        return


@pytest.fixture(scope="module")
def image_server_url() -> Iterator[str]:
    buffer = io.BytesIO()
    Image.new("RGB", (96, 96), (12, 120, 70)).save(buffer, format="PNG")
    _ImageHandler.payload = buffer.getvalue()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ImageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


# ------------------------------------------------------------------ helpers
def _login_user(
    page: Any,
    base_url: str,
    email: str,
    password: str,
    new_password: str = NEW_PASSWORD,
) -> None:
    page.goto(base_url)
    page.fill("#login-form [name='email']", email)
    page.fill("#login-form [name='password']", password)
    page.click("#login-submit")
    page.wait_for_selector(".modal [data-save]", timeout=15_000)
    page.fill(".modal input[name='current']", password)
    page.fill(".modal input[name='next']", new_password)
    page.fill(".modal input[name='repeat']", new_password)
    page.click(".modal [data-save]")
    page.wait_for_selector(".modal", state="detached", timeout=15_000)
    page.wait_for_selector("#app:not([hidden])")


def _login(page: Any, base_url: str) -> None:
    _login_user(page, base_url, ADMIN_EMAIL, ADMIN_PASSWORD)


def _go(page: Any, base_url: str, route: str) -> None:
    if page.url.rstrip("/").endswith(f"#/{route}"):
        # Sin cambio de hash no hay re-render: recarga la SPA para aislar la prueba.
        page.reload()
        page.wait_for_selector("#app:not([hidden])")
    page.goto(f"{base_url}/#/{route}")
    # Margen amplio: en CI una vista con gráficos puede tardar en pintar.
    expect(page.locator("#view h1")).to_have_text(_HEADINGS[route], timeout=15_000)
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator(".toast--error")).to_have_count(0)
    if directory := os.environ.get("QA_SCREENSHOTS_DIR"):
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        width = page.viewport_size["width"]
        # Retira avisos efímeros y congela transiciones para una captura limpia.
        page.evaluate("() => document.querySelectorAll('.toast').forEach((node) => node.remove())")
        page.screenshot(
            path=str(target / f"{route}-{width}.png"),
            full_page=True,
            animations="disabled",
        )


def _open_case(page: Any, case_id: str) -> None:
    row = page.locator(f"[data-case='{case_id}']")
    expect(row).to_be_visible()
    row.click()
    expect(page.get_by_role("dialog", name="Detalle del caso")).to_be_visible()


_CASE_IMAGE_COUNTER = 0


def _unique_case_image(image: Path) -> Path:
    """Cada caso E2E usa bytes distintos: el servidor detecta duplicados por SHA-256."""
    global _CASE_IMAGE_COUNTER
    _CASE_IMAGE_COUNTER += 1
    if _CASE_IMAGE_COUNTER == 1:
        return image
    with Image.open(image) as source:
        variant = source.convert("RGB").copy()
    variant.putpixel((0, 0), (_CASE_IMAGE_COUNTER % 256, 11, 23))
    target = image.with_name(f"{image.stem}-{_CASE_IMAGE_COUNTER}{image.suffix}")
    variant.save(target)
    return target


def _csrf_headers(page: Any) -> dict[str, str]:
    """Cabecera CSRF para peticiones de API fuera del navegador."""
    cookies = page.context.cookies()
    token = next((item["value"] for item in cookies if item["name"] == "antifraude_csrf"), "")
    return {"X-CSRF-Token": token} if token else {}


def _create_case(page: Any, base_url: str, image: Path) -> str:
    _go(page, base_url, "analyze")
    page.set_input_files("[data-file]", str(_unique_case_image(image)))
    expect(page.locator("[data-preview]")).to_be_visible()
    expect(page.locator("[data-result] .result-score")).to_have_count(0)
    with page.expect_response(
        lambda response: response.url.endswith("/api/analyze") and response.request.method == "POST"
    ) as response_info:
        page.click("[data-run]")
    case_id = response_info.value.json()["case"]["id"]
    expect(page.locator("[data-result] .card__head h2")).to_have_text(case_id)
    gauge = page.locator("[data-result] [data-gauge] svg.gauge")
    expect(gauge).to_be_visible()
    # Medidor circular: riel completo centrado y marca del umbral.
    expect(gauge.locator("circle.gauge__track")).to_have_count(1)
    expect(gauge.locator(".gauge__threshold")).to_have_count(1)
    return case_id


def _close_modal(page: Any) -> None:
    page.click(".modal__close")
    page.wait_for_selector(".modal", state="detached")


# -------------------------------------------------------------------- pruebas
def test_todas_las_vistas_cargan_sin_errores(
    browser_errors: list[str], page: Any, base_url: str
) -> None:
    _go(page, base_url, "dashboard")

    # Alertas in-app: se abren, declaran el estado vacío y se cierran con Escape.
    page.click("#alerts-toggle")
    expect(page.locator("#alerts-menu")).to_be_visible()
    expect(page.locator("#alerts-menu")).to_contain_text("Sin alertas pendientes.")
    page.keyboard.press("Escape")
    expect(page.locator("#alerts-menu")).to_be_hidden()

    for route in (
        "dashboard",
        "analyze",
        "cases",
        "audit",
        "team",
        "system",
        "bi",
        "operations",
        "risk",
        "model",
        "trends",
        "timeline",
        "explorer",
    ):
        _go(page, base_url, route)

    _go(page, base_url, "model")
    expect(page.locator("[data-drift]")).to_contain_text("Deriva del score")

    assert browser_errors == [], "\n".join(browser_errors)


def test_analisis_crea_caso_y_abre_detalle(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    assert case_id.startswith("C-")

    page.locator("[data-result] [data-open]").first.click()
    expect(page.locator(".modal")).to_be_visible()
    expect(page.locator(".modal")).to_contain_text(case_id)
    _close_modal(page)

    assert browser_errors == [], "\n".join(browser_errors)


def test_mapa_de_calor_ajusta_intensidad_y_muestra_leyenda(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)

    viewer = page.locator("[data-result] [data-heatmap]")
    expect(viewer).to_be_visible()
    expect(viewer.locator(".heatmap__legend")).to_be_visible()
    overlay = viewer.locator(".heatmap__overlay")
    expect(overlay).to_have_css("opacity", "0")

    slider = viewer.locator("[data-heat-opacity]")
    slider.evaluate(
        "(el) => { el.value = '40'; el.dispatchEvent(new Event('input', { bubbles: true })); }"
    )
    expect(overlay).to_have_css("opacity", "0.4")
    expect(viewer.locator("[data-heat-value]")).to_have_text("40%")

    _go(page, base_url, "cases")
    _open_case(page, case_id)
    modal_viewer = page.locator(".modal [data-heatmap]")
    expect(modal_viewer).to_be_visible()
    expect(modal_viewer.locator(".heatmap__legend")).to_be_visible()
    expect(modal_viewer.locator(".heatmap__base")).to_be_visible()
    _close_modal(page)

    assert browser_errors == [], "\n".join(browser_errors)


def test_casos_filtra_detalle_y_exporta(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    expect(page.locator("[data-case]").first).to_be_visible()

    with page.expect_response(lambda r: "/api/cases?" in r.url and "status=in_review" in r.url):
        page.select_option("[data-filter='status']", "in_review")
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator("[data-case]").first).to_be_visible()

    page.locator("[data-case]").first.click()
    expect(page.locator(".modal")).to_contain_text("Detalle del caso")
    page.locator("[data-tab]").nth(1).click()
    page.locator("[data-tab]").nth(2).click()
    _close_modal(page)

    with page.expect_download() as download_info:
        page.click("[data-action='export']")
    download = download_info.value
    assert download.suggested_filename.startswith("casos-")
    assert download.suggested_filename.endswith(".csv")

    assert browser_errors == [], "\n".join(browser_errors)
    assert case_id


def test_casos_filtra_por_responsable(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)

    # Analista activo sin casos: alimenta el estado vacío del filtro.
    email = f"sin.casos.{int(time.time())}@empresa.com"
    created = page.request.post(
        f"{base_url}/api/users",
        data={
            "email": email,
            "full_name": "Analista Sin Casos",
            "role": "analyst",
            "password": "Analista2026!",
        },
        headers=_csrf_headers(page),
    )
    assert created.ok, created.text()

    _go(page, base_url, "cases")
    responsible = page.locator("[data-filter='assigned_to']")
    expect(responsible).to_be_visible()
    expect(responsible.locator("option").first).to_have_text("Todos los responsables")

    # Filtra por el responsable del caso creado.
    with page.expect_response(
        lambda response: (
            "/api/cases?" in response.url
            and f"assigned_to={quote(ADMIN_EMAIL, safe='')}" in response.url
        )
    ):
        responsible.select_option(ADMIN_EMAIL)
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator(f"[data-case='{case_id}']")).to_be_visible()

    # Un responsable sin casos muestra el mensaje informativo.
    with page.expect_response(
        lambda response: (
            "/api/cases?" in response.url and f"assigned_to={quote(email, safe='')}" in response.url
        )
    ):
        responsible.select_option(email)
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator("#view")).to_contain_text(
        "No hay casos asignados al responsable seleccionado"
    )

    # "Todos los responsables" elimina el filtro.
    with page.expect_response(
        lambda response: "/api/cases?" in response.url and "assigned_to=" not in response.url
    ):
        responsible.select_option("")
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator(f"[data-case='{case_id}']")).to_be_visible()

    assert browser_errors == [], "\n".join(browser_errors)


def test_casos_busca_por_hash(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    detail = page.request.get(f"{base_url}/api/cases/{case_id}")
    assert detail.ok, detail.text()
    digest = detail.json()["image_hash"]

    _go(page, base_url, "cases")
    field = page.locator("[data-filter='hash']")
    expect(field).to_be_visible()

    # Hash completo: búsqueda exacta.
    with page.expect_response(
        lambda response: "/api/cases?" in response.url and f"hash={digest}" in response.url
    ):
        field.fill(digest)
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator(f"[data-case='{case_id}']")).to_be_visible()

    # Fragmento del hash: búsqueda parcial.
    with page.expect_response(
        lambda response: "/api/cases?" in response.url and f"hash={digest[:12]}" in response.url
    ):
        field.fill(digest[:12])
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator(f"[data-case='{case_id}']")).to_be_visible()

    # Sin coincidencias: mensaje informativo.
    with page.expect_response(
        lambda response: "/api/cases?" in response.url and f"hash={'0' * 64}" in response.url
    ):
        field.fill("0" * 64)
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")
    expect(page.locator("#view")).to_contain_text("No hay casos con ese hash")

    # Limpia el filtro: la bandeja conserva el estado entre navegaciones.
    with page.expect_response(
        lambda response: "/api/cases?" in response.url and "hash=" not in response.url
    ):
        field.fill("")
    page.wait_for_function("() => !document.querySelector('#view .skeleton')")

    assert browser_errors == [], "\n".join(browser_errors)


def test_explicabilidad_comparativa_y_fundamentos(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)

    modal = page.get_by_role("dialog", name="Detalle del caso")
    expect(modal).to_contain_text("Dentro del SLA")
    page.click("[data-tab='2']")

    comparison = page.locator("[data-heatmap-compare]")
    expect(comparison).to_be_visible()
    expect(comparison.locator("figcaption")).to_have_count(3)
    expect(comparison).to_contain_text("Imagen original")
    expect(comparison).to_contain_text("Imagen procesada")
    expect(comparison).to_contain_text("Mapa de calor")

    panel = page.locator("[data-panel='2']")
    expect(panel).to_contain_text("Fundamentos de priorización")
    expect(panel).to_contain_text("Regla aplicada")
    expect(panel).to_contain_text("no un veredicto de fraude")
    expect(panel).to_contain_text("Concentración de atención")
    expect(panel).to_contain_text("Región con mayor activación")
    expect(panel).to_contain_text("No son conclusiones forenses")

    # Evidencia digital: pHash, alertas forenses y casos similares.
    page.click("[data-tab='5']")
    evidence = page.locator("[data-panel='5']")
    expect(evidence).to_contain_text("pHash")
    expect(evidence).to_contain_text("Alertas forenses")
    expect(evidence).to_contain_text("Casos similares")

    # Asistente contextual: sigue el caso abierto y cita los campos usados.
    page.click("#assistant-toggle")
    assistant = page.locator("#assistant")
    expect(assistant).to_be_visible()
    expect(page.locator("#assistant-context")).to_contain_text(case_id)
    expect(page.locator("#assistant-avatar")).to_be_visible()
    # El menú agrupado aparece desde el arranque, sin enviar un mensaje.
    expect(assistant).to_contain_text("Este caso")
    expect(assistant).to_contain_text("Preguntas frecuentes")

    # Voz: se simula la síntesis del navegador y se comprueba que solo se usa
    # una voz local y que la respuesta se pronuncia.
    page.evaluate(
        """() => {
            window.__spoken = [];
            Object.defineProperty(window, "speechSynthesis", {
              configurable: true,
              value: {
                speak: (utterance) => window.__spoken.push(utterance.text),
                cancel: () => {},
                getVoices: () => [{ name: "Voz local", lang: "es-CO", localService: true }],
              },
            });
            Object.defineProperty(window, "SpeechSynthesisUtterance", {
              configurable: true,
              value: class {
                constructor(text) {
                  this.text = text;
                }
              },
            });
        }"""
    )
    page.click("#assistant-voice")
    expect(page.locator("#assistant-voice")).to_have_attribute("aria-pressed", "true")
    spoken = page.evaluate("() => window.__spoken.length")

    page.fill(
        "#assistant-form input[name='message']",
        "¿Por qué este caso tiene esta prioridad?",
    )
    page.click("#assistant-form button[type='submit']")
    expect(assistant).to_contain_text("prioridad de revisión")
    expect(assistant.locator(".assistant__cites")).to_contain_text("campo:risk_level")
    expect(assistant).to_contain_text("Este caso")
    expect(assistant).to_contain_text("Preguntas frecuentes")
    assert page.evaluate("() => window.__spoken.length") > spoken
    assert "prioridad" in page.evaluate("() => window.__spoken.at(-1)").lower()

    # Concepto con documentación pública citada y retroalimentación.
    page.fill("#assistant-form input[name='message']", "¿Qué es ELA?")
    page.click("#assistant-form button[type='submit']")
    expect(assistant).to_contain_text("Error Level Analysis")
    expect(assistant.locator(".assistant__sources a").last).to_have_attribute(
        "href", "https://fotoforensics.com/tutorial.php"
    )
    expect(
        assistant.locator(".assistant__feedback button[data-feedback='up']").last
    ).to_be_visible()

    page.press("#assistant-form input[name='message']", "Escape")
    expect(assistant).to_be_hidden()
    expect(modal).to_be_visible()

    _close_modal(page)
    assert browser_errors == [], "\n".join(browser_errors)


def test_paleta_de_comandos_navega_y_consulta(
    browser_errors: list[str], page: Any, base_url: str
) -> None:
    _go(page, base_url, "dashboard")

    # Navegación por comando: "casos" ejecuta la ruta, no la pregunta libre.
    page.keyboard.press("Control+k")
    palette = page.locator("#command-palette")
    expect(palette).to_be_visible()
    page.fill("#palette-input", "casos")
    page.keyboard.press("Enter")
    expect(palette).to_be_hidden()
    assert "#/cases" in page.url
    expect(page.locator("#view h1")).to_have_text("Bandeja de revisión")

    # Texto libre: se convierte en pregunta al asistente de revisión.
    page.keyboard.press("Control+k")
    page.fill("#palette-input", "¿Qué es ELA?")
    page.keyboard.press("Enter")
    expect(page.locator("#assistant")).to_be_visible()
    expect(page.locator("#assistant")).to_contain_text("Error Level Analysis")
    page.keyboard.press("Escape")

    assert browser_errors == [], "\n".join(browser_errors)


def _stub_speech_recognition(page: Any, transcript: str) -> None:
    page.evaluate(
        """(transcript) => {
            const Stub = class {
              start() {
                setTimeout(() => this.onresult({ results: [[{ transcript }]] }), 10);
              }
              stop() {}
            };
            Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: Stub });
            Object.defineProperty(window, "webkitSpeechRecognition", {
              configurable: true,
              value: Stub,
            });
        }""",
        transcript,
    )


def test_paleta_dicta_comandos_con_voz(browser_errors: list[str], page: Any, base_url: str) -> None:
    _go(page, base_url, "dashboard")
    page.evaluate("() => localStorage.removeItem('antifraude:voice-input')")
    _stub_speech_recognition(page, "abre casos")

    page.keyboard.press("Control+k")
    page.click("#palette-mic")
    dialog = page.get_by_role("dialog", name="Dictado por voz")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Aceptar y dictar").click()

    # El dictado "abre casos" ejecuta la navegación (comando seguro).
    expect(page.locator("#command-palette")).to_be_hidden()
    expect(page.locator("#view h1")).to_have_text("Bandeja de revisión")

    assert browser_errors == [], "\n".join(browser_errors)


def test_dicta_una_observacion_en_el_caso(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)
    page.click("[data-tab='6']")
    page.evaluate("() => localStorage.removeItem('antifraude:voice-input')")
    _stub_speech_recognition(page, "nota dictada para el caso")

    page.click("[data-note-mic]")
    dialog = page.get_by_role("dialog", name="Dictado por voz")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Aceptar y dictar").click()

    note_field = page.locator("[data-note-form] textarea[name='note']")
    expect(note_field).to_have_value("nota dictada para el caso")
    page.click("[data-note-form] button[type='submit']")
    expect(page.locator("[data-notes]")).to_contain_text("nota dictada para el caso")

    assert browser_errors == [], "\n".join(browser_errors)


def test_tablero_muestra_sla_y_responsables(page: Any, base_url: str) -> None:
    _go(page, base_url, "dashboard")

    view = page.locator("#view")
    expect(view).to_contain_text("Acuerdo de nivel de servicio (SLA)")
    expect(view).to_contain_text("Comparación con el periodo anterior")
    expect(view).to_contain_text("Por responsable")
    expect(view).to_contain_text("Dentro del SLA")
    expect(view).to_contain_text("Próximo a vencer")
    expect(view).to_contain_text("Vencido")


def test_inteligencia_bi_filtros_tema_y_explorador(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    # Arrange: un caso garantiza datos en los tableros.
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "bi")

    # Assert: la página de resumen monta pestañas y una visualización real.
    expect(page.locator("#view .bi-tabs")).to_be_visible()
    expect(page.locator("#view [data-chart] canvas").first).to_be_visible(timeout=20_000)
    summary = page.locator("[data-executive-summary]")
    expect(summary).to_contain_text("Resumen ejecutivo")
    expect(summary).to_contain_text("casos")

    # Act: el filtro global vuelve a consultar la API con el riesgo elegido.
    page.select_option("[data-bi-filters] [data-filter='risk']", "critical")
    with page.expect_response(
        lambda response: (
            "/api/analytics/overview" in response.url and "risk=critical" in response.url
        )
    ):
        page.click("[data-bi-filters] button[type='submit']")

    # Act: el tema oscuro se aplica y persiste tras recargar.
    page.click("#theme-toggle")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    page.wait_for_selector("#app:not([hidden])")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.click("#theme-toggle")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")

    # Assert: el explorador declara honestamente la búsqueda semántica y hace
    # drill-through al detalle del caso.
    _go(page, base_url, "explorer")
    expect(page.locator("[data-semantic]")).to_contain_text("Búsqueda semántica")
    page.fill("[data-semantic-form] input[name='query']", "documento alterado")
    page.click("[data-semantic-form] button[type='submit']")
    expect(page.locator("[data-semantic-results]")).to_contain_text("no disponible")
    row = page.locator(f"[data-case='{case_id}']")
    expect(row).to_be_visible()
    row.click()
    expect(page.get_by_role("dialog", name="Detalle del caso")).to_be_visible()
    _close_modal(page)

    assert browser_errors == [], "\n".join(browser_errors)


def _bookmark_id(page: Any, name: str) -> str:
    option = page.locator("[data-bookmark-select] option", has_text=name).first
    return option.get_attribute("value")


def test_bi_vistas_guardadas_crud(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    # Arrange: un caso y un filtro aplicado que debe capturarse en la vista.
    _create_case(page, base_url, sample_image)
    _go(page, base_url, "bi")
    page.select_option("[data-bi-filters] [data-filter='risk']", "critical")
    page.select_option("[data-bi-filters] [data-filter='status']", "pending")
    with page.expect_response(
        lambda response: (
            "/api/analytics/overview" in response.url
            and "risk=critical" in response.url
            and "status=pending" in response.url
        )
    ):
        page.click("[data-bi-filters] button[type='submit']")

    # Act: sin nombre no se guarda y el error es visible.
    page.click("[data-bookmark-save]")
    expect(page.get_by_text("Escribe un nombre para la vista.", exact=True)).to_be_visible()

    # Act: guardar con nombre agrega la opción al selector de inmediato.
    page.fill("[data-bookmark-name]", "Críticos E2E")
    page.click("[data-bookmark-save]")
    expect(page.get_by_text("Vista guardada correctamente.", exact=True)).to_be_visible()
    expect(page.locator("[data-bookmark-select] option", has_text="Críticos E2E")).to_have_count(1)
    expect(page).to_have_url(re.compile(r"#/bi$"))

    # Act: un nombre duplicado se rechaza (sin distinguir mayúsculas).
    page.fill("[data-bookmark-name]", "críticos e2e")
    page.click("[data-bookmark-save]")
    expect(
        page.get_by_text("Ya existe una vista llamada “críticos e2e”.", exact=True)
    ).to_be_visible()

    # Act: limpiar filtros los restablece también en el formulario.
    with page.expect_response(
        lambda response: (
            "/api/analytics/overview" in response.url and "risk=critical" not in response.url
        )
    ):
        page.click("[data-filter-reset]")
    expect(page.locator("[data-bi-filters] [data-filter='risk']")).to_have_value("")
    expect(page.locator("[data-bi-filters] [data-filter='status']")).to_have_value("")

    # Act: abrir la vista restaura los filtros y refresca el tablero.
    page.select_option("[data-bookmark-select]", value=_bookmark_id(page, "Críticos E2E"))
    with page.expect_response(
        lambda response: (
            "/api/analytics/overview" in response.url
            and "risk=critical" in response.url
            and "status=pending" in response.url
        )
    ):
        page.click("[data-bookmark-open]")
    expect(page.locator("[data-bi-filters] [data-filter='risk']")).to_have_value("critical")
    expect(page.locator("[data-bi-filters] [data-filter='status']")).to_have_value("pending")

    # Act: editar el nombre actualiza la vista existente.
    page.select_option("[data-bookmark-select]", value=_bookmark_id(page, "Críticos E2E"))
    page.click("[data-bookmark-edit]")
    expect(page.locator("[data-bookmark-name]")).to_have_value("Críticos E2E")
    expect(page.locator("[data-bookmark-save]")).to_have_text("Actualizar vista")
    page.fill("[data-bookmark-name]", "Críticos renombrada")
    page.click("[data-bookmark-save]")
    expect(page.get_by_text("Vista actualizada.", exact=True)).to_be_visible()
    expect(
        page.locator("[data-bookmark-select] option", has_text="Críticos renombrada")
    ).to_have_count(1)
    expect(page.locator("[data-bookmark-select] option", has_text="Críticos E2E")).to_have_count(0)

    # Act: eliminar quita la vista del selector.
    page.select_option("[data-bookmark-select]", value=_bookmark_id(page, "Críticos renombrada"))
    page.click("[data-bookmark-delete]")
    expect(page.get_by_text("Vista “Críticos renombrada” eliminada.", exact=True)).to_be_visible()
    expect(
        page.locator("[data-bookmark-select] option", has_text="Críticos renombrada")
    ).to_have_count(0)
    assert browser_errors == [], "\n".join(browser_errors)


def test_bi_vistas_predeterminadas_cubren_tableros(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    # Arrange
    _create_case(page, base_url, sample_image)
    _go(page, base_url, "bi")
    presets = page.locator("[data-bookmark-select] optgroup[label='Predeterminadas'] option")
    assert presets.count() >= 6

    # Act/Assert: cada tablero abre una vista predeterminada coherente.
    page.select_option("[data-bookmark-select]", value="preset:bi-year")
    with page.expect_response(
        lambda response: "/api/analytics/overview" in response.url and "days=365" in response.url
    ):
        page.click("[data-bookmark-open]")

    _go(page, base_url, "operations")
    page.select_option("[data-bookmark-select]", value="preset:operations-critical")
    with page.expect_response(
        lambda response: (
            "/api/analytics/overview" in response.url
            and "risk=critical" in response.url
            and "status=pending" in response.url
        )
    ):
        page.click("[data-bookmark-open]")

    _go(page, base_url, "risk")
    page.select_option("[data-bookmark-select]", value="preset:risk-quarter")
    with page.expect_response(
        lambda response: (
            "/api/analytics/risk" in response.url
            and "days=90" in response.url
            and "risk=critical" in response.url
        )
    ):
        page.click("[data-bookmark-open]")

    _go(page, base_url, "explorer")
    page.select_option("[data-bookmark-select]", value="preset:explorer-fake")
    with page.expect_response(
        lambda response: (
            "/api/cases?" in response.url
            and "result=fake" in response.url
            and "date_from=" in response.url
        )
    ):
        page.click("[data-bookmark-open]")
    expect(page.locator("[data-filter='result']")).to_have_value("fake")
    expect(page.locator("[data-filter='date_from']")).not_to_have_value("")

    # Las vistas predeterminadas son de solo lectura.
    page.select_option("[data-bookmark-select]", value="preset:bi-year")
    page.click("[data-bookmark-edit]")
    expect(
        page.get_by_text("Las vistas predeterminadas no se pueden editar ni eliminar.", exact=True)
    ).to_be_visible()
    assert browser_errors == [], "\n".join(browser_errors)


def test_bi_guardar_vista_en_operacion_y_riesgo(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    _create_case(page, base_url, sample_image)
    for route, name in (("operations", "Operación E2E"), ("risk", "Riesgo E2E")):
        _go(page, base_url, route)
        page.fill("[data-bookmark-name]", name)
        page.click("[data-bookmark-save]")
        # El aviso anterior puede seguir visible: valida el más reciente.
        expect(page.get_by_text("Vista guardada correctamente.", exact=True).last).to_be_visible()
        expect(page.locator("[data-bookmark-select] option", has_text=name)).to_have_count(1)
        # Elimina la vista para no contaminar las demás pruebas.
        page.select_option("[data-bookmark-select]", value=_bookmark_id(page, name))
        page.click("[data-bookmark-delete]")
        expect(page.locator("[data-bookmark-select] option", has_text=name)).to_have_count(0)
    assert browser_errors == [], "\n".join(browser_errors)


def test_analisis_por_url_con_vista_previa(
    browser_errors: list[str],
    page: Any,
    base_url: str,
    image_server_url: str,
) -> None:
    _go(page, base_url, "analyze")
    page.click("[data-source='url']")
    expect(page.locator("[data-url-panel]")).to_be_visible()

    # Validaciones amigables que no llegan al servidor.
    page.click("[data-url-preview]")
    expect(page.locator("[data-url-error]")).to_contain_text("Indica la URL")
    page.fill("[data-url]", "file:///etc/passwd")
    page.click("[data-url-preview]")
    expect(page.locator("[data-url-error]")).to_contain_text("http o https")

    url = f"{image_server_url}/evidencia.png"
    page.fill("[data-url]", url)
    with page.expect_response(lambda response: response.url.endswith("/api/analyze/url-preview")):
        page.click("[data-url-preview]")
    expect(page.locator("[data-preview]")).to_be_visible()
    expect(page.locator("[data-preview-img]")).to_have_attribute("src", re.compile(r"^blob:"))

    with page.expect_response(
        lambda response: response.url.endswith("/api/analyze") and response.request.method == "POST"
    ) as response_info:
        page.click("[data-run]")
    case = response_info.value.json()["case"]
    assert case["evidence_source"] == "url"
    assert case["source_url"] == url
    assert case["downloaded_at"]
    expect(page.locator("[data-result] .card__head h2")).to_have_text(case["id"])

    # La sección "Evidencia digital" muestra la procedencia y el hash.
    _go(page, base_url, "cases")
    _open_case(page, case["id"])
    page.click("[data-tab='5']")
    panel = page.locator("[data-panel='5']")
    expect(panel).to_contain_text("URL externa")
    expect(panel).to_contain_text(url)
    expect(panel).to_contain_text(case["image_hash"])
    _close_modal(page)

    assert browser_errors == [], "\n".join(browser_errors)


def test_analisis_advierte_evidencia_duplicada(page: Any, base_url: str, tmp_path: Path) -> None:
    image = tmp_path / "duplicada.png"
    Image.new("RGB", (80, 80), (33, 77, 111)).save(image)

    def upload() -> Any:
        _go(page, base_url, "analyze")
        page.set_input_files("[data-file]", str(image))
        expect(page.locator("[data-preview]")).to_be_visible()
        with page.expect_response(
            lambda response: (
                response.url.endswith("/api/analyze") and response.request.method == "POST"
            )
        ) as response_info:
            page.click("[data-run]")
        return response_info.value

    first = upload()
    assert first.status == 200
    first_case = first.json()["case"]["id"]

    second = upload()
    assert second.status == 409
    dialog = page.get_by_role("dialog", name="Evidencia duplicada")
    expect(dialog).to_contain_text("SHA-256")
    expect(dialog).to_contain_text(first_case)

    with page.expect_response(
        lambda response: response.url.endswith("/api/analyze") and response.request.method == "POST"
    ) as retry_info:
        dialog.locator("[data-confirm]").click()
    assert retry_info.value.status == 200


def test_equipo_crea_usuario(browser_errors: list[str], page: Any, base_url: str) -> None:
    _go(page, base_url, "team")
    page.click("[data-action='new']")
    expect(page.locator(".modal")).to_contain_text("Nuevo usuario")
    email = f"qa.{int(time.time())}@empresa.com"
    page.fill(".modal [name='full_name']", "QA Supervisor")
    page.fill(".modal [name='email']", email)
    page.select_option(".modal [name='role']", "supervisor")
    page.fill(".modal [name='password']", "Supervisor2026!")
    page.click(".modal [data-save]")
    expect(page.locator(".modal")).to_have_count(0, timeout=20_000)
    expect(page.locator("[data-table]")).to_contain_text(email)
    assert browser_errors == [], "\n".join(browser_errors)


def test_menu_responsive(page: Any, base_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        _go(page, base_url, "dashboard")
        page.click("#menu-toggle")
        expect(page.locator("#sidebar")).to_have_class(re.compile(r"is-open"))
        page.click("#sidebar-close")
        expect(page.locator("#sidebar")).not_to_have_class(re.compile(r"is-open"))
    finally:
        page.set_viewport_size({"width": 1440, "height": 900})


def test_boton_documentacion_abre_swagger(page: Any, base_url: str) -> None:
    _go(page, base_url, "analyze")
    with page.expect_popup() as popup_info:
        page.click("[data-action='docs']")
    popup = popup_info.value
    popup.wait_for_url("**/api/docs")
    assert "/api/docs" in popup.url
    popup.close()


def test_analisis_rechaza_archivo_no_soportado(page: Any, base_url: str, tmp_path: Path) -> None:
    invalid = tmp_path / "nota.txt"
    invalid.write_text("no soy una imagen", encoding="utf-8")
    _go(page, base_url, "analyze")
    page.set_input_files("[data-file]", str(invalid))
    expect(page.locator("[data-error]")).to_be_visible()
    expect(page.locator("[data-error]")).to_contain_text("Formato no admitido")


def test_detalle_acciones_nota_prioridad_estado_y_pdf(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)

    # Observación
    page.click("[data-tab='6']")
    page.fill("[data-note-form] textarea", "Observación registrada por la QA E2E.")
    page.click("[data-note-form] button[type='submit']")
    expect(page.locator(".toast--ok").filter(has_text="Observación agregada")).to_be_visible()
    expect(page.locator("[data-notes]")).to_contain_text("Observación registrada por la QA E2E.")

    # Edición de la observación (autor): el detalle se reabrió en Resumen.
    page.click("[data-tab='6']")
    page.locator("[data-edit-note]").last.click()
    editor = page.get_by_role("dialog", name="Editar observación")
    editor.locator("[name='note']").fill("Observación editada por la QA E2E.")
    editor.locator("[data-save]").click()
    expect(page.locator(".toast--ok").filter(has_text="Observación actualizada")).to_be_visible()
    expect(
        page.get_by_role("dialog", name="Detalle del caso").locator("[data-notes]")
    ).to_contain_text("Observación editada por la QA E2E.")

    # Prioridad
    page.get_by_role("dialog", name="Detalle del caso").locator("[data-risk]").click()
    risk_dialog = page.get_by_role("dialog", name="Ajustar prioridad")
    expect(risk_dialog).to_be_visible()
    risk_dialog.locator("[name='risk']").select_option("high")
    risk_dialog.locator("[name='reason']").fill("Ajuste controlado desde QA.")
    risk_dialog.locator("[data-save]").click()
    expect(page.locator(".modal")).to_have_count(0)
    _open_case(page, case_id)
    expect(page.get_by_role("dialog", name="Detalle del caso")).to_contain_text("Alto")

    # Escalar a supervisor con nota obligatoria
    detail = page.get_by_role("dialog", name="Detalle del caso")
    detail.locator("[data-status='escalated']").click()
    prompt = page.get_by_role("dialog", name="Escalar a supervisor")
    prompt.locator("[name='reason']").fill("La textura no es consistente; requiere supervisión.")
    prompt.locator("[data-save]").click()
    expect(page.locator(".modal")).to_have_count(0)
    _open_case(page, case_id)
    expect(page.get_by_role("dialog", name="Detalle del caso")).to_contain_text(
        "Escalado a supervisor"
    )

    # PDF
    with page.expect_download() as download_info:
        page.get_by_role("dialog", name="Detalle del caso").locator("[data-report]").click()
    assert download_info.value.suggested_filename == f"{case_id}.pdf"

    _close_modal(page)
    assert browser_errors == [], "\n".join(browser_errors)


def test_flujo_clasifica_valida_y_reabre(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")

    # Nivel 1 -> 2: escalar a supervisor con nota obligatoria.
    _open_case(page, case_id)
    detail = page.get_by_role("dialog", name="Detalle del caso")
    expect(detail).to_contain_text("Nivel 1 · Analista")
    detail.locator("[data-status='escalated']").click()
    prompt = page.get_by_role("dialog", name="Escalar a supervisor")
    prompt.locator("[name='reason']").fill("La textura no es consistente; requiere supervisión.")
    prompt.locator("[data-save]").click()
    expect(page.locator(".toast--ok").filter(has_text="escalado")).to_be_visible()
    expect(page.locator(".modal")).to_have_count(0)

    # Nivel 2: clasificar (Real/Fake) y cerrar.
    _open_case(page, case_id)
    detail = page.get_by_role("dialog", name="Detalle del caso")
    expect(detail).to_contain_text("Nivel 2 · Supervisor")
    detail.locator("[data-status='closed']").click()
    prompt = page.get_by_role("dialog", name="Clasificar y cerrar")
    prompt.locator("[name='decision']").select_option("fake")
    prompt.locator("[name='reason']").fill("La manipulación es evidente en el borde del documento.")
    prompt.locator("[data-save]").click()
    expect(page.locator(".toast--ok").filter(has_text="clasificado")).to_be_visible()
    expect(page.locator(".modal")).to_have_count(0)

    # Nivel 3: el auditor confirma el cierre.
    _open_case(page, case_id)
    detail = page.get_by_role("dialog", name="Detalle del caso")
    expect(detail).to_contain_text("Validación final · Auditor")
    detail.locator("[data-validate='confirm']").click()
    prompt = page.get_by_role("dialog", name="Confirmar decisión")
    prompt.locator("[data-input]").fill("La decisión coincide con la evidencia revisada.")
    prompt.locator("[data-confirm]").click()
    expect(page.locator(".toast--ok").filter(has_text="Cierre definitivo")).to_be_visible()
    expect(page.locator(".modal")).to_have_count(0)

    # Reapertura: solo administración.
    _open_case(page, case_id)
    detail = page.get_by_role("dialog", name="Detalle del caso")
    expect(detail).to_contain_text("Cierre definitivo")
    detail.locator("[data-status='in_review']").click()
    prompt = page.get_by_role("dialog", name="Reabrir caso")
    prompt.locator("[data-input]").fill("El cliente aportó nueva evidencia del original.")
    prompt.locator("[data-confirm]").click()
    expect(page.locator(".toast--ok").filter(has_text="reabierto")).to_be_visible()

    _open_case(page, case_id)
    expect(page.get_by_role("dialog", name="Detalle del caso")).to_contain_text("En análisis")
    _close_modal(page)

    assert browser_errors == [], "\n".join(browser_errors)


def test_envio_sin_smtp_avisa(page: Any, base_url: str, sample_image: Path) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)
    page.click("[data-email]")
    dialog = page.get_by_role("dialog", name="Enviar reporte")
    expect(dialog).to_contain_text("SMTP no configurado")
    expect(dialog.locator("[data-send]")).to_be_disabled()
    dialog.locator("[data-cancel]").click()
    expect(dialog).to_have_count(0)
    page.get_by_role("dialog", name="Detalle del caso").locator(".modal__close").click()
    expect(page.locator(".modal")).to_have_count(0)


def test_auditor_comenta_y_valida(
    browser: Any, page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)

    # El administrador clasifica y cierra el caso por la API.
    closed = page.request.post(
        f"{base_url}/api/cases/{case_id}/status",
        data=json.dumps(
            {
                "status": "closed",
                "reason": "La manipulación es evidente en el documento.",
                "decision": "fake",
            }
        ),
        headers={**_csrf_headers(page), "Content-Type": "application/json"},
    )
    assert closed.ok, closed.text()

    email = f"auditor.{int(time.time())}@empresa.com"
    created = page.request.post(
        f"{base_url}/api/users",
        data={
            "email": email,
            "full_name": "Auditor QA",
            "role": "auditor",
            "password": "Auditor2026!",
        },
        headers=_csrf_headers(page),
    )
    assert created.ok, created.text()

    context = browser.new_context(viewport={"width": 1280, "height": 800})
    auditor = context.new_page()
    try:
        _login_user(auditor, base_url, email, "Auditor2026!", "AuditorNueva2026!")
        expect(auditor.locator("#nav")).not_to_contain_text("Equipo")
        auditor.goto(f"{base_url}/#/cases")
        expect(auditor.locator("#view h1")).to_have_text("Bandeja de revisión")
        _open_case(auditor, case_id)
        modal = auditor.locator(".modal")
        expect(modal.locator("[data-report]")).to_be_visible()
        expect(modal.locator("[data-validate='confirm']")).to_be_visible()
        expect(modal.locator("[data-validate='reject']")).to_be_visible()
        expect(modal.locator("[data-note-form]")).to_have_count(1)
        expect(modal.locator("[data-risk]")).to_have_count(0)
        expect(modal.locator("[data-assign]")).to_have_count(0)
        expect(modal.locator("[data-email]")).to_have_count(0)

        # El auditor puede registrar una observación antes de validar.
        auditor.click("[data-tab='6']")
        auditor.fill("[data-note-form] textarea", "Revisión del auditor: evidencia consistente.")
        auditor.click("[data-note-form] button[type='submit']")
        expect(
            auditor.locator(".toast--ok").filter(has_text="Observación agregada")
        ).to_be_visible()

        # El auditor confirma la decisión: cierre definitivo.
        modal.locator("[data-validate='confirm']").click()
        prompt = auditor.get_by_role("dialog", name="Confirmar decisión")
        prompt.locator("[data-input]").fill("La decisión coincide con la evidencia revisada.")
        prompt.locator("[data-confirm]").click()
        expect(auditor.locator(".toast--ok").filter(has_text="Cierre definitivo")).to_be_visible()
        expect(auditor.locator(".modal")).to_have_count(0)
    finally:
        context.close()


def test_login_invalido_muestra_error(browser: Any, base_url: str) -> None:
    context = browser.new_context()
    page = context.new_page()
    try:
        page.goto(base_url)
        page.fill("#login-form [name='email']", ADMIN_EMAIL)
        page.fill("#login-form [name='password']", "Incorrecta2026!")
        page.click("#login-submit")
        expect(page.locator("#login-error")).to_be_visible()
        expect(page.locator("#login-error")).to_contain_text("correo o contrasena incorrectos")
    finally:
        context.close()


# ------------------------------------------------- endurecimiento y a11y
def test_limite_de_carga_refleja_el_del_servidor(page: Any, base_url: str) -> None:
    _go(page, base_url, "analyze")

    # El fixture configura 2 MB; la interfaz debe anunciar ese limite y no 20 MB.
    expect(page.locator("[data-dropzone]")).to_be_visible()
    expect(page.locator("#view")).to_contain_text("hasta 2.0 MB")
    assert "20.0 MB" not in page.locator("#view").inner_text()


def test_sistema_muestra_limites_de_ingesta(page: Any, base_url: str) -> None:
    _go(page, base_url, "system")

    expect(page.locator("#view")).to_contain_text("2.0 MB por imagen")
    expect(page.locator("#view")).to_contain_text("20 por lote")


def test_cabeceras_de_seguridad_en_el_navegador(page: Any, base_url: str) -> None:
    document = page.request.get(base_url)
    headers = document.headers

    assert document.ok
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"

    api = page.request.get(f"{base_url}/api/health")
    assert api.headers["cache-control"] == "no-store"


def test_pestanas_del_caso_son_accesibles_por_teclado(
    page: Any, base_url: str, sample_image: Path
) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)

    tabs = page.get_by_role("dialog", name="Detalle del caso").get_by_role("tab")
    expect(tabs).to_have_count(9)
    expect(tabs.nth(0)).to_have_attribute("aria-selected", "true")
    expect(page.locator("[data-panel='1']")).to_have_attribute("role", "tabpanel")

    tabs.nth(0).focus()
    page.keyboard.press("ArrowRight")
    expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
    expect(tabs.nth(0)).to_have_attribute("aria-selected", "false")
    expect(page.locator("[data-panel='2']")).to_be_visible()
    expect(page.locator("[data-panel='1']")).to_be_hidden()

    page.keyboard.press("End")
    expect(tabs.nth(8)).to_have_attribute("aria-selected", "true")
    expect(page.locator("[data-panel='9']")).to_be_visible()


def test_el_foco_no_escapa_del_modal(page: Any, base_url: str, sample_image: Path) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)

    page.wait_for_function(
        "() => !!document.querySelector('.modal')?.contains(document.activeElement)"
    )
    for _ in range(40):
        page.keyboard.press("Tab")
        inside = page.evaluate(
            "() => !!document.querySelector('.modal')?.contains(document.activeElement)"
        )
        assert inside, "el foco escapó del modal abierto"

    page.keyboard.press("Shift+Tab")
    assert page.evaluate(
        "() => !!document.querySelector('.modal')?.contains(document.activeElement)"
    )


def test_vistas_sin_desbordamiento_horizontal_movil(page: Any, base_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        for route in (
            "dashboard",
            "analyze",
            "cases",
            "audit",
            "team",
            "system",
            "bi",
            "operations",
            "risk",
            "model",
            "trends",
            "timeline",
            "explorer",
        ):
            _go(page, base_url, route)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            assert overflow <= 1, f"{route} desborda {overflow}px en 390px de ancho"
    finally:
        page.set_viewport_size({"width": 1440, "height": 900})


def test_bi_tema_oscuro_sin_errores(
    browser_errors: list[str], page: Any, base_url: str, sample_image: Path
) -> None:
    # Arrange: un caso y tema oscuro persistido.
    _create_case(page, base_url, sample_image)
    _go(page, base_url, "bi")
    page.click("#theme-toggle")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")

    # Act: todas las vistas de inteligencia se pintan en oscuro.
    for route in ("operations", "risk", "model", "trends", "timeline", "explorer"):
        _go(page, base_url, route)

    # Assert: sin errores de consola ni de red; regresa al tema claro.
    assert browser_errors == [], "\n".join(browser_errors)
    page.click("#theme-toggle")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")


def test_watchlist_crea_y_elimina(page: Any, base_url: str) -> None:
    _go(page, base_url, "watchlist")
    page.select_option("[data-form] [name='entry_type']", "domain")
    page.fill("[data-form] [name='value']", "demo.ejemplo.test")
    page.fill("[data-form] [name='label']", "Demo E2E")
    page.click("[data-form] [data-submit]")
    expect(page.locator("[data-table]")).to_contain_text("demo.ejemplo.test")

    page.on("dialog", lambda dialog: dialog.accept())
    page.click("[data-delete]")
    expect(page.locator("[data-table]")).not_to_contain_text("demo.ejemplo.test")


def test_ortografia_sugiere_en_observaciones(page: Any, base_url: str, sample_image: Path) -> None:
    case_id = _create_case(page, base_url, sample_image)
    _go(page, base_url, "cases")
    _open_case(page, case_id)
    modal = page.get_by_role("dialog", name="Detalle del caso")
    modal.locator("[data-tab='6']").click()
    form = modal.locator("[data-note-form]")
    expect(form).to_be_visible()
    form.locator("textarea[name='note']").fill("holaa equipo")
    form.locator("[data-spelling-check]").click()
    apply = form.locator("[data-apply]").first
    expect(apply).to_be_visible()
    apply.click()
    expect(form.locator("textarea[name='note']")).to_have_value("hola equipo")
