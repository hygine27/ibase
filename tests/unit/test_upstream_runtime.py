from __future__ import annotations

from datetime import datetime, timezone

from apps.source.ibase_upstream.runtime import UpstreamRuntime
from ibase.shared import load_source_settings
from ibase.up import GatewayPushError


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


class TimeoutOnceBatchClient(StubClient):
    def __init__(self):
        super().__init__()
        self.batch_attempts = 0

    def push_batch(self, requests):
        requests = list(requests)
        self.batch_attempts += 1
        if len(requests) > 1:
            raise GatewayPushError("gateway request timed out")
        return super().push_batch(requests)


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
        push_timeout_seconds=settings.push_timeout_seconds,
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


def test_upstream_runtime_scans_market_intelligence_json_files(tmp_path):
    source_root = tmp_path / "library"
    market_root = source_root / "market-intelligence" / "2026-03-29"
    market_root.mkdir(parents=True)
    (market_root / "entry.json").write_text(
        '{"id":"abc123","content":"即时情报正文\\n\\n第二段","createTime":"2026-03-29 20:16:01"}',
        encoding="utf-8",
    )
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
        push_timeout_seconds=settings.push_timeout_seconds,
    )
    client = StubClient()
    runtime = UpstreamRuntime(
        settings=settings,
        client=client,
        clock=lambda: datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    summary = runtime.push_source_root()

    assert summary["file_count"] == 1
    assert summary["request_count"] == 1
    assert client.batches == [1]


def test_upstream_runtime_skips_empty_market_intelligence_json_files(tmp_path):
    source_root = tmp_path / "library"
    market_root = source_root / "market-intelligence" / "2026-03-29"
    market_root.mkdir(parents=True)
    (market_root / "entry.json").write_text(
        '{"id":"abc123","content":"","createTime":"2026-03-29 20:16:01"}',
        encoding="utf-8",
    )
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
        push_timeout_seconds=settings.push_timeout_seconds,
    )
    client = StubClient()
    runtime = UpstreamRuntime(
        settings=settings,
        client=client,
        clock=lambda: datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    summary = runtime.push_source_root()

    assert summary["file_count"] == 1
    assert summary["skipped_file_count"] == 1
    assert summary["request_count"] == 0
    assert client.batches == []
    assert summary["files"][0]["status"] == "skipped"
    assert summary["files"][0]["skip_reason"] == "no_push_requests"


def test_upstream_runtime_splits_batch_after_timeout(tmp_path):
    source_root = tmp_path / "library"
    source_root.mkdir()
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
        push_timeout_seconds=settings.push_timeout_seconds,
    )
    client = TimeoutOnceBatchClient()
    runtime = UpstreamRuntime(
        settings=settings,
        client=client,
        clock=lambda: datetime(2026, 3, 29, tzinfo=timezone.utc),
    )
    runtime._build_requests_for_file = lambda file_path: (object(), object(), object(), object())

    summary = runtime.push_markdown_file(source_root / "note-a.md")

    assert summary["status"] == "pushed"
    assert summary["request_count"] == 4
    assert client.batch_attempts == 3
    assert client.batches == [1, 1, 1, 1]
    assert len(summary["responses"]) == 4
