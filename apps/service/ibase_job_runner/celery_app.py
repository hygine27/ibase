"""Celery app wiring for the service-side job runner."""

from __future__ import annotations

from typing import Any, Callable

from ibase.jr import (
    SyncChunkTaskMessage,
    decode_sync_chunk_task_message,
)
from ibase.shared import JobRunnerAppSettings, configure_logging, load_job_runner_settings


class MissingWorkerDependencyError(ImportError):
    """Raised when Celery/Redis dependencies are unavailable for IB-JR."""


def _import_celery() -> Any:
    try:
        from celery import Celery
    except ImportError as exc:
        raise MissingWorkerDependencyError(
            "celery with redis support is required for the iBase job runner; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return Celery


def build_job_runner_celery_app(
    settings: JobRunnerAppSettings,
    *,
    sync_handler: Callable[[SyncChunkTaskMessage], Any] | None = None,
) -> Any:
    """Build the remote Celery app and register the frozen sync task name."""

    Celery = _import_celery()
    celery_app = Celery(
        settings.app_name.value,
        broker=settings.redis_url,
        backend=settings.redis_url,
    )
    celery_app.conf.update(
        task_default_queue=settings.sync_task_queue,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        broker_connection_retry_on_startup=True,
    )

    @celery_app.task(
        name=settings.sync_task_name,
        queue=settings.sync_task_queue,
    )
    def sync_qdrant_chunk(chunk_id: str) -> Any:
        message = decode_sync_chunk_task_message({"chunk_id": chunk_id})
        if sync_handler is None:
            raise RuntimeError("IB-JR sync handler is not wired")
        return sync_handler(message)

    return celery_app


def create_celery_app(
    settings: JobRunnerAppSettings | None = None,
    *,
    sync_handler: Callable[[SyncChunkTaskMessage], Any] | None = None,
) -> Any:
    """Create the remote Celery app for worker deployment."""

    resolved_settings = settings or load_job_runner_settings()
    configure_logging(resolved_settings.log_level)
    return build_job_runner_celery_app(
        resolved_settings,
        sync_handler=sync_handler,
    )
