#!/usr/bin/env python3
"""Run the source-side markdown push flow."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT / "apps"))

from apps.source.ibase_upstream import create_source_runtime


def main() -> int:
    parser = argparse.ArgumentParser(description="Push markdown sources into iBase gateway")
    parser.add_argument("--file", dest="file_path", help="Push a single markdown file")
    args = parser.parse_args()

    runtime = create_source_runtime()
    if args.file_path:
        result = runtime.push_markdown_file(args.file_path)
    else:
        result = runtime.push_source_root()
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
