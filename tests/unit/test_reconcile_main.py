from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import apps.service.ibase_reconcile.main as reconcile_main
from ibase.shared import load_reconcile_settings


class StubRuntime:
    def __init__(self):
        self.calls: list[tuple[str, tuple[str, ...] | None]] = []

    def run_recovery_cycle(self) -> dict[str, object]:
        self.calls.append(("recovery-cycle", None))
        return {
            "reclaimed_count": 1,
            "refreshed_target_count": 2,
        }

    def rebuild_chunk_targets(self, chunk_ids: tuple[str, ...]):
        self.calls.append(("rebuild", chunk_ids))
        return SimpleNamespace(updated_count=2, noop_count=1, failed_count=0)

    def reembed_chunk_targets(self, chunk_ids: tuple[str, ...]):
        self.calls.append(("reembed", chunk_ids))
        return SimpleNamespace(updated_count=1, noop_count=0, failed_count=0)


def _settings():
    return load_reconcile_settings()


def test_main_without_command_bootstraps_and_returns_zero(monkeypatch):
    monkeypatch.setattr(reconcile_main, "load_reconcile_settings", _settings)
    monkeypatch.setattr(reconcile_main, "configure_logging", lambda level: None)

    assert reconcile_main.main([]) == 0


def test_main_runs_recovery_cycle_and_prints_json(monkeypatch, capsys):
    runtime = StubRuntime()
    monkeypatch.setattr(reconcile_main, "load_reconcile_settings", _settings)
    monkeypatch.setattr(reconcile_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(reconcile_main, "create_reconcile_runtime", lambda settings: runtime)

    assert reconcile_main.main(["recovery-cycle"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["reclaimed_count"] == 1
    assert runtime.calls == [("recovery-cycle", None)]


def test_main_runs_rebuild_with_repeated_and_comma_separated_chunk_ids(
    monkeypatch,
    capsys,
):
    runtime = StubRuntime()
    monkeypatch.setattr(reconcile_main, "load_reconcile_settings", _settings)
    monkeypatch.setattr(reconcile_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(reconcile_main, "create_reconcile_runtime", lambda settings: runtime)

    assert (
        reconcile_main.main(
            ["rebuild", "--chunk-id", "chunk-001", "--chunk-id", "chunk-002,chunk-003"]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    assert output["updated_count"] == 2
    assert runtime.calls == [("rebuild", ("chunk-001", "chunk-002", "chunk-003"))]


def test_main_requires_chunk_ids_for_reembed(monkeypatch):
    monkeypatch.setattr(reconcile_main, "load_reconcile_settings", _settings)
    monkeypatch.setattr(reconcile_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(reconcile_main, "create_reconcile_runtime", lambda settings: StubRuntime())

    with pytest.raises(SystemExit) as exc:
        reconcile_main.main(["reembed"])

    assert exc.value.code == 2
