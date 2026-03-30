"""Minimal settings loaders for iBase apps."""

from __future__ import annotations

from dataclasses import dataclass
import os

from .enums import AppName, DeploymentSide, RuntimeEnvironment


def _get_env(name: str, default: str) -> str:
    return os.getenv(name, default)


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw is not None else default


@dataclass(frozen=True)
class CommonSettings:
    app_name: AppName
    deployment_side: DeploymentSide
    environment: RuntimeEnvironment
    log_level: str


@dataclass(frozen=True)
class SourceAppSettings(CommonSettings):
    gateway_base_url: str
    gateway_api_key: str | None
    source_root: str
    push_batch_size: int


@dataclass(frozen=True)
class ServiceAppSettings(CommonSettings):
    database_url: str
    qdrant_url: str
    redis_url: str
    dense_model: str
    sparse_model: str
    dense_embedding_base_url: str
    dense_embedding_api_key: str | None
    dense_vector_size: int | None
    dense_embedding_timeout_seconds: int
    sparse_max_features: int
    evidence_collection_name: str
    sync_task_name: str
    sync_task_queue: str


@dataclass(frozen=True)
class GatewayAppSettings(ServiceAppSettings):
    host: str
    port: int
    api_key: str | None


@dataclass(frozen=True)
class JobRunnerAppSettings(ServiceAppSettings):
    worker_concurrency: int


@dataclass(frozen=True)
class ReconcileAppSettings(ServiceAppSettings):
    batch_size: int
    sync_timeout_seconds: int
    reconcile_recent_window_minutes: int
    point_audit_window_hours: int


def load_source_settings() -> SourceAppSettings:
    return SourceAppSettings(
        app_name=AppName.IBASE_UPSTREAM,
        deployment_side=DeploymentSide.SOURCE,
        environment=RuntimeEnvironment(_get_env("IBASE_ENV", "dev")),
        log_level=_get_env("IBASE_LOG_LEVEL", "INFO"),
        gateway_base_url=_get_env("IBASE_GATEWAY_BASE_URL", "http://127.0.0.1:8000"),
        gateway_api_key=os.getenv("IBASE_GATEWAY_API_KEY"),
        source_root=_get_env("IBASE_SOURCE_ROOT", "library"),
        push_batch_size=_get_int_env("IBASE_UPSTREAM_PUSH_BATCH_SIZE", 50),
    )


def _load_service_settings(app_name: AppName) -> ServiceAppSettings:
    return ServiceAppSettings(
        app_name=app_name,
        deployment_side=DeploymentSide.SERVICE,
        environment=RuntimeEnvironment(_get_env("IBASE_ENV", "dev")),
        log_level=_get_env("IBASE_LOG_LEVEL", "INFO"),
        database_url=_get_env("IBASE_DATABASE_URL", "postgresql://localhost/ibase"),
        qdrant_url=_get_env("IBASE_QDRANT_URL", "http://127.0.0.1:6333"),
        redis_url=_get_env("IBASE_REDIS_URL", "redis://127.0.0.1:6379/0"),
        dense_model=_get_env("IBASE_DENSE_MODEL", "text-embedding-3-large"),
        sparse_model=_get_env("IBASE_SPARSE_MODEL", "bm25-v1"),
        dense_embedding_base_url=_get_env(
            "IBASE_DENSE_EMBEDDING_BASE_URL",
            "https://api.openai.com/v1",
        ),
        dense_embedding_api_key=os.getenv("IBASE_DENSE_EMBEDDING_API_KEY"),
        dense_vector_size=(
            _get_int_env("IBASE_DENSE_VECTOR_SIZE", 0) or None
        ),
        dense_embedding_timeout_seconds=_get_int_env(
            "IBASE_DENSE_EMBEDDING_TIMEOUT_SECONDS",
            60,
        ),
        sparse_max_features=_get_int_env("IBASE_SPARSE_MAX_FEATURES", 256),
        evidence_collection_name=_get_env(
            "IBASE_EVIDENCE_COLLECTION_NAME",
            "ibase_evidence_chunks",
        ),
        sync_task_name=_get_env(
            "IBASE_SYNC_TASK_NAME",
            "ibase.job_runner.sync_qdrant_chunk",
        ),
        sync_task_queue=_get_env("IBASE_SYNC_TASK_QUEUE", "ibase.sync_qdrant"),
    )


