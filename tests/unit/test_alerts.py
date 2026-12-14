"""Alertas operativas derivadas de reglas sobre los casos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from deteccion_imagenes_antifraude.domain.enums import CaseResult, CaseStatus, RiskLevel
from deteccion_imagenes_antifraude.domain.models import Case
from deteccion_imagenes_antifraude.services.alert_service import AlertService
from deteccion_imagenes_antifraude.settings import Settings

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class _Repository:
    """Doble que solo implementa la consulta usada por el servicio."""

    def __init__(self, cases: list[Case]) -> None:
        self._cases = cases

    def iter_all(self, query: Any) -> list[Case]:
        return list(self._cases)


def _case(**overrides: Any) -> Case:
    values: dict[str, Any] = {
        "id": "C-20261214-AAAAAA-0001",
        "created_at": NOW - timedelta(hours=1),
        "updated_at": NOW - timedelta(hours=1),
        "status": CaseStatus.IN_REVIEW,
        "risk_level": RiskLevel.LOW,
        "result": CaseResult.REAL,
        "score": 0.2,
        "threshold": 0.5,
        "image_hash": "a" * 64,
        "image_filename": "evidencia.png",
        "image_format": "png",
        "image_size_bytes": 10,
        "image_width": 32,
        "image_height": 32,
        "model_version": "modelo@rev",
        "source": "local",
        "low_confidence": False,
        "recommendation": "standard_flow",
        "audit_line": 1,
        "retention_days": 365,
        "created_by": "admin@antifraude.local",
        "created_by_name": "Administrador",
        "assigned_to": "analista@antifraude.local",
        "assigned_to_name": "Analista",
        "assigned_at": NOW - timedelta(minutes=30),
        "original_path": "evidencia.png",
    }
    values.update(overrides)
    return Case(**values)


def _summary(*cases: Case) -> dict[str, Any]:
    settings = Settings(jwt_secret="x" * 40)
    return AlertService(_Repository(list(cases)), settings).summary(now=NOW)


def _keys(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in summary["alerts"]}


def test_caso_sano_no_genera_alertas() -> None:
    # Arrange / Act
    summary = _summary(_case())

    # Assert
    assert summary["alerts"] == []
    assert summary["total"] == 0


def test_sla_vencido_es_alerta_critica() -> None:
    # Arrange: abierto hace 5 días, asignado hace 4.
    case = _case(
        created_at=NOW - timedelta(days=5),
        assigned_at=NOW - timedelta(days=4),
    )

    # Act
    summary = _summary(case)

    # Assert
    alert = _keys(summary)["sla_overdue"]
    assert alert["severity"] == "critical"
    assert alert["count"] == 1
    assert case.id in alert["case_ids"]


def test_cierre_pendiente_de_auditoria_avisa_tras_24_horas() -> None:
    # Arrange
    case = _case(
        status=CaseStatus.CLOSED,
        closed_at=NOW - timedelta(hours=30),
        assigned_at=NOW - timedelta(days=1),
    )

    # Act
    summary = _summary(case)

    # Assert
    assert _keys(summary)["audit_pending"]["severity"] == "warning"


def test_caso_critico_anejo_avisa() -> None:
    # Arrange
    case = _case(
        risk_level=RiskLevel.CRITICAL,
        created_at=NOW - timedelta(days=2),
        assigned_at=NOW - timedelta(hours=1),
    )

    # Act
    summary = _summary(case)

    # Assert
    assert "critical_aged" in _keys(summary)


def test_evidencia_duplicada_por_sha256() -> None:
    # Arrange
    first = _case()
    second = _case(id="C-20261214-AAAAAA-0002", audit_line=2)

    # Act
    summary = _summary(first, second)

    # Assert
    alert = _keys(summary)["duplicate_evidence"]
    assert alert["severity"] == "info"
    assert alert["count"] == 1


def test_retencion_proxima_y_baja_confianza() -> None:
    # Arrange
    expiring = _case(
        created_at=NOW - timedelta(days=360),
        assigned_at=NOW - timedelta(days=359),
        retention_days=365,
    )
    doubtful = _case(
        id="C-20261214-BBBBBB-0003",
        image_hash="b" * 64,
        low_confidence=True,
        audit_line=3,
    )

    # Act
    summary = _summary(expiring, doubtful)

    # Assert
    keys = _keys(summary)
    assert "retention_expiring" in keys
    assert "low_confidence" in keys
