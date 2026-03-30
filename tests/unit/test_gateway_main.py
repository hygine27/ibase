from __future__ import annotations

from dataclasses import replace

import apps.service.ibase_gateway.main as gateway_main
from ibase.shared import load_gateway_settings


class StubUvicorn:
    def __init__(self):
        self.calls: list[dict[str, object]] = []

    def run(self, app, *, host: str, port: int, log_level: str):
        self.calls.append(
            {
                "app": app,
                "host": host,
                "port": port,
                "log_level": log_level,
            }
        )


def test_main_without_command_bootstraps_and_returns_zero(monkeypatch):
    monkeypatch.setattr(gateway_main, "load_gateway_settings", load_gateway_settings)
    monkeypatch.setattr(gateway_main, "configure_logging", lambda level: None)

    assert gateway_main.main([]) == 0


def test_main_runs_uvicorn_server_with_resolved_settings(monkeypatch):
    uvicorn = StubUvicorn()
    settings = replace(load_gateway_settings(), host="0.0.0.0", port=9100, log_level="WARNING")
    monkeypatch.setattr(gateway_main, "load_gateway_settings", lambda: settings)
    monkeypatch.setattr(gateway_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(gateway_main, "_import_uvicorn", lambda: uvicorn)
    monkeypatch.setattr(gateway_main, "create_gateway_app", lambda current_settings: "asgi-app")

    assert gateway_main.main(["serve"]) == 0

    assert uvicorn.calls == [
        {
            "app": "asgi-app",
            "host": "0.0.0.0",
            "port": 9100,
            "log_level": "warning",
        }
    ]


def test_main_allows_host_and_port_overrides(monkeypatch):
    uvicorn = StubUvicorn()
    settings = load_gateway_settings()
    monkeypatch.setattr(gateway_main, "load_gateway_settings", lambda: settings)
    monkeypatch.setattr(gateway_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(gateway_main, "_import_uvicorn", lambda: uvicorn)
    monkeypatch.setattr(gateway_main, "create_gateway_app", lambda current_settings: "asgi-app")

    assert gateway_main.main(["serve", "--host", "0.0.0.0", "--port", "9001"]) == 0

    assert uvicorn.calls[0]["host"] == "0.0.0.0"
    assert uvicorn.calls[0]["port"] == 9001
