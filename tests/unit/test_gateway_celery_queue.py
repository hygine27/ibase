from __future__ import annotations

import pytest

import apps.service.ibase_gateway.celery_queue as gateway_queue
from apps.service.ibase_gateway.celery_queue import (
    MissingQueueDependencyError,
    build_celery_sync_task_queue,
    build_gateway_celery_app,
)
from ibase.gw import SyncTask


class FakeCeleryApp:
    def __init__(self):
        self.sent: list[tuple[str, dict[str, object]]] = []

    def send_task(self, task_name, **kwargs):
        self.sent.append((task_name, kwargs))


class FakeConf(dict):
    def update(self, **kwargs):
        super().update(kwargs)


def test_build_gateway_celery_app_configures_remote_defaults(monkeypatch):
    created = []

    class FakeCelery:
        def __init__(self, name, broker, backend):
            self.name = name
            self.broker = broker
            self.backend = backend
            self.conf = FakeConf()
            created.append(self)

    monkeypatch.setattr(gateway_queue, "_import_celery", lambda: FakeCelery)

    celery_app = build_gateway_celery_app(
        "redis://service:6379/0",
        app_name="ibase_gateway",
        queue_name="ibase.sync_qdrant",
    )

    assert celery_app is created[0]
    assert celery_app.broker == "redis://service:6379/0"
    assert celery_app.conf["task_default_queue"] == "ibase.sync_qdrant"
    assert celery_app.conf["task_serializer"] == "json"


def test_build_celery_sync_task_queue_dispatches_expected_payload():
    celery_app = FakeCeleryApp()
    queue = build_celery_sync_task_queue(
        "redis://service:6379/0",
        app_name="ibase_gateway",
        task_name="ibase.job_runner.sync_qdrant_chunk",
        queue_name="ibase.sync_qdrant",
        celery_app=celery_app,
    )

    queue.enqueue(
        SyncTask(
            chunk_id="chunk-001",
        )
    )

    assert celery_app.sent == [
        (
            "ibase.job_runner.sync_qdrant_chunk",
            {
                "kwargs": {
                    "chunk_id": "chunk-001",
                },
                "queue": "ibase.sync_qdrant",
            },
        )
    ]


def test_build_gateway_celery_app_raises_clear_error_on_missing_dependency(monkeypatch):
    def _raise_missing():
        raise MissingQueueDependencyError("missing celery")

    monkeypatch.setattr(gateway_queue, "_import_celery", _raise_missing)

    with pytest.raises(MissingQueueDependencyError, match="missing celery"):
        build_gateway_celery_app(
            "redis://service:6379/0",
            app_name="ibase_gateway",
        )
