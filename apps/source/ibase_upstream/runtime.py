"""Source-side runtime for markdown-oriented upstream pushes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ibase.shared import SourceAppSettings, utc_now
from ibase.up import GatewayPushClient, build_markdown_push_requests


def _batched(items: tuple[object, ...], batch_size: int) -> tuple[tuple[object, ...], ...]:
    return tuple(items[index : index + batch_size] for index in range(0, len(items), batch_size))


@dataclass
class UpstreamRuntime:
    """Thin source-side runtime for building and pushing markdown chunks."""

    settings: SourceAppSettings
    client: GatewayPushClient
    clock: Callable[[], object] = utc_now

    def push_markdown_file(self, file_path: str | Path) -> dict[str, object]:
        requests = build_markdown_push_requests(
            source_root=self.settings.source_root,
            file_path=file_path,
            producer=self.settings.app_name.value,
            observed_at=self.clock(),
        )
        batches = _batched(requests, self.settings.push_batch_size)
        responses = [
            self.client.push_batch(batch) if len(batch) > 1 else self.client.push_chunk(batch[0])
            for batch in batches
        ]
        return {
            "file_path": str(file_path),
            "request_count": len(requests),
            "batch_count": len(batches),
            "responses": responses,
        }

    def push_source_root(self) -> dict[str, object]:
        source_root = Path(self.settings.source_root)
        markdown_files = tuple(sorted(source_root.rglob("*.md")))
        file_results = [self.push_markdown_file(path) for path in markdown_files]
        return {
            "file_count": len(markdown_files),
            "request_count": sum(int(item["request_count"]) for item in file_results),
            "files": file_results,
        }
