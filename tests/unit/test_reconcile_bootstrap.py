from __future__ import annotations

import apps.service.ibase_reconcile.bootstrap as reconcile_bootstrap
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.shared import load_reconcile_settings


class FakePointInspector:
    pass


def test_build_service_reconcile_runtime_wires_remote_adapters(monkeypatch):
    captured: dict[str, object] = {}
    repository = InMemoryIngestRepository()
    point_inspector = FakePointInspector()

    def fake_unit_of_work_factory(database_url: str):
        captured["database_url"] = database_url
        return lambda: InMemoryIngestUnitOfWork(repository)

    def fake_point_inspector_builder(qdrant_url: str, *, qdrant_api_key):
        captured["qdrant_url"] = qdrant_url
        captured["qdrant_api_key"] = qdrant_api_key
        return point_inspector

    monkeypatch.setattr(
        reconcile_bootstrap,
        "build_psycopg_unit_of_work_factory",
        fake_unit_of_work_factory,
    )
    monkeypatch.setattr(
        reconcile_bootstrap,
        "build_qdrant_point_inspector",
        fake_point_inspector_builder,
    )
    settings = load_reconcile_settings()

    runtime = reconcile_bootstrap.build_service_reconcile_runtime(settings)

    assert runtime.settings is settings
    assert captured["database_url"] == settings.database_url
    assert captured["qdrant_url"] == settings.qdrant_url
    assert captured["qdrant_api_key"] == settings.qdrant_api_key
    assert runtime.reconcile_service.point_inspector is point_inspector
    assert runtime.reconcile_service.projection_recipe.collection_name == (
        settings.evidence_collection_name
    )


def test_create_reconcile_runtime_loads_settings_and_configures_logging(monkeypatch):
    captured: dict[str, object] = {}
    settings = load_reconcile_settings()

    monkeypatch.setattr(reconcile_bootstrap, "load_reconcile_settings", lambda: settings)
    monkeypatch.setattr(
        reconcile_bootstrap,
        "configure_logging",
        lambda level: captured.setdefault("log_level", level),
    )
    monkeypatch.setattr(
        reconcile_bootstrap,
        "build_service_reconcile_runtime",
        lambda resolved_settings: captured.update({"settings": resolved_settings}) or "runtime",
    )

    runtime = reconcile_bootstrap.create_reconcile_runtime()

    assert runtime == "runtime"
    assert captured["log_level"] == settings.log_level
    assert captured["settings"] is settings