def load_gateway_settings() -> GatewayAppSettings:
    base = _load_service_settings(AppName.IBASE_GATEWAY)
    return GatewayAppSettings(
        app_name=base.app_name,
        deployment_side=base.deployment_side,
        environment=base.environment,
        log_level=base.log_level,
        database_url=base.database_url,
        qdrant_url=base.qdrant_url,
        redis_url=base.redis_url,
        dense_model=base.dense_model,
        sparse_model=base.sparse_model,
        dense_embedding_base_url=base.dense_embedding_base_url,
        dense_embedding_api_key=base.dense_embedding_api_key,
        dense_vector_size=base.dense_vector_size,
        dense_embedding_timeout_seconds=base.dense_embedding_timeout_seconds,
        sparse_max_features=base.sparse_max_features,
        evidence_collection_name=base.evidence_collection_name,
        sync_task_name=base.sync_task_name,
        sync_task_queue=base.sync_task_queue,
        host=_get_env("IBASE_GATEWAY_HOST", "127.0.0.1"),
        port=_get_int_env("IBASE_GATEWAY_PORT", 8000),
        api_key=os.getenv("IBASE_GATEWAY_API_KEY"),
    )


def load_job_runner_settings() -> JobRunnerAppSettings:
    base = _load_service_settings(AppName.IBASE_JOB_RUNNER)
    return JobRunnerAppSettings(
        app_name=base.app_name,
        deployment_side=base.deployment_side,
        environment=base.environment,
        log_level=base.log_level,
        database_url=base.database_url,
        qdrant_url=base.qdrant_url,
        redis_url=base.redis_url,
        dense_model=base.dense_model,
        sparse_model=base.sparse_model,
        dense_embedding_base_url=base.dense_embedding_base_url,
        dense_embedding_api_key=base.dense_embedding_api_key,
        dense_vector_size=base.dense_vector_size,
        dense_embedding_timeout_seconds=base.dense_embedding_timeout_seconds,
        sparse_max_features=base.sparse_max_features,
        evidence_collection_name=base.evidence_collection_name,
        sync_task_name=base.sync_task_name,
        sync_task_queue=base.sync_task_queue,
        worker_concurrency=_get_int_env("IBASE_WORKER_CONCURRENCY", 2),
    )


def load_reconcile_settings() -> ReconcileAppSettings:
    base = _load_service_settings(AppName.IBASE_RECONCILE)
    return ReconcileAppSettings(
        app_name=base.app_name,
        deployment_side=base.deployment_side,
        environment=base.environment,
        log_level=base.log_level,
        database_url=base.database_url,
        qdrant_url=base.qdrant_url,
        redis_url=base.redis_url,
        dense_model=base.dense_model,
        sparse_model=base.sparse_model,
        dense_embedding_base_url=base.dense_embedding_base_url,
        dense_embedding_api_key=base.dense_embedding_api_key,
        dense_vector_size=base.dense_vector_size,
        dense_embedding_timeout_seconds=base.dense_embedding_timeout_seconds,
        sparse_max_features=base.sparse_max_features,
        evidence_collection_name=base.evidence_collection_name,
        sync_task_name=base.sync_task_name,
        sync_task_queue=base.sync_task_queue,
        batch_size=_get_int_env("IBASE_RECONCILE_BATCH_SIZE", 200),
        sync_timeout_seconds=_get_int_env("IBASE_SYNC_TIMEOUT_SECONDS", 600),
        reconcile_recent_window_minutes=_get_int_env(
            "IBASE_RECONCILE_RECENT_WINDOW_MINUTES",
            60,
        ),
        point_audit_window_hours=_get_int_env("IBASE_POINT_AUDIT_WINDOW_HOURS", 24),
    )
