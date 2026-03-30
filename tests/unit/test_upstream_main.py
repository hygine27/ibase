from __future__ import annotations

import json

import apps.source.ibase_upstream.main as upstream_main
from ibase.shared import load_source_settings


class StubRuntime:
    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []

    def push_source_root(self):
        self.calls.append(("push-source-root", None))
        return {"file_count": 1, "request_count": 2}

    def push_markdown_file(self, file_path: str):
        self.calls.append(("push-file", file_path))
        return {"file_path": file_path, "request_count": 1}


def test_main_without_command_bootstraps_and_returns_zero(monkeypatch):
    monkeypatch.setattr(upstream_main, "load_source_settings", load_source_settings)
    monkeypatch.setattr(upstream_main, "configure_logging", lambda level: None)

    assert upstream_main.main([]) == 0


def test_main_pushes_source_root(monkeypatch, capsys):
    runtime = StubRuntime()
    monkeypatch.setattr(upstream_main, "load_source_settings", load_source_settings)
    monkeypatch.setattr(upstream_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(upstream_main, "create_source_runtime", lambda settings: runtime)

    assert upstream_main.main(["push-source-root"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["file_count"] == 1
    assert runtime.calls == [("push-source-root", None)]


def test_main_pushes_single_file(monkeypatch, capsys):
    runtime = StubRuntime()
    monkeypatch.setattr(upstream_main, "load_source_settings", load_source_settings)
    monkeypatch.setattr(upstream_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(upstream_main, "create_source_runtime", lambda settings: runtime)

    assert upstream_main.main(["push-file", "--file-path", "library/demo.md"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["file_path"] == "library/demo.md"
    assert runtime.calls == [("push-file", "library/demo.md")]

