#!/usr/bin/env python3
"""Run one service-side reconcile / timeout-recovery cycle."""

from __future__ import annotations

import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT / "apps"))

from apps.service.ibase_reconcile import create_reconcile_runtime


def main() -> int:
    runtime = create_reconcile_runtime()
    print(json.dumps(runtime.run_recovery_cycle(), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
