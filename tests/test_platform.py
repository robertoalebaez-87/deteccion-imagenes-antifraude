"""Pruebas de la plataforma empresarial: API, permisos y trazabilidad.

Se sustituye el modelo de inferencia por un evaluador determinista para que
las pruebas no dependan de torch ni del artefacto entrenado.
"""

from __future__ import annotations

import hashlib
import io
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from deteccion_imagenes_antifraude.api.app import create_app
from deteccion_imagenes_antifraude.container import Container
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation, EvaluationOutcome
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


def _image_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (512, 512), (118, 92, 74)).save(buffer, format="JPEG")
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


def analyze(client: TestClient, name: str = "evidencia.jpg") -> dict:
    response = client.post(
        "/api/analyze",
        files={"image": (name, _image_bytes(), "image/jpeg")},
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
    for path in ("/api/auth/login", "/api/analyze", "/api/cases", "/api/dashboard"):
        assert path in paths
    assert "cookieAuth" in response.json()["components"]["securitySchemes"]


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
    assert case["status"] == "pending"
    assert case["metadata"]["software"] == ["Adobe Photoshop 25.0"]
    assert case["detections"]["face_swap"]["status"] == "not_available"
    assert data["explanation"]["factors"]
    assert data["priority"] == "critical"

    detail = client.get(f"/api/cases/{case['id']}")
    assert detail.status_code == 200
    assert detail.json()["history"][0]["action"] == "case.created"
    assert detail.json()["image_url"].startswith("/api/cases/")

    image = client.get(f"/api/cases/{case['id']}/image")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/")

    dashboard = client.get("/api/dashboard")
    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["kpis"]["total"] == 1
    assert body["kpis"]["fake"] == 1
    assert body["risk_distribution"]["critical"] == 1

    audit = client.get("/api/audit")
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1
    assert any(item["action"] == "case.created" for item in audit.json()["items"])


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
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 1
    assert len(body["errors"]) == 1


# --------------------------------------------------------------- permisos
def test_analyst_can_review_but_not_decide(client: TestClient) -> None:
    login(client)
    create_user(client, email="analista@empresa.com", role="analyst")
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="analista@empresa.com", password="Analista2026!")
    assert client.get("/api/users").status_code == 403

    note = client.post(f"/api/cases/{case_id}/notes", json={"note": "Revisar borde del documento."})
    assert note.status_code == 201

    review = client.post(f"/api/cases/{case_id}/status", json={"status": "in_review", "reason": ""})
    assert review.status_code == 200
    assert review.json()["status"] == "in_review"
    assert review.json()["assigned_to"] == "analista@empresa.com"

    forbidden = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": "Documento alterado confirmado."},
    )
    assert forbidden.status_code == 403


def test_supervisor_closes_case_and_requires_reason(client: TestClient) -> None:
    login(client)
    create_user(client, email="supervisor@empresa.com", role="supervisor")
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="supervisor@empresa.com", password="Analista2026!")
    client.post(f"/api/cases/{case_id}/status", json={"status": "in_review"})

    missing_reason = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": ""},
    )
    assert missing_reason.status_code == 422

    closed = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": "Peritaje confirmo la alteracion."},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "confirmed_fraud"
    assert closed.json()["closed_at"]

    again = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "discarded", "reason": "Intento posterior al cierre."},
    )
    assert again.status_code == 409


def test_analyst_requests_audit_and_supervisor_decides(client: TestClient) -> None:
    login(client)
    create_user(client, email="analista@empresa.com", role="analyst")
    create_user(client, email="supervisor@empresa.com", role="supervisor")
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="analista@empresa.com", password="Analista2026!")
    client.post(f"/api/cases/{case_id}/status", json={"status": "in_review"})

    missing_reason = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "audit", "reason": ""},
    )
    assert missing_reason.status_code == 422

    audit = client.post(
        f"/api/cases/{case_id}/status",
        json={
            "status": "audit",
            "reason": "La textura no es consistente; requiere criterio del auditor.",
        },
    )
    assert audit.status_code == 200
    assert audit.json()["status"] == "audit"

    dashboard = client.get("/api/dashboard").json()
    assert dashboard["status_distribution"]["audit"] == 1
    assert dashboard["kpis"]["open_cases"] == 1

    forbidden = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": "Decision sin supervision."},
    )
    assert forbidden.status_code == 403
    client.post("/api/auth/logout")

    login(client, email="supervisor@empresa.com", password="Analista2026!")
    decided = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": "Auditoria confirmo la manipulacion."},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "confirmed_fraud"

    history = client.get(f"/api/cases/{case_id}/audit")
    assert history.status_code == 200
    assert any(event["action"] == "case.audit_requested" for event in history.json())


def test_closed_case_can_be_reopened_only_by_supervision(client: TestClient) -> None:
    login(client)
    create_user(client, email="analista@empresa.com", role="analyst")
    case_id = analyze(client)["case"]["id"]
    client.post(f"/api/cases/{case_id}/status", json={"status": "in_review"})
    closed = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "confirmed_fraud", "reason": "Peritaje confirmo la alteracion."},
    )
    assert closed.status_code == 200
    assert closed.json()["closed_at"]
    client.post("/api/auth/logout")

    login(client, email="analista@empresa.com", password="Analista2026!")
    denied = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": "Nueva evidencia aportada por el cliente."},
    )
    assert denied.status_code == 403
    client.post("/api/auth/logout")

    login(client)
    missing_reason = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": ""},
    )
    assert missing_reason.status_code == 422

    reopened = client.post(
        f"/api/cases/{case_id}/status",
        json={"status": "in_review", "reason": "Nueva evidencia aportada por el cliente."},
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "in_review"
    assert reopened.json()["closed_at"] is None
    assert reopened.json()["closed_by"] is None
    assert reopened.json()["resolution"] is None

    history = client.get(f"/api/cases/{case_id}/audit")
    assert any(event["action"] == "case.reopened" for event in history.json())


def test_auditor_is_read_only_except_pdf(client: TestClient) -> None:
    login(client)
    create_user(client, email="auditor@empresa.com", role="auditor")
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="auditor@empresa.com", password="Analista2026!")
    assert client.get("/api/cases").status_code == 200
    assert client.get("/api/audit").status_code == 200
    assert (
        client.post(f"/api/cases/{case_id}/notes", json={"note": "No permitido"}).status_code == 403
    )
    assert (
        client.post(f"/api/cases/{case_id}/status", json={"status": "in_review"}).status_code == 403
    )
    pdf = client.get(f"/api/cases/{case_id}/report")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
    assert (
        client.post(
            "/api/send-report",
            json={"case_id": case_id, "recipients": ["jefe@empresa.com"]},
        ).status_code
        == 403
    )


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
    case_id = analyze(client)["case"]["id"]
    client.post("/api/auth/logout")

    login(client, email="supervisor3@empresa.com", password="Analista2026!")
    assigned = client.post(
        f"/api/cases/{case_id}/assign", json={"email": "supervisor3@empresa.com"}
    )
    assert assigned.status_code == 200
    assert assigned.json()["assigned_to"] == "supervisor3@empresa.com"

    risk = client.post(
        f"/api/cases/{case_id}/risk",
        json={"risk_level": "medium", "reason": "Contexto verificado"},
    )
    assert risk.status_code == 200
    assert risk.json()["risk_level"] == "medium"

    released = client.post(f"/api/cases/{case_id}/assign", json={"email": None})
    assert released.status_code == 200
    assert released.json()["assigned_to"] is None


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
