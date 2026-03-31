"""Minimal settings loaders for iBase apps."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

from dotenv import dotenv_values

from .enums import AppName, DeploymentSide, RuntimeEnvironment

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


@lru_cache(maxsize=8)
def _read_env_file(dotenv_path: str) -> dict[str, str]:
    path = Path(dotenv_path)
    if not path.exists():
        return {}
    return {
        key: value
        for key, value in dotenv_values(path).items()
        if key and value is not None
    }


def _load_env_file() -> dict[str, str]:
    env_file = os.getenv("IBASE_ENV_FILE")
    dotenv_path = Path(env_file).expanduser() if env_file else DEFAULT_ENV_FILE
    return _read_env_file(str(dotenv_path))


def _get_env(name: str, default: str) -> str:
    env_value = os.getenv(name)
    if env_value is not None:
        return env_value
    return _load_env_file().get(name, default)


def _get_optional_env(name: str) -> str | None:
    env_value = os.getenv(name)
    if env_value is not None:
        return env_value or None
    file_value = _load_env_file().get(name)
    return file_value or None


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        raw = _load_env_file().get(name)
    if raw in (None, ""):
        return default
    return int(raw)


def _resolve_source_gateway_base_url() -> str:
    explicit = _get_optional_env("IBASE_GATEWAY_BASE_URL")
    if explicit:
        return explicit
    host = _get_env("IBASE_GATEWAY_HOST", "127.0.0.1")
    port = _get_int_env("IBASE_GATEWAY_PORT", 8000)
    if host == "0.0.0.0":
        host = "127.0.0.1"
    return f"http://{host}:{port}"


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
    push_timeout_seconds: int


@dataclass(frozen=True)
class ServiceAppSettings(CommonSettings):
    database_url: str
    qdrant_url: str
    qdrant_api_key: str | None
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
        gateway_base_url=_resolve_source_gateway_base_url(),
        gateway_api_key=_get_optional_env("IBASE_GATEWAY_API_KEY"),
        source_root=_get_env("IBASE_SOURCE_ROOT", "library"),
        push_batch_size=_get_int_env("IBASE_UPSTREAM_PUSH_BATCH_SIZE", 10),
        push_timeout_seconds=_get_int_env("IBASE_UPSTREAM_PUSH_TIMEOUT_SECONDS", 120),
    )


def _load_service_settings(app_name: AppName) -> ServiceAppSettings:
    return ServiceAppSettings(
        app_name=app_name,
        deployment_side=DeploymentSide.SERVICE,
        environment=RuntimeEnvironment(_get_env("IBASE_ENV", "dev")),
        log_level=_get_env("IBASE_LOG_LEVEL", "INFO"),
        database_url=_get_env("IBASE_DATABASE_URL", "postgresql://localhost/ibase"),
        qdrant_url=_get_env("IBASE_QDRANT_URL", "http://127.0.0.1:6333"),
        qdrant_api_key=_get_optional_env("IBASE_QDRANT_API_KEY"),
        redis_url=_get_env("IBASE_REDIS_URL", "redis://127.0.0.1:6379/0"),
        dense_model=_get_env("IBASE_DENSE_MODEL", "text-embedding-3-large"),
        sparse_model=_get_env("IBASE_SPARSE_MODEL", "bm25-v1"),
        dense_embedding_base_url=_get_env(
            "IBASE_DENSE_EMBEDDING_BASE_URL",
            "https://api.openai.com/v1",
        ),
        dense_embedding_api_key=_get_optional_env("IBASE_DENSE_EMBEDDING_API_KEY"),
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
        qdrant_api_key=base.qdrant_api_key,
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
        api_key=_get_optional_env("IBASE_GATEWAY_API_KEY"),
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
        qdrant_api_key=base.qdrant_api_key,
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
        qdrant_api_key=base.qdrant_api_key,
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
