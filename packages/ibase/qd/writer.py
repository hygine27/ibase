"""Qdrant write adapters for evidence projections."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .projection import ChunkProjection, DENSE_VECTOR_NAME, SPARSE_VECTOR_NAME


class MissingQdrantDependencyError(ImportError):
    """Raised when qdrant-client is unavailable on the service host."""


def _import_qdrant() -> tuple[Any, Any]:
    try:
        from qdrant_client import QdrantClient
        from qdrant_client.http import models
    except ImportError as exc:
        raise MissingQdrantDependencyError(
            "qdrant-client is required for the iBase Qdrant writer; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return QdrantClient, models


@dataclass(frozen=True)
class SparseEmbedding:
    """Sparse vector payload passed into Qdrant."""

    indices: tuple[int, ...]
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.indices) != len(self.values):
            raise ValueError("sparse embedding indices and values must have the same length")


class DenseEmbedder(Protocol):
    """Service-side dense embedding abstraction."""

    vector_size: int

    def embed(self, text: str) -> list[float]: ...


class SparseEmbedder(Protocol):
    """Service-side sparse embedding abstraction."""

    def embed(self, text: str) -> SparseEmbedding: ...


def ensure_evidence_collection(
    client: Any,
    *,
    collection_name: str,
    dense_vector_size: int,
) -> None:
    """Ensure the frozen evidence collection exists with named vectors."""

    _QdrantClient, models = _import_qdrant()
    if client.collection_exists(collection_name=collection_name):
        return
    client.create_collection(
        collection_name=collection_name,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=dense_vector_size,
                distance=models.Distance.COSINE,
            ),
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(),
        },
    )


@dataclass
class QdrantProjectionWriter:
    """Projection writer that rebuilds vectors and upserts one point."""

    client: Any
    dense_embedder: DenseEmbedder
    sparse_embedder: SparseEmbedder
    ensure_collection_on_write: bool = True
    _collection_ready: bool = False

    def upsert_chunk_projection(self, projection: ChunkProjection) -> None:
        _QdrantClient, models = _import_qdrant()
        if self.ensure_collection_on_write and not self._collection_ready:
            ensure_evidence_collection(
                self.client,
                collection_name=projection.collection_name,
                dense_vector_size=self.dense_embedder.vector_size,
            )
            self._collection_ready = True

        dense_vector = self.dense_embedder.embed(projection.dense_text_projection)
        if len(dense_vector) != self.dense_embedder.vector_size:
            raise ValueError("dense embedder returned a vector with unexpected size")
        sparse_vector = self.sparse_embedder.embed(projection.sparse_text_projection)

        self.client.upsert(
            collection_name=projection.collection_name,
            wait=True,
            points=[
                models.PointStruct(
                    id=projection.point_id,
                    payload=projection.payload.to_dict(),
                    vector={
                        DENSE_VECTOR_NAME: dense_vector,
                        SPARSE_VECTOR_NAME: models.SparseVector(
                            indices=list(sparse_vector.indices),
                            values=list(sparse_vector.values),
                        ),
                    },
                )
            ],
        )


def build_qdrant_projection_writer(
    qdrant_url: str,
    *,
    qdrant_api_key: str | None = None,
    dense_embedder: DenseEmbedder,
    sparse_embedder: SparseEmbedder,
    client: Any | None = None,
) -> QdrantProjectionWriter:
    """Build the remote Qdrant writer with injectable client and embedders."""

    if client is None:
        QdrantClient, _models = _import_qdrant()
        client = QdrantClient(url=qdrant_url, api_key=qdrant_api_key)
    return QdrantProjectionWriter(
        client=client,
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )
