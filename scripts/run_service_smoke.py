#!/usr/bin/env python3
"""Run the iBase deployment smoke checks from a repo checkout."""

from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT / "apps"))

from apps.service.ibase_smoke.main import main


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
