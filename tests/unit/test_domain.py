"""Pruebas unitarias de la capa de dominio (patrón AAA).

Cubre la matriz de permisos, las utilidades de fecha, los modelos inmutables,
las enumeraciones y los errores con código HTTP. Son las reglas de negocio que
sostienen la autorización y el ciclo de vida de los casos.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from deteccion_imagenes_antifraude.domain import errors
from deteccion_imagenes_antifraude.domain.clock import format_duration, parse_iso, to_iso
from deteccion_imagenes_antifraude.domain.enums import (
    AuditValidation,
    CaseResult,
    CaseStatus,
    DetectionStatus,
    RiskLevel,
    Role,
)
from deteccion_imagenes_antifraude.domain.models import AuditEvent, Case, CaseNote, User
from deteccion_imagenes_antifraude.domain.permissions import (
    ALL_PERMISSIONS,
    ALLOWED_TRANSITIONS,
    can_be_responsible,
    has_permission,
    permissions_for,
)


def _now() -> datetime:
    return datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _make_case(**overrides: object) -> Case:
    values: dict[str, object] = {
        "id": "C-1",
        "created_at": _now(),
        "updated_at": _now(),
        "status": CaseStatus.IN_REVIEW,
        "risk_level": RiskLevel.MEDIUM,
        "result": CaseResult.FAKE,
        "score": 0.82,
        "threshold": 0.5,
        "image_hash": "a" * 64,
        "image_filename": "foto.jpg",
        "image_format": "jpeg",
        "image_size_bytes": 2048,
        "image_width": 100,
        "image_height": 100,
        "model_version": "king1oo1/deepfake-model",
        "source": "local",
        "low_confidence": False,
        "recommendation": "review_priority",
        "audit_line": 1,
        "retention_days": 365,
        "created_by": "u-1",
        "created_by_name": "Analista",
    }
    values.update(overrides)
    return Case(**values)


# --- permissions -----------------------------------------------------------


def test_admin_tiene_todos_los_permisos() -> None:
    # Arrange / Act
    granted = permissions_for(Role.ADMIN)

    # Assert
    assert granted == ALL_PERMISSIONS


def test_support_solo_ingesta_consulta_y_asignacion() -> None:
    # Arrange / Act
    granted = permissions_for(Role.SUPPORT)

    # Assert
    assert "analysis:run" in granted
    assert "cases:read" in granted
    assert "cases:assign" in granted
    assert "cases:decide" not in granted
    assert "cases:audit" not in granted


def test_auditor_no_puede_reabrir_ni_escalar() -> None:
    # Arrange / Act
    granted = permissions_for(Role.AUDITOR)

    # Assert
    assert "cases:audit" in granted
    assert "cases:reopen" not in granted
    assert "cases:escalate" not in granted
    assert "cases:decide" not in granted


def test_has_permission_acepta_rol_como_string() -> None:
    # Arrange / Act
    result = has_permission("analyst", "cases:decide")

    # Assert
    assert result is True


def test_rol_desconocido_lanza_value_error() -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValueError):
        permissions_for("navegante-espacial")


def test_has_permission_rol_desconocido_lanza_value_error() -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValueError):
        has_permission("navegante-espacial", "cases:read")


def test_support_solo_asigna_a_analistas() -> None:
    # Arrange / Act / Assert
    assert can_be_responsible(Role.SUPPORT, Role.ANALYST) is True
    assert can_be_responsible(Role.SUPPORT, Role.SUPERVISOR) is False
    assert can_be_responsible(Role.SUPPORT, Role.AUDITOR) is False


def test_nadie_puede_asignar_a_auditor_ni_support() -> None:
    # Arrange / Act / Assert
    assert can_be_responsible(Role.ADMIN, Role.AUDITOR) is False
    assert can_be_responsible(Role.ADMIN, Role.SUPPORT) is False
    assert can_be_responsible(Role.SUPERVISOR, Role.ANALYST) is True


def test_transiciones_de_estado_vigentes() -> None:
    # Arrange / Act
    transitions = ALLOWED_TRANSITIONS

    # Assert
    assert transitions["pending"] == ()
    assert transitions["in_review"] == ("escalated", "closed")
    assert transitions["escalated"] == ("closed",)
    assert transitions["closed"] == ()
    assert transitions["definitive"] == ("in_review",)


# --- clock -----------------------------------------------------------------


def test_to_iso_none_devuelve_none() -> None:
    # Arrange / Act
    result = to_iso(None)

    # Assert
    assert result is None


def test_to_iso_serializa_naive_como_utc() -> None:
    # Arrange
    value = datetime(2026, 12, 12, 12, 0)

    # Act
    result = to_iso(value)

    # Assert
    assert result == "2026-12-12T12:00:00Z"


def test_to_iso_convierte_a_utc_con_sufijo_z() -> None:
    # Arrange
    value = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)

    # Act
    result = to_iso(value)

    # Assert
    assert result == "2026-12-12T15:00:00Z"
    assert result.endswith("Z")


def test_parse_iso_none_y_vacio_devuelven_none() -> None:
    # Arrange / Act / Assert
    assert parse_iso(None) is None
    assert parse_iso("") is None
    assert parse_iso("   ") is None


def test_parse_iso_invalido_devuelve_none() -> None:
    # Arrange / Act
    result = parse_iso("no-es-una-fecha")

    # Assert
    assert result is None


def test_parse_iso_roundtrip_con_z() -> None:
    # Arrange
    original = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    # Act
    parsed = parse_iso("2026-12-12T12:00:00Z")

    # Assert
    assert parsed == original
    assert parsed.tzinfo is not None


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (None, "—"),
        (-5, "—"),
        (45, "45 s"),
        (90, "2 min"),
        (5400, "1.5 h"),
        (200_000, "2.3 d"),
    ],
)
def test_format_duration_cubre_todas_las_unidades(seconds: float | None, expected: str) -> None:
    # Arrange / Act
    result = format_duration(seconds)

    # Assert
    assert result == expected


# --- enums -----------------------------------------------------------------


def test_estados_cerrados_y_definitivos() -> None:
    # Arrange / Act / Assert
    assert CaseStatus.CLOSED.is_closed is True
    assert CaseStatus.DEFINITIVE.is_closed is True
    assert CaseStatus.IN_REVIEW.is_closed is False
    assert CaseStatus.DEFINITIVE.is_definitive is True
    assert CaseStatus.CLOSED.is_definitive is False


def test_estado_closed_espera_validacion() -> None:
    # Arrange / Act / Assert
    assert CaseStatus.CLOSED.awaits_validation is True
    assert CaseStatus.DEFINITIVE.awaits_validation is False


def test_roles_tienen_etiqueta_y_nivel() -> None:
    # Arrange / Act / Assert
    assert Role.ADMIN.label == "Administrador"
    assert Role.AUDITOR.label == "Auditor"
    assert Role.ANALYST.level == 1
    assert Role.SUPERVISOR.level == 2
    assert Role.AUDITOR.level == 3


def test_detection_status_alarmante() -> None:
    # Arrange / Act / Assert
    assert DetectionStatus.DETECTED.is_alarming is True
    assert DetectionStatus.SUSPICIOUS.is_alarming is True
    assert DetectionStatus.NOT_DETECTED.is_alarming is False
    assert DetectionStatus.NOT_AVAILABLE.is_alarming is False


def test_audit_validation_etiquetas() -> None:
    # Arrange / Act / Assert
    assert AuditValidation.CONFIRMED.label == "Confirmada por auditoría"
    assert AuditValidation.REJECTED.label == "Rechazada por auditoría"


# --- models -----------------------------------------------------------------


def test_user_public_dict_no_expone_hash_de_contrasena() -> None:
    # Arrange
    user = User(
        id="u-1",
        email="analista@correo.local",
        full_name="Ana Lista",
        role=Role.ANALYST,
        is_active=True,
        created_at=_now(),
    )

    # Act
    public = user.as_public_dict()

    # Assert
    assert "password_hash" not in public
    assert public["role"] == "analyst"
    assert public["role_label"] == "Analista"
    assert public["last_login_at"] is None


def test_case_note_detecta_edicion() -> None:
    # Arrange
    note = CaseNote(
        id=1, case_id="C-1", author="u-1", author_name="A", note="hola", created_at=_now()
    )

    # Act
    payload = note.as_dict()

    # Assert
    assert note.is_edited is False
    assert payload["is_edited"] is False
    assert payload["edited_at"] is None


def test_case_note_editada_marca_edicion() -> None:
    # Arrange
    note = CaseNote(
        id=1,
        case_id="C-1",
        author="u-1",
        author_name="A",
        note="hola",
        created_at=_now(),
        edited_at=_now(),
        edited_by="u-2",
    )

    # Act / Assert
    assert note.is_edited is True
    assert note.as_dict()["is_edited"] is True


def test_case_abierto_y_porcentaje_de_score() -> None:
    # Arrange
    case = _make_case()

    # Act / Assert
    assert case.is_open is True
    assert case.score_percent == 82.0


def test_case_cerrado_no_esta_abierto() -> None:
    # Arrange
    case = _make_case(status=CaseStatus.DEFINITIVE)

    # Act / Assert
    assert case.is_open is False


def test_case_status_detail_label_segun_estado() -> None:
    # Arrange / Act / Assert
    assert _make_case(status=CaseStatus.IN_REVIEW).status_detail_label == "En análisis · analista"
    assert _make_case(status=CaseStatus.DEFINITIVE).status_detail_label == (
        "Cierre definitivo · validado por auditoría"
    )
    assert _make_case(status=CaseStatus.RETURNED).status_detail_label == (
        "Devuelto por auditoría · requiere nueva revisión"
    )


def test_case_closed_menciona_rol_del_que_cerro() -> None:
    # Arrange
    case = _make_case(status=CaseStatus.CLOSED, closed_by_role="supervisor")

    # Act / Assert
    assert "Cerrado por supervisor" in case.status_detail_label


def test_case_summary_incluye_decision_y_riesgo() -> None:
    # Arrange
    case = _make_case(decision=CaseResult.FAKE, decision_by="u-9", decision_by_name="Ana")

    # Act
    summary = case.as_summary()

    # Assert
    assert summary["decision"] == "fake"
    assert summary["decision_label"] == "Fake"
    assert summary["risk_label"] is not None
    assert summary["review_level"] == 1


def test_case_detail_expone_hash_y_evidencia() -> None:
    # Arrange
    case = _make_case(original_path="/tmp/foto.jpg", heatmap_path="/tmp/foto_heat.png")

    # Act
    detail = case.as_detail()

    # Assert
    assert detail["image_hash"] == "a" * 64
    assert detail["has_original"] is True
    assert detail["has_heatmap"] is True


def test_audit_event_serializa_el_detalle() -> None:
    # Arrange
    event = AuditEvent(
        id=1,
        created_at=_now(),
        action="case.closed",
        action_label="Caso cerrado",
        actor="u-1",
        actor_name="Ana",
        case_id="C-1",
        result="fake",
        description="cerrado",
        detail={"score": 0.82},
    )

    # Act
    payload = event.as_dict()

    # Assert
    assert payload["action"] == "case.closed"
    assert payload["detail"] == {"score": 0.82}
    assert payload["ip_address"] is None


# --- errors ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("error_cls", "status_code", "code"),
    [
        (errors.ValidationError, 422, 2),
        (errors.NotFoundError, 404, 1),
        (errors.ConflictError, 409, 1),
        (errors.AuthenticationError, 401, 1),
        (errors.PermissionDeniedError, 403, 1),
        (errors.RateLimitError, 429, 1),
        (errors.DeliveryError, 503, 3),
        (errors.StorageError, 500, 4),
    ],
)
def test_errores_tienen_codigo_http_y_de_app(
    error_cls: type[errors.PlatformError], status_code: int, code: int
) -> None:
    # Arrange / Act
    error = error_cls("mensaje")

    # Assert
    assert error.status_code == status_code
    assert error.code == code
    assert error.message == "mensaje"
    assert str(error) == "mensaje"


def test_platform_error_acepta_codigo_y_detalles() -> None:
    # Arrange / Act
    error = errors.PlatformError("fallo", code=7, details={"campo": "x"})

    # Assert
    assert error.status_code == 400
    assert error.code == 7
    assert error.details == {"campo": "x"}


def test_platform_error_por_defecto_sin_detalles() -> None:
    # Arrange / Act
    error = errors.PlatformError("fallo")

    # Assert
    assert error.details is None


def test_es_instancia_de_exception() -> None:
    # Arrange / Act
    error = errors.NotFoundError("no existe")

    # Assert
    assert isinstance(error, Exception)
