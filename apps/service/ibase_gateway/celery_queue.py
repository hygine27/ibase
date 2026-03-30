"""Celery-backed queue adapter for gateway sync tasks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ibase.gw.ingest_service import SyncTask, SyncTaskQueue
from ibase.jr import (
    SYNC_QDRANT_TASK_NAME,
    SYNC_QDRANT_TASK_QUEUE,
    SyncChunkTaskMessage,
    encode_sync_chunk_task_message,
)


DEFAULT_SYNC_TASK_NAME = SYNC_QDRANT_TASK_NAME
DEFAULT_SYNC_TASK_QUEUE = SYNC_QDRANT_TASK_QUEUE


class MissingQueueDependencyError(ImportError):
    """Raised when Celery/Redis service dependencies are unavailable."""


def _import_celery() -> Any:
    try:
        from celery import Celery
    except ImportError as exc:
        raise MissingQueueDependencyError(
            "celery with redis support is required for the iBase gateway queue adapter; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return Celery


@dataclass
class CelerySyncTaskQueue:
    """Queue adapter that dispatches sync tasks to the remote worker."""

    celery_app: Any
    task_name: str = DEFAULT_SYNC_TASK_NAME
    queue_name: str | None = DEFAULT_SYNC_TASK_QUEUE

    def enqueue(self, task: SyncTask) -> None:
        payload = encode_sync_chunk_task_message(
            SyncChunkTaskMessage(chunk_id=task.chunk_id)
        )
        send_kwargs: dict[str, Any] = {"kwargs": payload}
        if self.queue_name:
            send_kwargs["queue"] = self.queue_name
        self.celery_app.send_task(self.task_name, **send_kwargs)


def build_gateway_celery_app(
    redis_url: str,
    *,
    app_name: str,
    queue_name: str = DEFAULT_SYNC_TASK_QUEUE,
) -> Any:
    """Build the service-side Celery application lazily."""

    Celery = _import_celery()
    celery_app = Celery(app_name, broker=redis_url, backend=redis_url)
    celery_app.conf.update(
        task_default_queue=queue_name,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        broker_connection_retry_on_startup=True,
    )
    return celery_app


def build_celery_sync_task_queue(
    redis_url: str,
    *,
    app_name: str,
    task_name: str = DEFAULT_SYNC_TASK_NAME,
    queue_name: str = DEFAULT_SYNC_TASK_QUEUE,
    celery_app: Any | None = None,
) -> SyncTaskQueue:
    """Build a Celery-backed queue adapter for gateway runtime wiring."""

    if celery_app is None:
        celery_app = build_gateway_celery_app(
            redis_url,
            app_name=app_name,
            queue_name=queue_name,
        )
    return CelerySyncTaskQueue(
        celery_app=celery_app,
        task_name=task_name,
        queue_name=queue_name,
    )
