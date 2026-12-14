"""Búsqueda semántica local: indexación incremental y recuperación."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude.db.database import Database
from deteccion_imagenes_antifraude.domain.enums import CaseResult, CaseStatus, RiskLevel
from deteccion_imagenes_antifraude.domain.errors import ValidationError
from deteccion_imagenes_antifraude.domain.models import Case
from deteccion_imagenes_antifraude.repositories.case_repository import CaseRepository
from deteccion_imagenes_antifraude.repositories.embedding_repository import EmbeddingRepository
from deteccion_imagenes_antifraude.services.semantic_search_service import SemanticSearchService

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class _Embedding:
    key = "fake"
    label = "Embeddings falsos"

    def __init__(self, available: bool = True) -> None:
        self._available = available
        self.batches: list[list[str]] = []

    def available(self) -> bool:
        return self._available

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.batches.append(list(texts))
        return [[1.0, 0.0] if "documento" in text.lower() else [0.0, 1.0] for text in texts]


def _case(case_id: str, filename: str, *, signal: str) -> Case:
    return Case(
        id=case_id,
        created_at=NOW,
        updated_at=NOW,
        status=CaseStatus.IN_REVIEW,
        risk_level=RiskLevel.HIGH,
        result=CaseResult.FAKE,
        score=0.7,
        threshold=0.5,
        image_hash=(case_id[-4:] * 16),
        image_filename=filename,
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
        explanation={"signals": [signal], "human_summary": signal},
    )


def _service(tmp_path: Path, *, available: bool = True) -> tuple[SemanticSearchService, _Embedding]:
    database = Database(tmp_path / "semantic.db")
    database.migrate()
    cases = CaseRepository(database)
    cases.create(
        _case("C-20261214-DOC000-0001", "documento.png", signal="documento con totales alterados")
    )
    cases.create(_case("C-20261214-ROS000-0002", "rostro.jpg", signal="posible rostro sintético"))
    provider = _Embedding(available=available)
    service = SemanticSearchService(
        cases,
        EmbeddingRepository(database),
        provider,
        model="fake-embeddings",
    )
    return service, provider


def test_indexa_y_reutiliza_documentos_sin_cambios(tmp_path: Path) -> None:
    # Arrange
    service, provider = _service(tmp_path)

    # Act
    first = service.index()
    second = service.index()

    # Assert
    assert first == {
        "available": True,
        "provider": "fake",
        "model": "fake-embeddings",
        "indexed": 2,
        "skipped": 0,
        "total": 2,
    }
    assert second["indexed"] == 0
    assert second["skipped"] == 2
    assert len(provider.batches) == 1


def test_busca_por_significado_y_ordena_por_similitud(tmp_path: Path) -> None:
    # Arrange
    service, _ = _service(tmp_path)
    service.index()

    # Act
    data = service.search("documento alterado")

    # Assert
    assert data["available"] is True
    assert data["indexed"] == 2
    assert data["results"][0]["case_id"] == "C-20261214-DOC000-0001"
    assert data["results"][0]["similarity"] == pytest.approx(1.0)
    assert data["results"][1]["similarity"] == pytest.approx(0.0)


def test_sin_proveedor_lo_declara_y_no_indexa(tmp_path: Path) -> None:
    # Arrange
    service, provider = _service(tmp_path, available=False)

    # Act
    indexed = service.index()
    found = service.search("documento")

    # Assert
    assert indexed["available"] is False
    assert found["available"] is False
    assert found["results"] == []
    assert "DETECCION_EMBEDDING_PROVIDER" in found["hint"]
    assert provider.batches == []


def test_sin_indice_lo_indica_en_lugar_de_buscar_a_ciegas(tmp_path: Path) -> None:
    # Arrange
    service, _ = _service(tmp_path)

    # Act
    data = service.search("documento")

    # Assert
    assert data["available"] is True
    assert data["indexed"] == 0
    assert data["results"] == []
    assert "Indexa" in data["hint"]


def test_consulta_vacia_es_error(tmp_path: Path) -> None:
    # Arrange
    service, _ = _service(tmp_path)

    # Act / Assert
    with pytest.raises(ValidationError, match="búsqueda"):
        service.search("   ")
