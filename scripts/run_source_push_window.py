#!/usr/bin/env python3
"""Push one source type within a time window into the iBase gateway."""

from __future__ import annotations

import argparse
from datetime import datetime
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT))

from apps.source.ibase_upstream import create_source_runtime
from ibase.up.source_window import build_source_window, iter_windowed_source_files


_ASIA_SHANGHAI = ZoneInfo("Asia/Shanghai")


def _resolve_optional_arg(*values: str | None) -> str | None:
    for value in values:
        if value:
            return value
    return None


def _resolve_start_arg(value: str | None) -> str:
    resolved = _resolve_optional_arg(value, os.getenv("START"), os.getenv("start"))
    if resolved:
        return resolved
    return build_default_start()


def build_default_start() -> str:
    yesterday = (create_now() - timedelta(days=1)).date()
    return yesterday.strftime("%Y%m%d")


def create_now() -> datetime:
    return datetime.now(_ASIA_SHANGHAI)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Push one source type within a time window into iBase gateway"
    )
    parser.add_argument(
        "--source-type",
        choices=(
            "onepage_stock",
            "onepage_industry",
            "market_intelligence",
            "paperless",
        ),
        default=os.getenv("SOURCE_TYPE"),
        help="Source type to push. May also be supplied via SOURCE_TYPE.",
    )
    parser.add_argument(
        "--start",
        help=(
            "Inclusive window start: yyyymmdd or yyyymmddThhmmss. "
            "May also be supplied via START/start. "
            "Defaults to current date - 1 day in Asia/Shanghai."
        ),
    )
    parser.add_argument(
        "--end",
        help=(
            "Inclusive window end: yyyymmdd or yyyymmddThhmmss. "
            "May also be supplied via END/end. Defaults to now."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List matched files without pushing them.",
    )
    args = parser.parse_args()

    source_type = _resolve_optional_arg(
        args.source_type,
        os.getenv("SOURCE_TYPE"),
    )
    if not source_type:
        raise SystemExit("SOURCE_TYPE / corresponding CLI argument is required")
    start = _resolve_start_arg(args.start)
    end = _resolve_optional_arg(args.end, os.getenv("END"), os.getenv("end"))

    runtime = create_source_runtime()
    now = create_now()
    window = build_source_window(start=start, end=end, now=now)
    matched_files = iter_windowed_source_files(
        source_root=runtime.settings.source_root,
        source_type=source_type,
        window=window,
    )

    if args.dry_run:
        print(
            json.dumps(
                {
                    "source_type": source_type,
                    "start": window.start.isoformat(),
                    "end": window.end.isoformat(),
                    "matched_count": len(matched_files),
                    "files": [
                        {
                            "file_path": str(item.file_path),
                            "effective_ts": item.effective_ts.isoformat(),
                        }
                        for item in matched_files
                    ],
                },
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0

    file_results = [runtime.push_markdown_file(item.file_path) for item in matched_files]
    print(
        json.dumps(
            {
                "source_type": source_type,
                "start": window.start.isoformat(),
                "end": window.end.isoformat(),
                "matched_count": len(matched_files),
                "pushed_file_count": len(file_results),
                "request_count": sum(int(item["request_count"]) for item in file_results),
                "files": file_results,
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
