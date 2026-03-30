"""Source-side upstream entrypoint."""

from __future__ import annotations

import argparse
import json
import logging
from typing import Sequence

from ibase.shared import configure_logging, load_source_settings

from .bootstrap import create_source_runtime


logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-upstream",
        description="Run the iBase source-side markdown producer.",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser(
        "push-source-root",
        help="Scan the configured source root and push all markdown files.",
    )
    push_file = subparsers.add_parser(
        "push-file",
        help="Push one markdown file to the gateway.",
    )
    push_file.add_argument("--file-path", required=True, help="Path to one markdown file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else [])
    settings = load_source_settings()
    configure_logging(settings.log_level)

    if args.command is None:
        logger.info(
            "source-side app bootstrapped",
            extra={
                "app_name": settings.app_name,
                "deployment_side": settings.deployment_side,
                "gateway_base_url": settings.gateway_base_url,
                "source_root": settings.source_root,
            },
        )
        return 0

    runtime = create_source_runtime(settings)
    if args.command == "push-source-root":
        print(json.dumps(runtime.push_source_root(), ensure_ascii=True, sort_keys=True))
        return 0
    if args.command == "push-file":
        print(
            json.dumps(
                runtime.push_markdown_file(args.file_path),
                ensure_ascii=True,
                sort_keys=True,
            )
        )
        return 0

    parser.error(f"unsupported command: {args.command}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
