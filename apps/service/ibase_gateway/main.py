"""Service-side gateway entrypoint."""

from __future__ import annotations

import argparse
import logging
from typing import Any
from typing import Sequence

from ibase.shared import configure_logging, load_gateway_settings

from .bootstrap import create_gateway_app


logger = logging.getLogger(__name__)


class MissingGatewayServerDependencyError(ImportError):
    """Raised when the ASGI server dependency is unavailable."""


def _import_uvicorn() -> Any:
    try:
        import uvicorn
    except ImportError as exc:
        raise MissingGatewayServerDependencyError(
            "uvicorn is required to run the iBase gateway server; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return uvicorn


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-gateway",
        description="Run the iBase service-side gateway.",
    )
    subparsers = parser.add_subparsers(dest="command")
    serve_parser = subparsers.add_parser(
        "serve",
        help="Start the ASGI gateway server.",
    )
    serve_parser.add_argument("--host", help="Bind host override.")
    serve_parser.add_argument("--port", type=int, help="Bind port override.")
    return parser


def create_app() -> Any:
    """ASGI entrypoint used by remote service deployment."""

    return create_gateway_app()


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else [])
    settings = load_gateway_settings()
    configure_logging(settings.log_level)
    if args.command == "serve":
        uvicorn = _import_uvicorn()
        uvicorn.run(
            create_gateway_app(settings),
            host=args.host or settings.host,
            port=args.port or settings.port,
            log_level=settings.log_level.lower(),
        )
        return 0
    logger.info(
        "service-side gateway bootstrapped",
        extra={
            "app_name": settings.app_name,
            "deployment_side": settings.deployment_side,
            "host": settings.host,
            "port": settings.port,
            "runtime_adapter_ready": True,
            "http_adapter_ready": True,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
