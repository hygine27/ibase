"""Service-side reconcile entrypoint."""

from __future__ import annotations

import argparse
import json
import logging
from typing import Sequence

from ibase.shared import configure_logging, load_reconcile_settings

from .bootstrap import create_reconcile_runtime


logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-reconcile",
        description="Run iBase recovery and projection maintenance tasks.",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser(
        "recovery-cycle",
        help="Run timeout reclaim plus recent reconciliation sweep.",
    )

    rebuild_parser = subparsers.add_parser(
        "rebuild",
        help="Refresh projection targets for explicit chunk ids.",
    )
    rebuild_parser.add_argument(
        "--chunk-id",
        dest="chunk_ids",
        action="append",
        default=[],
        help="Chunk id to rebuild. May be provided multiple times or as comma-separated values.",
    )

    reembed_parser = subparsers.add_parser(
        "reembed",
        help="Refresh embedding targets for explicit chunk ids.",
    )
    reembed_parser.add_argument(
        "--chunk-id",
        dest="chunk_ids",
        action="append",
        default=[],
        help="Chunk id to reembed. May be provided multiple times or as comma-separated values.",
    )
    return parser


def _parse_chunk_ids(raw_values: Sequence[str]) -> tuple[str, ...]:
    chunk_ids: list[str] = []
    for raw_value in raw_values:
        for item in raw_value.split(","):
            normalized = item.strip()
            if normalized:
                chunk_ids.append(normalized)
    return tuple(chunk_ids)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else [])
    settings = load_reconcile_settings()
    configure_logging(settings.log_level)

    if args.command is None:
        logger.info(
            "service-side reconcile bootstrapped",
            extra={
                "app_name": settings.app_name,
                "deployment_side": settings.deployment_side,
                "batch_size": settings.batch_size,
                "runtime_adapter_ready": True,
                "recovery_adapter_ready": True,
            },
        )
        return 0

    runtime = create_reconcile_runtime(settings)
    if args.command == "recovery-cycle":
        print(json.dumps(runtime.run_recovery_cycle(), ensure_ascii=True, sort_keys=True))
        return 0

    chunk_ids = _parse_chunk_ids(args.chunk_ids)
    if not chunk_ids:
        parser.error(f"{args.command} requires at least one --chunk-id")
    if args.command == "rebuild":
        summary = runtime.rebuild_chunk_targets(chunk_ids)
        print(json.dumps(summary.__dict__, ensure_ascii=True, sort_keys=True))
        return 0
    if args.command == "reembed":
        summary = runtime.reembed_chunk_targets(chunk_ids)
        print(json.dumps(summary.__dict__, ensure_ascii=True, sort_keys=True))
        return 0

    parser.error(f"unsupported command: {args.command}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
