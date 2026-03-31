from __future__ import annotations

from importlib import import_module
import json
from types import SimpleNamespace


smoke_main = import_module("apps.service.ibase_smoke.main")


def test_run_smoke_checks_runs_all_checks(monkeypatch):
    calls: list[tuple[str, object]] = []
    monkeypatch.setattr(
        smoke_main,
        "_import_service_dependencies",
        lambda: ("fastapi", "psycopg"),
    )
    monkeypatch.setattr(
        smoke_main,
        "load_gateway_settings",
        lambda: type(
            "GatewaySettings",
            (),
            {
                "database_url": "postgresql://db/ibase",
                "redis_url": "redis://redis/0",
                "qdrant_url": "http://qdrant:6333",
                "qdrant_api_key": "secret-key",
                "log_level": "INFO",
            },
        )(),
    )
    monkeypatch.setattr(
        smoke_main,
        "apply_schema",
        lambda database_url: calls.append(("schema", database_url))
        or SimpleNamespace(
            status="applied",
            schema_path="/tmp/schema.sql",
            existing_table_count=0,
        ),
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_postgres",
        lambda database_url: calls.append(("postgres", database_url))
        or {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_redis",
        lambda redis_url: calls.append(("redis", redis_url))
        or {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_qdrant",
        lambda qdrant_url, *, api_key=None: calls.append(("qdrant", (qdrant_url, api_key)))
        or {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_runtime_wiring",
        lambda: calls.append(("runtime", None))
        or {
            "gateway_app_ready": True,
            "job_runner_runtime_ready": True,
            "job_runner_celery_ready": True,
            "reconcile_runtime_ready": True,
            "source_runtime_ready": True,
        },
    )

    summary = smoke_main.run_smoke_checks()

    assert summary["ok"] is True
    assert summary["schema_bootstrap"]["status"] == "applied"
    assert calls == [
        ("schema", "postgresql://db/ibase"),
        ("postgres", "postgresql://db/ibase"),
        ("redis", "redis://redis/0"),
        ("qdrant", ("http://qdrant:6333", "secret-key")),
        ("runtime", None),
    ]


def test_run_smoke_checks_can_skip_schema_bootstrap(monkeypatch):
    monkeypatch.setattr(smoke_main, "_import_service_dependencies", lambda: ("fastapi",))
    monkeypatch.setattr(
        smoke_main,
        "load_gateway_settings",
        lambda: type(
            "GatewaySettings",
            (),
            {
                "database_url": "postgresql://db/ibase",
                "redis_url": "redis://redis/0",
                "qdrant_url": "http://qdrant:6333",
                "qdrant_api_key": "secret-key",
                "log_level": "INFO",
            },
        )(),
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_postgres",
        lambda database_url: {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_redis",
        lambda redis_url: {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_qdrant",
        lambda qdrant_url, *, api_key=None: {"ok": True},
    )
    monkeypatch.setattr(
        smoke_main,
        "_check_runtime_wiring",
        lambda: {
            "gateway_app_ready": True,
            "job_runner_runtime_ready": True,
            "job_runner_celery_ready": True,
            "reconcile_runtime_ready": True,
            "source_runtime_ready": True,
        },
    )

    summary = smoke_main.run_smoke_checks(skip_schema_bootstrap=True)

    assert summary["schema_bootstrap"]["status"] == "skipped"


def test_main_prints_json(monkeypatch, capsys):
    monkeypatch.setattr(smoke_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(
        smoke_main,
        "load_gateway_settings",
        lambda: type("GatewaySettings", (), {"log_level": "INFO"})(),
    )
    monkeypatch.setattr(
        smoke_main,
        "run_smoke_checks",
        lambda skip_schema_bootstrap=False: {
            "ok": True,
            "schema_bootstrap": {"status": "applied"},
        },
    )

    assert smoke_main.main(["--pretty"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
