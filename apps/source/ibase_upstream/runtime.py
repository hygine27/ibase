"""Source-side runtime for markdown-oriented upstream pushes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ibase.shared import SourceAppSettings, utc_now
from ibase.up import (
    GatewayPushClient,
    build_market_intelligence_push_requests,
    build_markdown_push_requests,
    is_gateway_timeout_error,
)


def _batched(items: tuple[object, ...], batch_size: int) -> tuple[tuple[object, ...], ...]:
    return tuple(items[index : index + batch_size] for index in range(0, len(items), batch_size))


@dataclass
class UpstreamRuntime:
    """Thin source-side runtime for building and pushing markdown chunks."""

    settings: SourceAppSettings
    client: GatewayPushClient
    clock: Callable[[], object] = utc_now

    def _build_requests_for_file(self, file_path: str | Path):
        path = Path(file_path)
        normalized = path.as_posix().lower()
        if path.suffix.lower() == ".json" and "/market-intelligence/" in normalized:
            return build_market_intelligence_push_requests(
                source_root=self.settings.source_root,
                file_path=path,
                producer=self.settings.app_name.value,
                observed_at=self.clock(),
            )
        return build_markdown_push_requests(
            source_root=self.settings.source_root,
            file_path=path,
            producer=self.settings.app_name.value,
            observed_at=self.clock(),
        )

    def _push_batch_with_fallback(self, batch: tuple[object, ...]) -> list[dict[str, object]]:
        if not batch:
            return []
        if len(batch) == 1:
            return [self.client.push_chunk(batch[0])]
        try:
            return [self.client.push_batch(batch)]
        except Exception as exc:
            if not is_gateway_timeout_error(exc):
                raise
            midpoint = len(batch) // 2
            left = tuple(batch[:midpoint])
            right = tuple(batch[midpoint:])
            return self._push_batch_with_fallback(left) + self._push_batch_with_fallback(right)

    def push_markdown_file(self, file_path: str | Path) -> dict[str, object]:
        requests = self._build_requests_for_file(file_path)
        if not requests:
            return {
                "file_path": str(file_path),
                "status": "skipped",
                "skip_reason": "no_push_requests",
                "request_count": 0,
                "batch_count": 0,
                "responses": [],
            }
        batches = _batched(requests, self.settings.push_batch_size)
        responses = []
        for batch in batches:
            responses.extend(self._push_batch_with_fallback(batch))
        return {
            "file_path": str(file_path),
            "status": "pushed",
            "request_count": len(requests),
            "batch_count": len(batches),
            "responses": responses,
        }

    def push_source_root(self) -> dict[str, object]:
        source_root = Path(self.settings.source_root)
        markdown_files = tuple(sorted(source_root.rglob("*.md")))
        market_intelligence_json_files = tuple(
            sorted((source_root / "market-intelligence").rglob("*.json"))
        ) if (source_root / "market-intelligence").exists() else ()
        source_files = markdown_files + market_intelligence_json_files
        file_results = [self.push_markdown_file(path) for path in source_files]
        return {
            "file_count": len(source_files),
            "skipped_file_count": sum(1 for item in file_results if item.get("status") == "skipped"),
            "request_count": sum(int(item["request_count"]) for item in file_results),
            "files": file_results,
        }
