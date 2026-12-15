"""Búsqueda semántica local sobre casos indexados con embeddings.

No envía nada fuera del equipo por sí misma: usa el proveedor de embeddings
configurado (por defecto, ninguno). La similitud se calcula con coseno sobre los
vectores guardados en SQLite, de modo que no hace falta un servidor vectorial.
Es una ayuda de recuperación: devuelve casos parecidos, no un veredicto.
"""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from ..domain.ai import EmbeddingProvider
from ..domain.clock import to_iso, utc_now
from ..domain.errors import ValidationError
from ..domain.models import Case
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..repositories.embedding_repository import EmbeddingRepository


class SemanticSearchService:
    """Indexa documentos de caso y recupera los más cercanos a una consulta."""

    def __init__(
        self,
        cases: CaseRepository,
        embeddings: EmbeddingRepository,
        provider: EmbeddingProvider,
        *,
        model: str = "",
    ) -> None:
        self._cases = cases
        self._embeddings = embeddings
        self._provider = provider
        self._model = model or provider.key

    def status(self) -> dict[str, Any]:
        """Disponibilidad honesta del proveedor configurado."""
        return {
            "available": self._provider.available(),
            "provider": self._provider.key,
            "model": self._model,
        }

    def index(self, *, limit: int = 500) -> dict[str, Any]:
        """Indexa o reindexa solo los casos cuyo documento cambió."""
        base = self.status()
        if not self._provider.available():
            return {**base, "indexed": 0, "skipped": 0, "total": 0}
        cases = self._cases.iter_all(CaseQuery())[: max(1, limit)]
        known = self._embeddings.text_hashes(provider=self._provider.key, model=self._model)
        pending: list[tuple[Case, str, str]] = []
        skipped = 0
        for case in cases:
            text = document_text(case)
            digest = text_hash(text)
            if known.get(case.id) == digest:
                skipped += 1
                continue
            pending.append((case, text, digest))
        vectors = self._provider.embed([text for _, text, _ in pending]) if pending else []
        if len(vectors) != len(pending):
            raise ValidationError(
                "el proveedor de embeddings devolvió un número distinto de vectores"
            )
        moment = to_iso(utc_now())
        for (case, _, digest), vector in zip(pending, vectors, strict=True):
            if not vector:
                continue
            self._embeddings.upsert(
                case_id=case.id,
                provider=self._provider.key,
                model=self._model,
                vector=[float(item) for item in vector],
                text_hash=digest,
                updated_at=moment,
            )
        return {**base, "indexed": len(pending), "skipped": skipped, "total": len(cases)}

    def search(self, query: str, *, limit: int = 8) -> dict[str, Any]:
        """Casos más parecidos a la consulta, con su similitud coseno."""
        clean = (query or "").strip()
        if not clean:
            raise ValidationError("escribe una búsqueda")
        base = self.status()
        if not self._provider.available():
            return {
                **base,
                "indexed": 0,
                "results": [],
                "hint": (
                    "Configura DETECCION_EMBEDDING_PROVIDER=ollama y un modelo de "
                    "embeddings para habilitar la búsqueda semántica."
                ),
            }
        rows = self._embeddings.all(provider=self._provider.key, model=self._model)
        if not rows:
            return {
                **base,
                "indexed": 0,
                "results": [],
                "hint": "Indexa los casos desde el explorador antes de buscar.",
            }
        query_vector = np.asarray(self._provider.embed([clean])[0], dtype=np.float32)
        if query_vector.size == 0:
            raise ValidationError("el proveedor devolvió un vector vacío")
        query_norm = float(np.linalg.norm(query_vector)) or 1.0
        cases = {case.id: case for case in self._cases.iter_all(CaseQuery())}
        scored: list[tuple[float, Case]] = []
        for row in rows:
            case = cases.get(row.case_id)
            if case is None:
                continue
            vector = np.asarray(row.vector, dtype=np.float32)
            if vector.size != query_vector.size:
                continue
            denominator = (float(np.linalg.norm(vector)) or 1.0) * query_norm
            similarity = float(np.dot(vector, query_vector) / denominator)
            scored.append((similarity, case))
        scored.sort(key=lambda item: item[0], reverse=True)
        results = [
            _result(case, similarity) for similarity, case in scored[: max(1, min(limit, 25))]
        ]
        return {**base, "indexed": len(rows), "results": results, "hint": None}


def document_text(case: Case) -> str:
    """Documento indexable: solo campos ya registrados del caso."""
    explanation = case.explanation or {}
    metadata = case.metadata or {}
    parts: list[str] = [
        case.id,
        case.image_filename,
        case.result.label,
        case.status.label,
        case.risk_level.label,
    ]
    if case.decision is not None:
        parts.append(f"decisión humana {case.decision.label}")
    summary = explanation.get("human_summary")
    if summary:
        parts.append(str(summary))
    parts.extend(str(item) for item in explanation.get("signals", []))
    parts.extend(str(item) for item in metadata.get("software", []))
    parts.extend(str(item) for item in metadata.get("generative_tools", []))
    if metadata.get("camera"):
        parts.append(f"cámara {metadata['camera']}")
    return " ".join(part for part in parts if part)


def text_hash(text: str) -> str:
    """Identidad del documento indexado para evitar reindexar de más."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _result(case: Case, similarity: float) -> dict[str, Any]:
    return {
        "case_id": case.id,
        "similarity": round(max(0.0, min(1.0, similarity)), 4),
        "status": case.status.value,
        "status_label": case.status.label,
        "result": case.result.value,
        "result_label": case.result.label,
        "risk_level": case.risk_level.value,
        "score": round(case.score, 4),
        "filename": case.image_filename,
    }


__all__ = ["SemanticSearchService", "document_text", "text_hash"]
