"""Qdrant adapters for iBase."""

from .embedders import (
    DenseEmbeddingConfigurationError,
    DenseEmbeddingRequestError,
    HashingSparseEmbedder,
    OpenAICompatibleDenseEmbedder,
    SparseEmbeddingConfigurationError,
    resolve_dense_vector_size,
)
from .filters import EvidenceFilter, build_online_evidence_filter
from .inspector import QdrantPointInspector, build_qdrant_point_inspector
from .payloads import (
    ChunkEntityProjection,
    EvidencePayload,
    aggregate_chunk_entity_projection,
    build_evidence_payload,
)
from .projection import (
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
    ChunkProjection,
    ProjectionRecipe,
    build_chunk_projection,
    compute_projection_hash,
)
from .sparse_text import (
    build_dense_text_projection,
    build_sparse_text_projection,
    normalize_projection_text,
)
from .writer import (
    DenseEmbedder,
    MissingQdrantDependencyError,
    QdrantProjectionWriter,
    SparseEmbedder,
    SparseEmbedding,
    build_qdrant_projection_writer,
    ensure_evidence_collection,
)

__all__ = [
    "ChunkEntityProjection",
    "ChunkProjection",
    "DenseEmbedder",
    "DenseEmbeddingConfigurationError",
    "DenseEmbeddingRequestError",
    "DENSE_VECTOR_NAME",
    "EvidenceFilter",
    "EvidencePayload",
    "HashingSparseEmbedder",
    "MissingQdrantDependencyError",
    "OpenAICompatibleDenseEmbedder",
    "ProjectionRecipe",
    "QdrantPointInspector",
    "QdrantProjectionWriter",
    "SPARSE_VECTOR_NAME",
    "SparseEmbedder",
    "SparseEmbeddingConfigurationError",
    "SparseEmbedding",
    "aggregate_chunk_entity_projection",
    "build_chunk_projection",
    "build_dense_text_projection",
    "build_evidence_payload",
    "build_online_evidence_filter",
    "build_qdrant_point_inspector",
    "build_qdrant_projection_writer",
    "build_sparse_text_projection",
    "compute_projection_hash",
    "ensure_evidence_collection",
    "normalize_projection_text",
    "resolve_dense_vector_size",
]
