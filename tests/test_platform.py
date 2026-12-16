"""Pruebas de la plataforma empresarial: API, permisos y trazabilidad.

Se sustituye el modelo de inferencia por un evaluador determinista para que
las pruebas no dependan de torch ni del artefacto entrenado.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError as PydanticValidationError

from deteccion_imagenes_antifraude import __version__
from deteccion_imagenes_antifraude.api.app import create_app
from deteccion_imagenes_antifraude.api.schemas import PrediccionResponse
from deteccion_imagenes_antifraude.container import Container
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation, EvaluationOutcome
from deteccion_imagenes_antifraude.infrastructure.url_fetcher import UrlImageFetcher
from deteccion_imagenes_antifraude.settings import Settings

ADMIN_EMAIL = "admin@antifraude.local"
ADMIN_PASSWORD = "Antifraude2026!"
JWT_SECRET = "test-secret-1234567890-abcdefghijklmnop"


def _fake_metadata(path: Path) -> dict[str, object]:
    return {
        "available": True,
        "width": 512,
        "height": 512,
        "megapixels": 0.26,
        "size_bytes": path.stat().st_size,
        "format": "JPEG",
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
                "label": "Software de edicion declarado",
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


def _fake_saliency(path: Path) -> None:
    return None


def _image_bytes(
    size: tuple[int, int] = (512, 512),
    color: tuple[int, int, int] = (118, 92, 74),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


def _pattern_image_bytes(size: tuple[int, int] = (256, 256), *, stripes: bool = False) -> bytes:
    """Imagen con estructura estable para comparar pHash entre variantes."""
    if stripes:
        grid = np.tile(np.linspace(0, 255, size[0], dtype=np.float32), (size[1], 1))
    else:
        x = np.linspace(0, 255, size[0], dtype=np.float32)
        y = np.linspace(0, 255, size[1], dtype=np.float32)
        grid = np.add.outer(y, x) / 2
    image = Image.fromarray(grid.astype("uint8"), mode="L").convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def _evaluator_factory(label: str = "fake", score: float = 0.91):
    def evaluate(path: Path, config: Configuration) -> EvaluationOutcome:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return EvaluationOutcome(
            evaluation=Evaluation(
                image_hash=digest,
                label=label,  # type: ignore[arg-type]
                score=score,
                model_version="modelo-de-prueba",
                threshold=config.threshold,
                source="external",
                low_confidence=False,
                recommendation="review_priority",
                created_at=datetime.now(UTC),
                retention_days=365,
            ),
            audit_line=1,
        )

    return evaluate


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_path=tmp_path / "antifraude.db",
        storage_dir=tmp_path / "cases",
        secret_file=tmp_path / "jwt.secret",
        jwt_secret=JWT_SECRET,
        admin_email=ADMIN_EMAIL,
        admin_password=ADMIN_PASSWORD,
        max_upload_bytes=2 * 1024 * 1024,
    )


@pytest.fixture()
def app(settings: Settings):
    container = Container.build(
        settings,
        evaluator=_evaluator_factory(),
        saliency=_fake_saliency,
        metadata_analyzer=_fake_metadata,
        forensics_analyzer=_fake_forensics,
    )
    return create_app(container=container)


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


class _ImageServerHandler(BaseHTTPRequestHandler):
    """Servidor local de imágenes para probar la ingesta por URL."""

    payload: bytes = b""

    def do_GET(self) -> None:
        if self.path == "/evidencia.png":
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(self.payload)))
            self.end_headers()
            self.wfile.write(self.payload)
            return
        if self.path == "/texto":
            body = b"<html>no soy una imagen</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        return


@pytest.fixture()
def image_server_url() -> Iterator[str]:
    buffer = io.BytesIO()
    Image.new("RGB", (48, 48), (5, 90, 40)).save(buffer, format="PNG")
    _ImageServerHandler.payload = buffer.getvalue()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ImageServerHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def login(client: TestClient, email: str = ADMIN_EMAIL, password: str = ADMIN_PASSWORD) -> None:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text


def create_user(
    client: TestClient,
    *,
    email: str,
    role: str,
    password: str = "Analista2026!",
    full_name: str = "Persona de Prueba",
) -> None:
    response = client.post(
        "/api/users",
        json={
            "email": email,
            "full_name": full_name,
            "role": role,
            "password": password,
        },
    )
    assert response.status_code == 201, response.text


def analyze(
    client: TestClient,
    name: str = "evidencia.jpg",
    assigned_to: str = ADMIN_EMAIL,
    confirm_duplicate: bool = False,
    payload: bytes | None = None,
) -> dict:
    content = payload if payload is not None else _image_bytes()
    data = {"assigned_to": assigned_to}
    if confirm_duplicate:
        data["confirm_duplicate"] = "true"
    response = client.post(
        "/api/analyze",
        files={"image": (name, content, "image/jpeg")},
        data=data,
    )
    if response.status_code == 409 and not confirm_duplicate:
        # La misma evidencia ya existe: el flujo de UI confirma el alta.
        data["confirm_duplicate"] = "true"
        response = client.post(
            "/api/analyze",
            files={"image": (name, content, "image/jpeg")},
            data=data,
        )
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------ público
def test_health_is_public(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_openapi_exposes_documented_routes(client: TestClient) -> None:
    response = client.get("/api/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for path in (
        "/api/auth/login",
        "/api/analyze",
        "/api/cases",
        "/api/dashboard",
        "/api/analytics/overview",
        "/api/analytics/trends",
        "/api/analytics/risk",
        "/api/analytics/model",
        "/api/analytics/audit",
        "/api/analytics/export/{fmt}",
    ):
        assert path in paths
    assert "cookieAuth" in response.json()["components"]["securitySchemes"]


# ------------------------------------------------------------------ US-07
def test_us07_health_operativo_y_documentado(client: TestClient) -> None:
    # Act
    response = client.get("/health")

    # Assert — operativo
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

    # Assert — documentado en OpenAPI
    paths = client.get("/api/openapi.json").json()["paths"]
    assert "/health" in paths
    assert "get" in paths["/health"]


def test_us07_predict_respuesta_auditable(client: TestClient) -> None:
    login(client)

    # Act
    response = client.post(
        "/predict",
        files={"image": ("foto.jpg", _image_bytes(), "image/jpeg")},
    )

    # Assert — etiqueta, score, hash SHA-256, version de modelo, tau y timestamp
    assert response.status_code == 200
    body = response.json()
    assert body["label"] in {"real", "fake"}
    assert 0.0 <= float(body["score"]) <= 1.0
    assert re.fullmatch(r"[a-f0-9]{64}", body["image_hash"])
    assert body["model_version"]
    assert 0.0 <= float(body["threshold"]) <= 1.0
    assert body["created_at"]


def test_us07_predict_documentado_en_openapi(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]
    assert "/predict" in paths
    assert "post" in paths["/predict"]


def test_asgi_entrypoint_registers_analytics_routes() -> None:
    # El servidor local arranca con `deteccion_imagenes_antifraude.web:app`:
    # el punto de entrada histórico debe exponer toda la API.
    from deteccion_imagenes_antifraude.web import app

    paths = app.openapi()["paths"]
    assert "/api/analytics/overview" in paths
    assert "/api/analytics/export/{fmt}" in paths


def test_protected_routes_require_session(client: TestClient) -> None:
    assert client.get("/api/cases").status_code == 401
    assert client.get("/api/dashboard").status_code == 401


def test_login_rejects_wrong_password(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "incorrecta"})
    assert response.status_code == 401


def test_login_sets_cookie_and_returns_permissions(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200
    assert "antifraude_session" in response.cookies
    payload = response.json()
    assert payload["user"]["role"] == "admin"
    assert payload["user"]["must_change_password"] is True
    assert "users:manage" in payload["user"]["permissions"]

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == ADMIN_EMAIL


def test_seed_admin_password_can_be_changed(client: TestClient) -> None:
    login(client)
    changed = client.post(
        "/api/auth/password",
        json={"current_password": ADMIN_PASSWORD, "new_password": "NuevaClave2026"},
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False
    client.post("/api/auth/logout")
    login(client, password="NuevaClave2026")


# ----------------------------------------------------------------- análisis
def test_analyze_creates_auditable_case(client: TestClient) -> None:
    login(client)
    data = analyze(client)

    case = data["case"]
    assert case["id"].startswith("C-")
    assert case["risk_level"] == "critical"
    assert case["status"] == "in_review"
    assert case["assigned_to"] == ADMIN_EMAIL
    assert case["review_level"] == 1
    assert case["review_level_label"] == "Nivel 1 · Analista"
    assert case["metadata"]["software"] == ["Adobe Photoshop 25.0"]
    assert case["detections"]["face_swap"]["status"] == "not_available"
    assert data["explanation"]["factors"]
    assert data["priority"] == "critical"

    detail = client.get(f"/api/cases/{case['id']}")
    assert detail.status_code == 200
    priority = detail.json()["explanation"]["priority"]
    assert priority["level"] == "critical"
    assert priority["is_fraud_verdict"] is False
    assert priority["reasons"]
    assert detail.json()["history"][0]["action"] == "case.created"
    assert detail.json()["history"][1]["action"] == "case.assigned"
    assert detail.json()["image_url"].startswith("/api/cases/")

    image = client.get(f"/api/cases/{case['id']}/image")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/")

    dashboard = client.get("/api/dashboard?days=30")
    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["kpis"]["total"] == 1
    assert body["kpis"]["fake"] == 1
    assert body["risk_distribution"]["critical"] == 1
    comparison = body["comparison"]
    assert comparison["available"] is True
    assert comparison["previous_period"]["date_to"] < comparison["period"]["date_from"]
    assert set(comparison["deltas"]) >= {"total", "fake", "critical", "avg_score"}

    audit = client.get("/api/audit")
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1
    assert any(item["action"] == "case.created" for item in audit.json()["items"])


def test_analyze_requires_responsible(client: TestClient) -> None:
    login(client)
    response = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 422
    assert "responsable" in response.json()["error"].lower()


def test_analyze_rejects_auditor_as_responsible(client: TestClient) -> None:
    login(client)
    create_user(client, email="auditor@empresa.com", role="auditor")
    response = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": "auditor@empresa.com"},
    )
    assert response.status_code == 422
    assert "auditor" in response.json()["error"].lower()


def test_clean_image_is_classified_as_real(app, settings: Settings) -> None:
    container = Container.build(
        settings,
        evaluator=_evaluator_factory(label="real", score=0.08),
        saliency=_fake_saliency,
        metadata_analyzer=_fake_metadata,
        forensics_analyzer=_fake_forensics,
    )
    with TestClient(create_app(container=container)) as client:
        login(client)
        data = analyze(client)
    assert data["case"]["result"] == "real"
    assert data["case"]["risk_level"] == "low"


def test_batch_analysis_reports_per_file_errors(client: TestClient) -> None:
    login(client)
    response = client.post(
        "/api/analyze/batch",
        files=[
            ("images", ("ok.jpg", _image_bytes(), "image/jpeg")),
            ("images", ("malo.txt", b"no es una imagen", "text/plain")),
        ],
        data={"assigned_to": ADMIN_EMAIL},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 1
    assert len(body["errors"]) == 1


def test_duplicate_evidence_requires_explicit_confirmation(client: TestClient) -> None:
    # Arrange
    login(client)
    first = analyze(client)

    # Act
    duplicate = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL},
    )

    # Assert: el 409 trae la información de la coincidencia.
    assert duplicate.status_code == 409
    details = duplicate.json()["details"]
    assert details["duplicate"]["case_id"] == first["case"]["id"]
    assert details["duplicate"]["assigned_to"] == ADMIN_EMAIL
    assert details["duplicate"]["result_label"] in {"Real", "Fake"}
    assert details["duplicate"]["created_at"]
    assert details["matches"] == 1

    # Solo con confirmación explícita se crea otro caso con el mismo hash.
    confirmed = analyze(client, confirm_duplicate=True)
    assert confirmed["case"]["image_hash"] == first["case"]["image_hash"]
    assert confirmed["case"]["id"] != first["case"]["id"]
    again = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL},
    )
    assert again.status_code == 409
    assert again.json()["details"]["matches"] == 2


def test_analyze_accepts_exactly_one_evidence_source(client: TestClient) -> None:
    # Arrange
    login(client)

    # Act
    neither = client.post("/api/analyze", data={"assigned_to": ADMIN_EMAIL})
    both = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL, "imagen_url": "https://example.com/foto.jpg"},
    )

    # Assert
    assert neither.status_code == 422
    assert both.status_code == 422
    assert "una sola evidencia" in both.json()["error"]


def test_analyze_from_url_records_provenance(settings: Settings, image_server_url: str) -> None:
    # Arrange: el servidor de prueba está en loopback, se habilita solo aquí.
    fetcher = UrlImageFetcher(
        max_bytes=settings.max_upload_bytes,
        timeout=5.0,
        address_allowed=lambda _address: True,
    )
    container = Container.build(
        settings,
        evaluator=_evaluator_factory(),
        saliency=_fake_saliency,
        metadata_analyzer=_fake_metadata,
        forensics_analyzer=_fake_forensics,
        url_fetcher=fetcher,
    )
    url = f"{image_server_url}/evidencia.png"

    with TestClient(create_app(container=container)) as client:
        login(client)

        # Act: vista previa y análisis de la misma URL.
        preview = client.post("/api/analyze/url-preview", json={"url": url})
        response = client.post(
            "/api/analyze",
            data={"imagen_url": url, "assigned_to": ADMIN_EMAIL},
        )

        # Assert
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("image/")
        assert preview.content
        assert response.status_code == 200, response.text
        case = response.json()["case"]
        assert case["evidence_source"] == "url"
        assert case["evidence_source_label"] == "URL externa"
        assert case["source_url"] == url
        assert case["downloaded_at"]
        assert len(case["image_hash"]) == 64

        detail = client.get(f"/api/cases/{case['id']}").json()
        assert detail["evidence_source"] == "url"
        assert detail["source_url"] == url

        # El flujo local mantiene la procedencia "Archivo local".
        local = analyze(client)
        assert local["case"]["evidence_source"] == "local"
        assert local["case"]["source_url"] is None
        assert local["case"]["downloaded_at"] is None

        # Errores amigables del origen remoto.
        missing = client.post(
            "/api/analyze/url-preview", json={"url": f"{image_server_url}/no-existe"}
        )
        not_image = client.post(
            "/api/analyze/url-preview", json={"url": f"{image_server_url}/texto"}
        )
        assert missing.status_code == 422
        assert "HTTP 404" in missing.json()["error"]
        assert not_image.status_code == 422
        assert "imagen" in not_image.json()["error"].lower()


# --------------------------------------------------------------- permisos
ANALYST = "analista@empresa.com"
SUPERVISOR = "supervisor@empresa.com"
AUDITOR = "auditor@empresa.com"
SUPPORT = "soporte@empresa.com"
TEAM_PASSWORD = "Analista2026!"


def _team(client: TestClient) -> None:
    """Crea los cuatro roles operativos con contraseña conocida."""
    create_user(client, email=ANALYST, role="analyst")
    create_user(client, email=SUPERVISOR, role="supervisor")
    create_user(client, email=AUDITOR, role="auditor")
    create_user(client, email=SUPPORT, role="support")


def _switch(client: TestClient, email: str, password: str = TEAM_PASSWORD) -> None:
    client.post("/api/auth/logout")
    login(client, email=email, password=password)


def _escalate(client: TestClient, case_id: str) -> dict:
    response = client.post(
        f"/api/cases/{case_id}/status",
        json={
            "status": "escalated",
            "reason": "La textura no coincide con una foto real; requiero supervision.",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _close(
    client: TestClient,
    case_id: str,
    *,
    decision: str = "fake",
    reason: str = "Peritaje confirmo la alteracion del documento.",
) -> dict:
    response = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": reason, "decision": decision},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _closed_case(client: TestClient, *, closer: str = "analyst") -> str:
    """Caso cerrado por el nivel indicado, listo para la validación del auditor."""
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)
    if closer == "supervisor":
        _escalate(client, case_id)
        _switch(client, SUPERVISOR)
    _close(client, case_id)
    return case_id


def test_analyst_closes_with_classification_and_auditor_confirms(
    client: TestClient,
) -> None:
    # Arrange
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)
    assert client.get("/api/users").status_code == 403

    # Act
    closed = _close(client, case_id, decision="real")

    # Assert
    assert closed["status"] == "closed"
    assert closed["decision"] == "real"
    assert closed["decision_by"] == ANALYST
    assert closed["closed_by"] == ANALYST
    assert closed["closed_by_role"] == "analyst"
    assert closed["audit_validation"] == "pending"
    assert closed["review_level"] == 3
    assert "analista" in closed["status_detail_label"]

    # El analista no puede validar su propio cierre.
    denied = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})
    assert denied.status_code == 403

    _switch(client, AUDITOR)
    validated = client.post(
        f"/api/cases/{case_id}/validate",
        json={"confirmed": True, "reason": "Evidencia y decision consistentes."},
    )
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["status"] == "definitive"
    assert body["audit_validation"] == "confirmed"
    assert body["audit_validated_by"] == AUDITOR
    assert body["decision"] == "real"
    assert body["is_definitive"] is True

    # El auditor no clasifica ni opera transiciones de caso.
    cannot_close = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": "Intento sin permiso."},
    )
    assert cannot_close.status_code == 403

    history = client.get(f"/api/cases/{case_id}/audit").json()
    assert any(event["action"] == "case.closed" for event in history)
    assert any(event["action"] == "case.validated" for event in history)


def test_auditor_rejects_closure_and_case_returns(client: TestClient) -> None:
    # Arrange
    case_id = _closed_case(client)
    _switch(client, AUDITOR)

    # Act
    missing = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": False, "reason": ""})
    rejected = client.post(
        f"/api/cases/{case_id}/validate",
        json={
            "confirmed": False,
            "reason": "La clasificacion no coincide con la evidencia revisada.",
        },
    )

    # Assert
    assert missing.status_code == 422
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["status"] == "returned"
    assert body["audit_validation"] == "rejected"
    assert (
        body["audit_validation_note"] == "La clasificacion no coincide con la evidencia revisada."
    )
    assert body["decision"] is None
    assert body["closed_at"] is None
    notes = client.get(f"/api/cases/{case_id}/notes").json()
    assert any("Devuelto por auditoria" in item["note"] for item in notes)
    history = client.get(f"/api/cases/{case_id}/audit").json()
    assert any(event["action"] == "case.returned" for event in history)

    # El analista retoma el caso devuelto y lo cierra de nuevo.
    _switch(client, ANALYST)
    closed_again = _close(client, case_id, decision="real")
    assert closed_again["status"] == "closed"
    assert closed_again["decision"] == "real"


def test_analyst_escalates_with_note_and_supervisor_closes(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)

    # La escalación exige nota obligatoria.
    missing = client.post(
        f"/api/cases/{case_id}/status", json={"status": "escalated", "reason": ""}
    )
    assert missing.status_code == 422

    # Act
    escalated = _escalate(client, case_id)

    # Assert
    assert escalated["status"] == "escalated"
    assert escalated["review_level"] == 2
    notes = client.get(f"/api/cases/{case_id}/notes").json()
    assert any("textura" in item["note"] for item in notes)

    # Ya escalado, el analista no puede cerrarlo.
    premature = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "Cierre indebido.", "decision": "fake"},
    )
    assert premature.status_code == 409

    _switch(client, SUPERVISOR)
    closed = _close(client, case_id, decision="fake")
    assert closed["closed_by"] == SUPERVISOR
    assert closed["closed_by_role"] == "supervisor"
    assert "supervisor" in closed["status_detail_label"]

    # El supervisor tampoco valida el cierre.
    assert (
        client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True}).status_code == 403
    )

    dashboard = client.get("/api/dashboard").json()
    assert dashboard["status_distribution"]["closed"] == 1
    assert dashboard["kpis"]["pending_validation"] == 1
    assert dashboard["kpis"]["open_cases"] == 0

    history = client.get(f"/api/cases/{case_id}/audit").json()
    assert any(event["action"] == "case.escalated" for event in history)
    assert any(event["action"] == "case.closed" for event in history)


def test_close_requires_classification_and_observations(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)

    # Act
    no_decision = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "Observacion suficiente."},
    )
    no_reason = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "", "decision": "fake"},
    )
    invalid = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "Observacion suficiente.", "decision": "quizas"},
    )

    # Assert
    assert no_decision.status_code == 422
    assert no_reason.status_code == 422
    assert invalid.status_code == 422


def test_analyst_cannot_close_a_case_assigned_to_someone_else(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    create_user(client, email="analista2@empresa.com", role="analyst")
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, "analista2@empresa.com")

    # Act
    response = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "Cierre sin ser el responsable.", "decision": "fake"},
    )

    # Assert
    assert response.status_code == 403


def test_validation_requires_a_closed_case(client: TestClient) -> None:
    # Arrange
    login(client)
    case_id = analyze(client)["case"]["id"]

    # Act
    response = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})

    # Assert
    assert response.status_code == 409


def test_admin_closes_validates_and_reopens(client: TestClient) -> None:
    # Arrange
    login(client)
    case_id = analyze(client)["case"]["id"]

    # Act
    closed = _close(client, case_id, decision="fake")
    validated = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})
    missing_reason = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": ""},
    )
    reopened = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": "Nueva evidencia aportada por el cliente."},
    )

    # Assert
    assert closed["closed_by"] == ADMIN_EMAIL
    assert closed["closed_by_role"] == "admin"
    assert validated.status_code == 200
    assert validated.json()["status"] == "definitive"
    assert missing_reason.status_code == 422
    assert reopened.status_code == 200, reopened.text
    body = reopened.json()
    assert body["status"] == "in_review"
    assert body["closed_at"] is None
    assert body["closed_by"] is None
    assert body["decision"] is None
    assert body["audit_validation"] is None
    assert body["resolution"] is None
    history = client.get(f"/api/cases/{case_id}/audit").json()
    assert any(event["action"] == "case.reopened" for event in history)


def test_reopen_is_denied_to_non_admin(client: TestClient) -> None:
    # Arrange: cierre del supervisor validado por el auditor.
    case_id = _closed_case(client, closer="supervisor")
    _switch(client, AUDITOR)
    confirmed = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})
    assert confirmed.status_code == 200

    # Act / Assert
    for email in (ANALYST, SUPERVISOR, AUDITOR):
        _switch(client, email)
        denied = client.post(
            f"/api/cases/{case_id}/status",
            json={
                "status": "in_review",
                "reason": "Intento de reapertura sin permiso.",
            },
        )
        assert denied.status_code == 403, f"{email}: {denied.text}"


def test_auditor_reviews_closed_case_without_assigning_or_risk(
    client: TestClient,
) -> None:
    # Arrange
    case_id = _closed_case(client)
    _switch(client, AUDITOR)

    # Assert: lectura, nota y reporte; sin reasignar ni cambiar prioridad.
    assert client.get("/api/cases").status_code == 200
    assert client.get("/api/audit").status_code == 200
    note = client.post(
        f"/api/cases/{case_id}/notes", json={"note": "Revisado el borde del documento."}
    )
    assert note.status_code == 201
    assert client.post(f"/api/cases/{case_id}/assign", json={"email": ANALYST}).status_code == 403
    assert (
        client.post(
            f"/api/cases/{case_id}/risk",
            json={"risk_level": "medium", "reason": "Ajuste sin permiso."},
        ).status_code
        == 403
    )
    pdf = client.get(f"/api/cases/{case_id}/report")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")


def test_support_creates_cases_and_assigns_only_analysts(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    _switch(client, SUPPORT)

    # Act
    assignable = client.get("/api/users/assignable")
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    forbidden_responsible = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": SUPERVISOR},
    )
    forbidden_assign = client.post(f"/api/cases/{case_id}/assign", json={"email": SUPERVISOR})
    allowed_assign = client.post(f"/api/cases/{case_id}/assign", json={"email": ANALYST})
    forbidden_close = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "closed", "reason": "Cierre indebido.", "decision": "fake"},
    )
    forbidden_validate = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})

    # Assert
    assert assignable.status_code == 200
    assert [item["email"] for item in assignable.json()] == [ANALYST]
    assert forbidden_responsible.status_code == 422
    assert "analistas" in forbidden_responsible.json()["error"].lower()
    assert forbidden_assign.status_code == 422
    assert allowed_assign.status_code == 200
    assert forbidden_close.status_code == 403
    assert forbidden_validate.status_code == 403


def test_cases_filter_by_responsible(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    analyst_case = analyze(client, assigned_to=ANALYST)["case"]["id"]
    supervisor_case = analyze(client, assigned_to=SUPERVISOR)["case"]["id"]
    admin_case = analyze(client)["case"]["id"]

    # Act
    by_analyst = client.get("/api/cases", params={"assigned_to": ANALYST})
    alias = client.get("/api/cases", params={"responsable": SUPERVISOR})
    combined = client.get("/api/cases", params={"assigned_to": ANALYST, "status": "in_review"})
    without_matches = client.get("/api/cases", params={"assigned_to": "nadie@empresa.com"})
    exported = client.get("/api/cases/export", params={"assigned_to": ANALYST})
    responsibles = client.get("/api/cases/responsibles")

    # Assert
    assert by_analyst.status_code == 200
    assert [item["id"] for item in by_analyst.json()["items"]] == [analyst_case]
    assert [item["id"] for item in alias.json()["items"]] == [supervisor_case]
    assert [item["id"] for item in combined.json()["items"]] == [analyst_case]
    assert without_matches.json()["total"] == 0
    assert analyst_case in exported.text
    assert supervisor_case not in exported.text
    assert admin_case not in exported.text

    assert responsibles.status_code == 200
    emails = {item["email"] for item in responsibles.json()}
    assert {ANALYST, SUPERVISOR, ADMIN_EMAIL} <= emails
    assert AUDITOR not in emails
    assert SUPPORT not in emails


def test_cases_search_by_hash_exact_and_partial(client: TestClient) -> None:
    # Arrange: dos evidencias distintas generan hashes distintos.
    login(client)
    first = analyze(client)["case"]
    second = analyze(client, payload=_image_bytes(size=(64, 64)))["case"]
    digest = first["image_hash"]
    assert digest != second["image_hash"]

    # Act
    exact = client.get("/api/cases", params={"hash": digest})
    prefix = client.get("/api/cases", params={"hash": digest[:12]})
    middle = client.get("/api/cases", params={"hash": digest[20:40]})
    prefixed = client.get("/api/cases", params={"hash": f"sha256:{digest[:12]}"})
    unknown = client.get("/api/cases", params={"hash": "0" * 64})
    combined = client.get(
        "/api/cases",
        params={"hash": digest[:12], "assigned_to": ADMIN_EMAIL, "status": "in_review"},
    )
    exported = client.get("/api/cases/export", params={"hash": digest[:12]})

    # Assert: el hash completo es exacto; los fragmentos son parciales.
    assert [item["id"] for item in exact.json()["items"]] == [first["id"]]
    assert [item["id"] for item in prefix.json()["items"]] == [first["id"]]
    assert [item["id"] for item in middle.json()["items"]] == [first["id"]]
    assert [item["id"] for item in prefixed.json()["items"]] == [first["id"]]
    assert unknown.json()["total"] == 0
    assert [item["id"] for item in combined.json()["items"]] == [first["id"]]
    assert first["id"] in exported.text
    assert second["id"] not in exported.text


def test_similar_cases_by_perceptual_hash(client: TestClient) -> None:
    # Arrange: reescalado conserva estructura (SHA distinto, pHash parecido);
    # un patrón distinto debe quedar fuera.
    login(client)
    base = analyze(client, payload=_pattern_image_bytes())["case"]
    resized = analyze(client, payload=_pattern_image_bytes(size=(192, 192)))["case"]
    different = analyze(client, payload=_pattern_image_bytes(stripes=True))["case"]

    # Act
    similar = client.get(f"/api/cases/{base['id']}/similar")
    detail = client.get(f"/api/cases/{base['id']}").json()

    # Assert
    assert len(base["perceptual_hash"]) == 16
    assert similar.status_code == 200
    ids = [item["case_id"] for item in similar.json()]
    assert resized["id"] in ids
    assert different["id"] not in ids
    assert similar.json()[0]["similarity"] >= 90
    assert any(item["case_id"] == resized["id"] for item in detail["similar_cases"])


def test_note_can_be_edited_by_author_or_admin(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)
    created = client.post(
        f"/api/cases/{case_id}/notes", json={"note": "Primera version del hallazgo."}
    )
    assert created.status_code == 201
    note_id = created.json()["id"]

    # Act: el autor corrige su observacion.
    edited = client.patch(
        f"/api/cases/{case_id}/notes/{note_id}",
        json={"note": "Version corregida del hallazgo."},
    )

    # Assert
    assert edited.status_code == 200, edited.text
    assert edited.json()["note"] == "Version corregida del hallazgo."
    assert edited.json()["is_edited"] is True
    assert edited.json()["edited_by"] == ANALYST

    # Otra persona sin ser administracion no puede editarla.
    _switch(client, SUPERVISOR)
    denied = client.patch(f"/api/cases/{case_id}/notes/{note_id}", json={"note": "Intento ajeno."})
    assert denied.status_code == 403

    # Administracion puede corregir cualquier observacion.
    _switch(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    admin_edit = client.patch(
        f"/api/cases/{case_id}/notes/{note_id}", json={"note": "Ajuste de administracion."}
    )
    assert admin_edit.status_code == 200
    assert admin_edit.json()["edited_by"] == ADMIN_EMAIL

    history = client.get(f"/api/cases/{case_id}/audit").json()
    assert any(event["action"] == "case.note_edited" for event in history)


def test_dashboard_operativo_con_sla_y_por_responsable(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]

    # Act
    body = client.get("/api/dashboard").json()

    # Assert
    assert body["kpis"]["assigned"] == 1
    assert body["kpis"]["pending"] == 1
    assert body["sla"]["targets"]["assignment_minutes"] == 60
    assert body["sla"]["targets"]["review_hours"] == 24
    assert body["sla"]["targets"]["close_hours"] == 72
    assert body["sla"]["open"]["ok"] == 1
    assert body["by_responsible"][0]["email"] == ANALYST
    assert body["by_responsible"][0]["active"] == 1
    assert body["by_responsible"][0]["resolved"] == 0

    # Cierre validado: el responsable acumula un caso resuelto.
    _switch(client, ANALYST)
    _close(client, case_id)
    _switch(client, AUDITOR)
    validated = client.post(f"/api/cases/{case_id}/validate", json={"confirmed": True})
    assert validated.status_code == 200
    body = client.get("/api/dashboard").json()
    assert body["kpis"]["definitive"] == 1
    assert body["by_responsible"][0]["resolved"] == 1
    assert body["by_responsible"][0]["resolution_rate"] == 1.0


def test_queue_sort_orders_by_risk_and_age(client: TestClient) -> None:
    # Arrange: mismo riesgo y score; la antigüedad define el orden.
    login(client)
    ids = [analyze(client)["case"]["id"] for _ in range(3)]

    # Act
    queue = client.get("/api/cases", params={"sort": "queue"}).json()["items"]

    # Assert
    assert [item["id"] for item in queue] == ids


def test_only_admin_manages_users(client: TestClient) -> None:
    login(client)
    create_user(client, email="supervisor2@empresa.com", role="supervisor")
    created = client.post(
        "/api/users",
        json={
            "email": "nuevo@empresa.com",
            "full_name": "Nuevo Analista",
            "role": "analyst",
            "password": "Analista2026!",
        },
    )
    assert created.status_code == 201
    user_id = created.json()["id"]
    updated = client.patch(f"/api/users/{user_id}", json={"role": "auditor"})
    assert updated.status_code == 200
    assert updated.json()["role"] == "auditor"
    client.post("/api/auth/logout")

    login(client, email="supervisor2@empresa.com", password="Analista2026!")
    assert client.get("/api/users").status_code == 403
    assert (
        client.post(
            "/api/users",
            json={
                "email": "otro@empresa.com",
                "full_name": "Otro Usuario",
                "role": "analyst",
                "password": "Analista2026!",
            },
        ).status_code
        == 403
    )


def test_assign_and_change_risk_are_supervision_actions(client: TestClient) -> None:
    login(client)
    create_user(client, email="supervisor3@empresa.com", role="supervisor")
    create_user(client, email="analista3@empresa.com", role="analyst")
    create_user(client, email="auditor3@empresa.com", role="auditor")
    create_user(client, email="soporte3@empresa.com", role="support")
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="supervisor3@empresa.com", password="Analista2026!")
    assigned = client.post(f"/api/cases/{case_id}/assign", json={"email": "analista3@empresa.com"})
    assert assigned.status_code == 200
    assert assigned.json()["assigned_to"] == "analista3@empresa.com"

    # Ni un auditor ni soporte TI pueden ser responsables.
    auditor = client.post(f"/api/cases/{case_id}/assign", json={"email": "auditor3@empresa.com"})
    assert auditor.status_code == 422
    support = client.post(f"/api/cases/{case_id}/assign", json={"email": "soporte3@empresa.com"})
    assert support.status_code == 422

    risk = client.post(
        f"/api/cases/{case_id}/risk",
        json={"risk_level": "medium", "reason": "Contexto verificado"},
    )
    assert risk.status_code == 200
    assert risk.json()["risk_level"] == "medium"

    # La asignación es obligatoria: no se puede liberar el caso.
    released = client.post(f"/api/cases/{case_id}/assign", json={"email": None})
    assert released.status_code == 422


# -------------------------------------------------------------- compatibilidad
def test_legacy_predict_keeps_payload_shape(client: TestClient) -> None:
    login(client)
    response = client.post(
        "/predict",
        files={"image": ("foto.jpg", _image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["case_id"].startswith("C-")
    assert body["priority"] == "critical"
    assert body["label"] == "fake"
    assert body["explanation"]["factors"]

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["cases"] == 1


def test_case_export_csv(client: TestClient) -> None:
    login(client)
    analyze(client)
    response = client.get("/api/cases/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "caso" in response.text
    assert "hash_sha256" in response.text


def test_alerts_endpoint_resume_alertas_operativas(client: TestClient) -> None:
    # Arrange
    assert client.get("/api/alerts").status_code == 401
    login(client)
    analyze(client)

    # Act
    response = client.get("/api/alerts")

    # Assert
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body["by_severity"]) == {"critical", "warning", "info"}
    assert isinstance(body["alerts"], list)
    assert body["generated_at"]


# ------------------------------------------------------------ inteligencia
def test_analytics_endpoints_and_executive_exports(client: TestClient) -> None:
    # Arrange: un caso cerrado y clasificado alimenta la matriz de confusion.
    login(client)
    _team(client)
    case_id = analyze(client, assigned_to=ANALYST)["case"]["id"]
    _switch(client, ANALYST)
    _close(client, case_id)
    _switch(client, ADMIN_EMAIL, ADMIN_PASSWORD)

    # Act
    overview = client.get("/api/analytics/overview?days=30")
    drift = client.get("/api/analytics/drift?days=30")
    trends = client.get("/api/analytics/trends?days=30&period=week")
    risk = client.get("/api/analytics/risk?days=30")
    model = client.get("/api/analytics/model?days=30")
    audit = client.get("/api/analytics/audit?days=30")

    # Assert
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["kpis"]["total"] >= 1
    assert body["kpis"]["labeled"] == 1
    assert set(body["risk_distribution"]) >= {"critical", "high", "medium", "low"}
    assert body["score"]["histogram"]["bins"] == 20
    assert body["daily"]
    assert "critical" in body["attention"]
    assert body["executive_summary"]["source"] == "rules"

    assert drift.status_code == 200, drift.text
    drift_body = drift.json()
    assert drift_body["minimum_sample"] == 10
    assert drift_body["insufficient"] is True
    assert drift_body["current"]["total"] >= 1
    assert drift_body["interpretation"]
    assert body["executive_summary"]["headline"]
    assert body["executive_summary"]["bullets"]

    assert trends.status_code == 200, trends.text
    assert trends.json()["period"] == "week"
    assert trends.json()["series"]["day"]

    assert risk.status_code == 200, risk.text
    assert risk.json()["matrix"]["cells"]

    assert model.status_code == 200, model.text
    assert model.json()["confusion"]["total"] == 1
    assert model.json()["confusion"]["metrics"]["agreement_rate"] == 1.0

    assert audit.status_code == 200, audit.text
    assert audit.json()["total"] >= 1
    assert len(audit.json()["activity_heatmap"]["values"]) == 7

    csv_export = client.get("/api/analytics/export/csv?days=30")
    xlsx_export = client.get("/api/analytics/export/xlsx?days=30")
    pdf_export = client.get("/api/analytics/export/pdf?days=30")
    assert csv_export.status_code == 200
    assert csv_export.headers["content-type"].startswith("text/csv")
    assert "clasificacion_humana" in csv_export.text
    assert xlsx_export.status_code == 200
    assert xlsx_export.content[:2] == b"PK"
    assert pdf_export.status_code == 200
    assert pdf_export.content[:4] == b"%PDF"


def test_analytics_requires_dashboard_permission(client: TestClient) -> None:
    # Arrange
    login(client)
    _team(client)

    # Act
    _switch(client, SUPPORT)
    response = client.get("/api/analytics/overview?days=30")

    # Assert
    assert response.status_code == 403


def test_analytics_rejects_invalid_filters(client: TestClient) -> None:
    # Arrange
    login(client)

    # Act
    inverted = client.get("/api/analytics/overview?date_from=2026-02-01&date_to=2026-01-01")
    invalid_risk = client.get("/api/analytics/overview?risk=unknown")

    # Assert
    assert inverted.status_code == 422
    assert invalid_risk.status_code == 422


# ---------------------------------------------------------------------- IA
def test_ai_capabilities_y_explicacion_de_caso(client: TestClient) -> None:
    # Arrange
    assert client.get("/api/ai/capabilities").status_code == 401
    login(client)
    case_id = analyze(client)["case"]["id"]

    # Act
    capabilities = client.get("/api/ai/capabilities")
    run = client.post("/api/ai/run", json={"capability": "explain_case", "case_id": case_id})
    search = client.get("/api/ai/search?q=documento")
    index = client.post("/api/ai/index")
    chat = client.post(
        "/api/ai/run",
        json={
            "capability": "review_chat",
            "case_id": case_id,
            "question": "¿Qué debo revisar primero?",
        },
    )
    unknown = client.post("/api/ai/run", json={"capability": "no-existe"})

    # Assert
    assert capabilities.status_code == 200, capabilities.text
    body = capabilities.json()
    assert body["provider"]["key"] == "none"
    assert any(item["key"] == "explain_case" and item["available"] for item in body["capabilities"])
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "ok"
    assert run.json()["citations"]
    assert any(
        item["key"] == "draft_note" and not item["available"] for item in body["capabilities"]
    )
    assert search.status_code == 200, search.text
    assert search.json()["available"] is False
    assert search.json()["hint"]
    assert index.status_code == 200, index.text
    assert index.json()["available"] is False
    assert client.get("/api/ai/search?q=").status_code == 422
    assert chat.status_code == 200, chat.text
    assert chat.json()["details"]["decision"] == "humana"
    assert unknown.status_code == 422


# ------------------------------------------------------------------ API v1
def test_v1_health_contract(client: TestClient) -> None:
    # Act
    response = client.get("/api/v1/health")

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__


def test_v1_predict_contract_delgado(client: TestClient) -> None:
    # Arrange
    login(client)

    # Act
    response = client.post(
        "/api/v1/predict",
        files={"image": ("foto.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL, "confirm_duplicate": "true"},
    )

    # Assert
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"etiqueta", "probabilidad", "modelo"}
    assert body["etiqueta"] in {"real", "fake"}
    assert 0.0 <= body["probabilidad"] <= 1.0
    assert isinstance(body["modelo"], str) and body["modelo"]


def test_v1_predict_requires_session(client: TestClient) -> None:
    # Act
    response = client.post(
        "/api/v1/predict",
        files={"image": ("foto.jpg", _image_bytes(), "image/jpeg")},
    )

    # Assert
    assert response.status_code == 401


def test_v1_predict_rejects_tau_out_of_range(client: TestClient) -> None:
    # Arrange
    login(client)

    # Act
    response = client.post(
        "/api/v1/predict",
        files={"image": ("foto.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL, "tau": "1.5"},
    )

    # Assert
    assert response.status_code == 422


def test_v1_contract_is_documented(client: TestClient) -> None:
    # Act
    schema = client.get("/api/openapi.json").json()

    # Assert
    assert "/api/v1/predict" in schema["paths"]
    assert "/api/v1/health" in schema["paths"]
    assert "PrediccionResponse" in schema["components"]["schemas"]
    assert "SaludResponse" in schema["components"]["schemas"]


def test_prediccion_rechaza_probabilidad_fuera_de_rango() -> None:
    # Act / Assert
    with pytest.raises(PydanticValidationError):
        PrediccionResponse(etiqueta="fake", probabilidad=1.2, modelo="modelo")


def test_root_health_contract(client: TestClient) -> None:
    # Act
    response = client.get("/health")
    schema = client.get("/api/openapi.json").json()

    # Assert
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
    ref = schema["paths"]["/health"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]["$ref"]
    assert ref.endswith("/SaludResponse")
