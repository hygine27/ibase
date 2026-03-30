"""Service-side job runner entrypoint."""

from __future__ import annotations

import argparse
import logging
from typing import Any
from typing import Sequence

from ibase.shared import configure_logging, load_job_runner_settings

from .bootstrap import create_service_job_runner_celery_app


logger = logging.getLogger(__name__)


def create_app() -> Any:
    """Celery entrypoint used by remote worker deployment."""

    return create_service_job_runner_celery_app()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-job-runner",
        description="Run the iBase service-side Celery worker.",
    )
    subparsers = parser.add_subparsers(dest="command")
    worker_parser = subparsers.add_parser(
        "worker",
        help="Start the Celery worker for chunk projection sync.",
    )
    worker_parser.add_argument(
        "--loglevel",
        default=None,
        help="Celery worker log level override. Defaults to settings.log_level.",
    )
    worker_parser.add_argument(
        "--concurrency",
        type=int,
        default=None,
        help="Celery worker concurrency override. Defaults to settings.worker_concurrency.",
    )
    worker_parser.add_argument(
        "--pool",
        default=None,
        help="Celery worker pool override, for example prefork or solo.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else [])
    settings = load_job_runner_settings()
    configure_logging(settings.log_level)
    if args.command == "worker":
        celery_app = create_service_job_runner_celery_app(settings)
        worker_argv = [
            "worker",
            f"--loglevel={(args.loglevel or settings.log_level).lower()}",
            f"--concurrency={args.concurrency or settings.worker_concurrency}",
            f"--queues={settings.sync_task_queue}",
        ]
        if args.pool:
            worker_argv.append(f"--pool={args.pool}")
        celery_app.worker_main(worker_argv)
        return 0
    logger.info(
        "service-side job runner bootstrapped",
        extra={
            "app_name": settings.app_name,
            "deployment_side": settings.deployment_side,
            "worker_concurrency": settings.worker_concurrency,
            "sync_task_name": settings.sync_task_name,
            "sync_task_queue": settings.sync_task_queue,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
