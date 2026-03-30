from __future__ import annotations

import pytest

import apps.service.ibase_job_runner.celery_app as job_runner_celery
from apps.service.ibase_job_runner.celery_app import (
    MissingWorkerDependencyError,
    build_job_runner_celery_app,
)
from ibase.jr import SyncChunkTaskMessage
from ibase.shared import load_job_runner_settings


class FakeConf(dict):
    def update(self, **kwargs):
        super().update(kwargs)


def test_build_job_runner_celery_app_registers_frozen_task(monkeypatch):
    registered: dict[str, object] = {}

    class FakeCelery:
        def __init__(self, name, broker, backend):
            self.name = name
            self.broker = broker
            self.backend = backend
            self.conf = FakeConf()

        def task(self, *, name: str, queue: str):
            def decorator(handler):
                registered["name"] = name
                registered["queue"] = queue
                registered["handler"] = handler
                return handler

            return decorator

    monkeypatch.setattr(job_runner_celery, "_import_celery", lambda: FakeCelery)
    settings = load_job_runner_settings()
    seen: list[SyncChunkTaskMessage] = []
    celery_app = build_job_runner_celery_app(
        settings,
        sync_handler=lambda message: seen.append(message) or {"status": "ok"},
    )

    result = registered["handler"]("chunk-001")

    assert celery_app.broker == settings.redis_url
    assert celery_app.conf["task_default_queue"] == settings.sync_task_queue
    assert registered["name"] == settings.sync_task_name
    assert registered["queue"] == settings.sync_task_queue
    assert seen == [SyncChunkTaskMessage(chunk_id="chunk-001")]
    assert result == {"status": "ok"}


def test_build_job_runner_celery_app_raises_clear_error_on_missing_dependency(monkeypatch):
    def _raise_missing():
        raise MissingWorkerDependencyError("missing celery")

    monkeypatch.setattr(job_runner_celery, "_import_celery", _raise_missing)

    with pytest.raises(MissingWorkerDependencyError, match="missing celery"):
        build_job_runner_celery_app(load_job_runner_settings())
