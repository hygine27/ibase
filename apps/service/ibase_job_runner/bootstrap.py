"""Remote deployment wiring for the service-side job runner."""

from __future__ import annotations

from typing import Any

from ibase.pg import build_psycopg_unit_of_work_factory
from ibase.qd import (
    DenseEmbedder,
    DenseEmbeddingConfigurationError,
    HashingSparseEmbedder,
    OpenAICompatibleDenseEmbedder,
    ProjectionRecipe,
    SparseEmbedder,
    SparseEmbeddingConfigurationError,
    build_qdrant_projection_writer,
    resolve_dense_vector_size,
)
from ibase.shared import JobRunnerAppSettings, configure_logging, load_job_runner_settings

from .celery_app import build_job_runner_celery_app
from .runtime import JobRunnerRuntime, build_job_runner_runtime


def build_default_dense_embedder(settings: JobRunnerAppSettings) -> DenseEmbedder:
    """Build the default remote dense embedder from service settings."""

    if not settings.dense_embedding_api_key:
        raise DenseEmbeddingConfigurationError(
            "IBASE_DENSE_EMBEDDING_API_KEY is required for the service-side dense embedder"
        )
    return OpenAICompatibleDenseEmbedder(
        model=settings.dense_model,
        api_key=settings.dense_embedding_api_key,
        base_url=settings.dense_embedding_base_url,
        vector_size=resolve_dense_vector_size(
            settings.dense_model,
            configured_size=settings.dense_vector_size,
        ),
        timeout_seconds=settings.dense_embedding_timeout_seconds,
    )


def build_default_sparse_embedder(settings: JobRunnerAppSettings) -> SparseEmbedder:
    """Build the default remote sparse embedder from service settings."""

    if settings.sparse_model != "bm25-v1":
        raise SparseEmbeddingConfigurationError(
            f"unsupported sparse model {settings.sparse_model!r}; only 'bm25-v1' is wired"
        )
    return HashingSparseEmbedder(max_features=settings.sparse_max_features)


def build_service_job_runner_runtime(
    settings: JobRunnerAppSettings,
    *,
    dense_embedder: DenseEmbedder | None = None,
    sparse_embedder: SparseEmbedder | None = None,
) -> JobRunnerRuntime:
    """Assemble the remote job-runner runtime from frozen adapters."""

    resolved_dense_embedder = dense_embedder or build_default_dense_embedder(settings)
    resolved_sparse_embedder = sparse_embedder or build_default_sparse_embedder(settings)
    return build_job_runner_runtime(
        settings,
        unit_of_work_factory=build_psycopg_unit_of_work_factory(settings.database_url),
        projection_writer=build_qdrant_projection_writer(
            settings.qdrant_url,
            qdrant_api_key=settings.qdrant_api_key,
            dense_embedder=resolved_dense_embedder,
            sparse_embedder=resolved_sparse_embedder,
        ),
        projection_recipe=ProjectionRecipe(
            dense_model=settings.dense_model,
            sparse_model=settings.sparse_model,
            collection_name=settings.evidence_collection_name,
        ),
    )


def create_job_runner_runtime(
    *,
    dense_embedder: DenseEmbedder | None = None,
    sparse_embedder: SparseEmbedder | None = None,
    settings: JobRunnerAppSettings | None = None,
) -> JobRunnerRuntime:
    """Create the service runtime with explicit embedding dependencies."""

    resolved_settings = settings or load_job_runner_settings()
    configure_logging(resolved_settings.log_level)
    return build_service_job_runner_runtime(
        resolved_settings,
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )


def create_service_job_runner_celery_app(
    settings: JobRunnerAppSettings | None = None,
    *,
    dense_embedder: DenseEmbedder | None = None,
    sparse_embedder: SparseEmbedder | None = None,
) -> Any:
    """Create the production Celery app with a fully wired sync handler."""

    runtime = create_job_runner_runtime(
        settings=settings,
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )
    return build_job_runner_celery_app(
        runtime.settings,
        sync_handler=runtime.handle_sync_message,
    )
