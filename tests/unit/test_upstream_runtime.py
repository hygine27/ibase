from __future__ import annotations

from datetime import datetime, timezone

from apps.source.ibase_upstream.runtime import UpstreamRuntime
from ibase.shared import load_source_settings


class StubClient:
    def __init__(self):
        self.batches: list[int] = []

    def push_chunk(self, request):
        self.batches.append(1)
        return {"status": "ok"}

    def push_batch(self, requests):
        requests = list(requests)
        self.batches.append(len(requests))
        return {"success_count": len(requests), "error_count": 0, "results": []}


def test_upstream_runtime_scans_markdown_files_and_pushes_batches(tmp_path, monkeypatch):
    source_root = tmp_path / "library"
    source_root.mkdir()
    (source_root / "note-a.md").write_text("# 标题\n正文\n", encoding="utf-8")
    (source_root / "note-b.md").write_text("# 标题\n正文\n", encoding="utf-8")
    settings = load_source_settings()
    settings = settings.__class__(
        app_name=settings.app_name,
        deployment_side=settings.deployment_side,
        environment=settings.environment,
        log_level=settings.log_level,
        gateway_base_url=settings.gateway_base_url,
        gateway_api_key=settings.gateway_api_key,
        source_root=str(source_root),
        push_batch_size=8,
    )
    client = StubClient()
    runtime = UpstreamRuntime(
        settings=settings,
        client=client,
        clock=lambda: datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    summary = runtime.push_source_root()

    assert summary["file_count"] == 2
    assert summary["request_count"] >= 2
    assert len(client.batches) == 2
