"""Vectores de casos para búsqueda semántica local."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from ..db.database import Database


@dataclass(frozen=True, slots=True)
class StoredEmbedding:
    """Vector normalizado de un caso y hash del texto que lo originó."""

    case_id: str
    provider: str
    model: str
    dimensions: int
    vector: tuple[float, ...]
    text_hash: str
    updated_at: str


class EmbeddingRepository:
    """Persistencia de embeddings en SQLite (un vector float32 por caso)."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def upsert(
        self,
        *,
        case_id: str,
        provider: str,
        model: str,
        vector: list[float],
        text_hash: str,
        updated_at: str,
    ) -> None:
        """Guarda o reemplaza el vector del caso."""
        payload = struct.pack(f"<{len(vector)}f", *[float(item) for item in vector])
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO case_embeddings
                    (case_id, provider, model, dimensions, vector, text_hash, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET
                    provider = excluded.provider,
                    model = excluded.model,
                    dimensions = excluded.dimensions,
                    vector = excluded.vector,
                    text_hash = excluded.text_hash,
                    updated_at = excluded.updated_at
                """,
                (case_id, provider, model, len(vector), payload, text_hash, updated_at),
            )
            connection.commit()

    def all(self, *, provider: str, model: str) -> list[StoredEmbedding]:
        """Vectores guardados para un proveedor y modelo concretos."""
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM case_embeddings WHERE provider = ? AND model = ?",
                (provider, model),
            ).fetchall()
        return [_from_row(row) for row in rows]

    def text_hashes(self, *, provider: str, model: str) -> dict[str, str]:
        """Hash del documento indexado por caso (reindexación incremental)."""
        return {item.case_id: item.text_hash for item in self.all(provider=provider, model=model)}

    def delete(self, case_id: str) -> None:
        """Elimina el vector de un caso."""
        with self._database.connect() as connection:
            connection.execute("DELETE FROM case_embeddings WHERE case_id = ?", (case_id,))
            connection.commit()


def _from_row(row: object) -> StoredEmbedding:
    dimensions = int(row["dimensions"])  # type: ignore[index]
    vector = struct.unpack(f"<{dimensions}f", row["vector"])  # type: ignore[index]
    return StoredEmbedding(
        case_id=str(row["case_id"]),  # type: ignore[index]
        provider=str(row["provider"]),  # type: ignore[index]
        model=str(row["model"]),  # type: ignore[index]
        dimensions=dimensions,
        vector=tuple(float(item) for item in vector),
        text_hash=str(row["text_hash"]),  # type: ignore[index]
        updated_at=str(row["updated_at"]),  # type: ignore[index]
    )


__all__ = ["EmbeddingRepository", "StoredEmbedding"]
