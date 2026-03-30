#!/usr/bin/env python3
"""Run one rebuild / re-embedding target refresh batch."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT / "apps"))

from apps.service.ibase_reconcile import create_reconcile_runtime


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh iBase projection targets")
    parser.add_argument(
        "--stage",
        choices=("rebuild", "reembed"),
        required=True,
        help="Projection refresh stage to run",
    )
    parser.add_argument("chunk_ids", nargs="+", help="Chunk ids to refresh")
    args = parser.parse_args()

    runtime = create_reconcile_runtime()
    if args.stage == "rebuild":
        result = runtime.rebuild_chunk_targets(tuple(args.chunk_ids))
    else:
        result = runtime.reembed_chunk_targets(tuple(args.chunk_ids))
    print(json.dumps(result.__dict__, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
