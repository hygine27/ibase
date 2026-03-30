from __future__ import annotations

from dataclasses import replace

import apps.service.ibase_job_runner.main as job_runner_main
from ibase.shared import load_job_runner_settings


class StubCeleryApp:
    def __init__(self):
        self.worker_calls: list[list[str]] = []

    def worker_main(self, argv):
        self.worker_calls.append(list(argv))


def test_main_without_command_bootstraps_and_returns_zero(monkeypatch):
    monkeypatch.setattr(job_runner_main, "load_job_runner_settings", load_job_runner_settings)
    monkeypatch.setattr(job_runner_main, "configure_logging", lambda level: None)

    assert job_runner_main.main([]) == 0


def test_main_runs_worker_with_settings_defaults(monkeypatch):
    settings = replace(
        load_job_runner_settings(),
        sync_task_queue="ibase.sync",
        worker_concurrency=4,
        log_level="WARNING",
    )
    celery_app = StubCeleryApp()
    monkeypatch.setattr(job_runner_main, "load_job_runner_settings", lambda: settings)
    monkeypatch.setattr(job_runner_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(
        job_runner_main,
        "create_service_job_runner_celery_app",
        lambda current_settings: celery_app,
    )

    assert job_runner_main.main(["worker"]) == 0

    assert celery_app.worker_calls == [
        ["worker", "--loglevel=warning", "--concurrency=4", "--queues=ibase.sync"]
    ]


def test_main_allows_worker_flag_overrides(monkeypatch):
    settings = load_job_runner_settings()
    celery_app = StubCeleryApp()
    monkeypatch.setattr(job_runner_main, "load_job_runner_settings", lambda: settings)
    monkeypatch.setattr(job_runner_main, "configure_logging", lambda level: None)
    monkeypatch.setattr(
        job_runner_main,
        "create_service_job_runner_celery_app",
        lambda current_settings: celery_app,
    )

    assert (
        job_runner_main.main(
            ["worker", "--loglevel", "INFO", "--concurrency", "1", "--pool", "solo"]
        )
        == 0
    )

    assert celery_app.worker_calls == [
        [
            "worker",
            "--loglevel=info",
            "--concurrency=1",
            f"--queues={settings.sync_task_queue}",
            "--pool=solo",
        ]
    ]
