from __future__ import annotations

import apps.service.ibase_gateway.bootstrap as gateway_bootstrap
from ibase.gw import InMemorySyncTaskQueue
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.shared import load_gateway_settings


def test_build_service_gateway_runtime_wires_remote_adapters(monkeypatch):
    captured: dict[str, object] = {}
    repository = InMemoryIngestRepository()
    queue = InMemorySyncTaskQueue()

    def fake_unit_of_work_factory(database_url: str):
        captured["database_url"] = database_url
        return lambda: InMemoryIngestUnitOfWork(repository)

    def fake_queue_builder(redis_url: str, *, app_name: str, task_name: str, queue_name: str):
        captured["redis_url"] = redis_url
        captured["app_name"] = app_name
        captured["task_name"] = task_name
        captured["queue_name"] = queue_name
        return queue

    monkeypatch.setattr(
        gateway_bootstrap,
        "build_psycopg_unit_of_work_factory",
        fake_unit_of_work_factory,
    )
    monkeypatch.setattr(
        gateway_bootstrap,
        "build_celery_sync_task_queue",
        fake_queue_builder,
    )
    settings = load_gateway_settings()

    runtime = gateway_bootstrap.build_service_gateway_runtime(settings)

    assert runtime.settings is settings
    assert captured["database_url"] == settings.database_url
    assert captured["redis_url"] == settings.redis_url
    assert captured["app_name"] == settings.app_name.value
    assert captured["task_name"] == settings.sync_task_name
    assert captured["queue_name"] == settings.sync_task_queue
    assert runtime.ingest_service.projection_recipe.dense_model == settings.dense_model
    assert runtime.ingest_service.projection_recipe.sparse_model == settings.sparse_model
    assert runtime.ingest_service.projection_recipe.collection_name == (
        settings.evidence_collection_name
    )
