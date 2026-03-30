#!/usr/bin/env python3
"""Run the iBase job-runner Celery worker from a repo checkout."""

from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "packages"))
sys.path.insert(0, str(PROJECT_ROOT / "apps"))

from apps.service.ibase_job_runner.main import main


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
