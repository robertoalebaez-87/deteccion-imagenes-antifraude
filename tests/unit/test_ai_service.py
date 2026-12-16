"""Contrato de capacidades de IA y proveedor opcional."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from deteccion_imagenes_antifraude.domain.ai import AiContext, AiResult
from deteccion_imagenes_antifraude.domain.enums import CaseResult, CaseStatus, RiskLevel
from deteccion_imagenes_antifraude.domain.errors import NotFoundError, ValidationError
from deteccion_imagenes_antifraude.domain.models import Case
from deteccion_imagenes_antifraude.services.ai_service import AiService

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _case() -> Case:
    return Case(
        id="C-20261214-AAAAAA-0001",
        created_at=NOW,
        updated_at=NOW,
        status=CaseStatus.IN_REVIEW,
        risk_level=RiskLevel.HIGH,
        result=CaseResult.FAKE,
        score=0.62,
        threshold=0.5,
        image_hash="a" * 64,
        image_filename="evidencia.png",
        image_format="png",
        image_size_bytes=10,
        image_width=32,
        image_height=32,
        model_version="modelo@rev",
        source="local",
        low_confidence=False,
        recommendation="review_priority",
        audit_line=1,
        retention_days=365,
        created_by="admin@antifraude.local",
        created_by_name="Administrador",
        metadata={
            "width": 512,
            "height": 512,
            "software": ["Adobe Photoshop 25.0"],
            "exif_present": True,
        },
        detections={
            "digital_manipulation": {
                "label": "Manipulación digital",
                "status": "available",
                "alarming": True,
            }
        },
        explanation={
            "human_summary": "El modelo analizó la imagen completa.",
            "signals": ["El patrón global se parece a muestras sintéticas."],
        },
    )


class _CaseRepository:
    def __init__(self, case: Case | None) -> None:
        self.case = case

    def get(self, case_id: str) -> Case | None:
        return self.case if self.case and self.case.id == case_id else None


class _Provider:
    key = "fake"
    label = "Proveedor falso"

    def __init__(self, available: bool) -> None:
        self._available = available
        self.calls: list[str] = []

    def available(self) -> bool:
        return self._available

    def complete(self, prompt: str, *, context: AiContext) -> str:
        self.calls.append(prompt)
        return "respuesta sintética"


class _ProviderCapability:
    key = "needs_llm"
    label = "Necesita LLM"
    description = "Capacidad que exige un proveedor."
    requires_provider = True

    def run(self, provider: Any, context: AiContext) -> AiResult:
        text = provider.complete("hola", context=context) if provider else "sin proveedor"
        return AiResult(
            capability=self.key,
            status="ok",
            text=text,
            provider=getattr(provider, "key", "none"),
        )


def _service(provider: _Provider, case: Case | None = None) -> AiService:
    return AiService(
        _CaseRepository(case),
        provider=provider,
        capabilities=[_ProviderCapability()],
    )


def test_capacidades_declaran_lo_no_disponible() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    payload = service.capabilities()

    # Assert
    assert payload["provider"] == {"key": "fake", "label": "Proveedor falso", "available": False}
    by_key = {item["key"]: item for item in payload["capabilities"]}
    assert by_key["explain_case"]["available"] is True
    assert by_key["needs_llm"]["available"] is False


def test_explica_un_caso_con_citas_sin_llm() -> None:
    # Arrange
    provider = _Provider(available=False)
    service = _service(provider, _case())

    # Act
    result = service.run(
        "explain_case", AiContext(capability="explain_case", case_id="C-20261214-AAAAAA-0001")
    )

    # Assert
    assert result.status == "ok"
    assert "62.0%" in result.text
    assert result.citations
    assert result.details["decision"] == "humana"
    assert provider.calls == []


def test_capacidad_que_requiere_proveedor_no_se_ejecuta_sin_el() -> None:
    # Arrange
    provider = _Provider(available=False)
    service = _service(provider)

    # Act
    result = service.run("needs_llm", AiContext(capability="needs_llm"))

    # Assert
    assert result.status == "not_available"
    assert provider.calls == []


def test_capacidad_que_requiere_proveedor_lo_usa_cuando_existe() -> None:
    # Arrange
    provider = _Provider(available=True)
    service = _service(provider)

    # Act
    result = service.run("needs_llm", AiContext(capability="needs_llm"))

    # Assert
    assert result.status == "ok"
    assert result.text == "respuesta sintética"
    assert provider.calls == ["hola"]


def test_asistente_explica_prioridad_con_citas() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "review_chat",
        AiContext(
            capability="review_chat",
            case_id="C-20261214-AAAAAA-0001",
            question="¿Por qué este caso tiene esta prioridad?",
        ),
    )

    # Assert
    assert result.status == "ok"
    assert "prioridad" in result.text.lower()
    assert "campo:risk_level=high" in result.citations
    assert result.details["grounded"] is True
    assert result.details["decision"] == "humana"
    assert result.details["suggestions"]


def test_asistente_resume_metadatos_y_detectores() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "review_chat",
        AiContext(
            capability="review_chat",
            case_id="C-20261214-AAAAAA-0001",
            question="¿Qué metadatos y detectores hay?",
        ),
    )

    # Assert
    assert "Adobe Photoshop" in result.text
    assert "Manipulación digital" in result.text
    assert "campo:metadata" in result.citations
    assert "campo:detections" in result.citations


def test_asistente_explica_un_concepto_con_fuentes() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "review_chat",
        AiContext(
            capability="review_chat",
            case_id="C-20261214-AAAAAA-0001",
            question="¿Qué es ELA?",
        ),
    )

    # Assert
    assert "Error Level Analysis" in result.text
    assert "En el caso C-20261214-AAAAAA-0001" in result.text
    assert any(item.startswith("fuente:") for item in result.citations)
    assert result.details["sources"][0]["url"].startswith("https://")


def test_asistente_ofrece_menu_contextual() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "review_chat",
        AiContext(
            capability="review_chat",
            case_id="C-20261214-AAAAAA-0001",
            question="¿Por qué este caso tiene esta prioridad?",
        ),
    )

    # Assert
    menu = result.details["menu"]
    assert "Este caso" in menu
    assert "Preguntas frecuentes" in menu
    assert "Sobre la imagen" in menu
    assert any("metadatos" in option for option in menu["Sobre la imagen"])


def test_menu_capability_devuelve_opciones_sin_chat() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    with_case = service.run(
        "review_menu",
        AiContext(capability="review_menu", case_id="C-20261214-AAAAAA-0001"),
    )
    general = service.run("review_menu", AiContext(capability="review_menu"))

    # Assert
    assert "Este caso" in with_case.details["menu"]
    assert with_case.citations == ("caso:C-20261214-AAAAAA-0001",)
    assert "Asistente" in general.details["menu"]
    assert general.details["grounded"] is False


def test_asistente_sin_caso_ofrece_menu_general() -> None:
    # Arrange
    service = _service(_Provider(available=False))

    # Act
    result = service.run(
        "review_chat", AiContext(capability="review_chat", question="¿Qué puedes hacer?")
    )

    # Assert
    assert "Asistente" in result.details["menu"]
    assert "Preguntas frecuentes" in result.details["menu"]


def test_asistente_declara_si_hay_mapa_de_calor() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "review_chat",
        AiContext(
            capability="review_chat",
            case_id="C-20261214-AAAAAA-0001",
            question="¿Qué zonas activó el modelo?",
        ),
    )

    # Assert
    assert "no tiene mapa de calor" in result.text
    assert "campo:heatmap" in result.citations


def test_asistente_sin_caso_da_ayuda_general() -> None:
    # Arrange
    service = _service(_Provider(available=False))

    # Act
    result = service.run(
        "review_chat",
        AiContext(capability="review_chat", question="¿Qué puedes hacer?"),
    )

    # Assert
    assert result.status == "ok"
    assert result.details["grounded"] is False
    assert "abres un caso" in result.text.lower()


def test_asistente_exige_pregunta() -> None:
    # Arrange
    service = _service(_Provider(available=False))

    # Act / Assert
    with pytest.raises(ValidationError, match="pregunta"):
        service.run("review_chat", AiContext(capability="review_chat"))


def test_borrador_de_observacion_usa_el_proveedor() -> None:
    # Arrange
    provider = _Provider(available=True)
    service = _service(provider, _case())

    # Act
    result = service.run(
        "draft_note",
        AiContext(capability="draft_note", case_id="C-20261214-AAAAAA-0001"),
    )

    # Assert
    assert result.status == "ok"
    assert result.text == "respuesta sintética"
    assert result.details["draft"] is True
    assert result.details["requires_human_approval"] is True
    assert "no afirmes fraude" in provider.calls[0].lower()


def test_borrador_no_disponible_sin_proveedor() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act
    result = service.run(
        "draft_note",
        AiContext(capability="draft_note", case_id="C-20261214-AAAAAA-0001"),
    )

    # Assert
    assert result.status == "not_available"


def test_capacidad_desconocida_es_error_de_validacion() -> None:
    # Arrange
    service = _service(_Provider(available=False))

    # Act / Assert
    with pytest.raises(ValidationError, match="desconocida"):
        service.run("inventada", AiContext(capability="inventada"))


def test_explicar_exige_un_caso_existente() -> None:
    # Arrange
    service = _service(_Provider(available=False), _case())

    # Act / Assert
    with pytest.raises(ValidationError, match="indica el caso"):
        service.run("explain_case", AiContext(capability="explain_case"))
    with pytest.raises(NotFoundError, match="no encontrado"):
        service.run(
            "explain_case",
            AiContext(capability="explain_case", case_id="C-20261214-ZZZZZZ-9999"),
        )
