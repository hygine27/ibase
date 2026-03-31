"""Service-side smoke command for iBase deployment verification."""

from __future__ import annotations

import argparse
import json
from typing import Any, Sequence

from apps.service.ibase_gateway.bootstrap import create_gateway_app
from apps.service.ibase_job_runner.bootstrap import (
    create_job_runner_runtime,
    create_service_job_runner_celery_app,
)
from apps.service.ibase_reconcile.bootstrap import create_reconcile_runtime
from apps.source.ibase_upstream.bootstrap import create_source_runtime
from ibase.pg import apply_schema
from ibase.qd import HashingSparseEmbedder
from ibase.shared import (
    configure_logging,
    load_gateway_settings,
    load_job_runner_settings,
    load_reconcile_settings,
    load_source_settings,
)


class MissingSmokeDependencyError(ImportError):
    """Raised when a required smoke-check dependency is unavailable."""


class DeterministicSmokeDenseEmbedder:
    """Small deterministic dense embedder used only for runtime wiring checks."""

    def __init__(self, vector_size: int = 8):
        self.vector_size = vector_size

    def embed(self, text: str) -> list[float]:
        normalized = text.encode("utf-8")
        material = list(normalized[: self.vector_size])
        if len(material) < self.vector_size:
            material.extend([0] * (self.vector_size - len(material)))
        return [value / 255.0 for value in material]


def _import_psycopg() -> Any:
    try:
        import psycopg
    except ImportError as exc:
        raise MissingSmokeDependencyError(
            "psycopg is required for iBase smoke checks; install service dependencies first"
        ) from exc
    return psycopg


def _import_redis() -> Any:
    try:
        import redis
    except ImportError as exc:
        raise MissingSmokeDependencyError(
            "redis is required for iBase smoke checks; install service dependencies first"
        ) from exc
    return redis


def _import_qdrant() -> Any:
    try:
        from qdrant_client import QdrantClient
    except ImportError as exc:
        raise MissingSmokeDependencyError(
            "qdrant-client is required for iBase smoke checks; install service dependencies first"
        ) from exc
    return QdrantClient


def _import_service_dependencies() -> tuple[str, ...]:
    modules = []
    for name in ("fastapi", "pydantic", "psycopg", "redis", "celery", "uvicorn", "qdrant_client"):
        __import__(name)
        modules.append(name)
    return tuple(modules)


def _check_postgres(database_url: str) -> dict[str, Any]:
    psycopg = _import_psycopg()
    with psycopg.connect(database_url) as connection:
        row = connection.execute("select 1 as ok").fetchone()
        return {"ok": bool(row), "database_url": database_url}


def _check_redis(redis_url: str) -> dict[str, Any]:
    redis = _import_redis()
    client = redis.Redis.from_url(redis_url)
    return {"ok": bool(client.ping()), "redis_url": redis_url}


def _check_qdrant(qdrant_url: str, *, api_key: str | None = None) -> dict[str, Any]:
    QdrantClient = _import_qdrant()
    client = QdrantClient(url=qdrant_url, api_key=api_key)
    collections = client.get_collections()
    return {
        "ok": True,
        "qdrant_url": qdrant_url,
        "collection_count": len(getattr(collections, "collections", [])),
    }


def _check_runtime_wiring() -> dict[str, Any]:
    gateway_settings = load_gateway_settings()
    job_runner_settings = load_job_runner_settings()
    reconcile_settings = load_reconcile_settings()
    source_settings = load_source_settings()

    gateway_app = create_gateway_app(gateway_settings)
    job_runner_runtime = create_job_runner_runtime(
        settings=job_runner_settings,
        dense_embedder=DeterministicSmokeDenseEmbedder(),
        sparse_embedder=HashingSparseEmbedder(max_features=64),
    )
    celery_app = create_service_job_runner_celery_app(
        settings=job_runner_settings,
        dense_embedder=DeterministicSmokeDenseEmbedder(),
        sparse_embedder=HashingSparseEmbedder(max_features=64),
    )
    reconcile_runtime = create_reconcile_runtime(reconcile_settings)
    source_runtime = create_source_runtime(source_settings)
    return {
        "gateway_app_ready": gateway_app is not None,
        "job_runner_runtime_ready": job_runner_runtime is not None,
        "job_runner_celery_ready": celery_app is not None,
        "reconcile_runtime_ready": reconcile_runtime is not None,
        "source_runtime_ready": source_runtime is not None,
    }


def run_smoke_checks(*, skip_schema_bootstrap: bool = False) -> dict[str, Any]:
    """Run the minimum deployment smoke checks and return a JSON-serializable summary."""

    imported_modules = _import_service_dependencies()
    gateway_settings = load_gateway_settings()
    if not skip_schema_bootstrap:
        schema_summary = apply_schema(gateway_settings.database_url).__dict__
    else:
        schema_summary = {"status": "skipped"}
    summary = {
        "dependencies": {
            "ok": True,
            "modules": imported_modules,
        },
        "schema_bootstrap": schema_summary,
        "postgres": _check_postgres(gateway_settings.database_url),
        "redis": _check_redis(gateway_settings.redis_url),
        "qdrant": _check_qdrant(
            gateway_settings.qdrant_url,
            api_key=gateway_settings.qdrant_api_key,
        ),
        "runtime_wiring": _check_runtime_wiring(),
    }
    summary["ok"] = all(
        (
            summary["dependencies"]["ok"],
            summary["postgres"]["ok"],
            summary["redis"]["ok"],
            summary["qdrant"]["ok"],
            all(summary["runtime_wiring"].values()),
        )
    )
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-smoke",
        description="Run the minimum deployment smoke checks for iBase.",
    )
    parser.add_argument(
        "--skip-schema-bootstrap",
        action="store_true",
        help="Skip applying the frozen PostgreSQL schema before connectivity checks.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else [])
    configure_logging(load_gateway_settings().log_level)
    summary = run_smoke_checks(skip_schema_bootstrap=args.skip_schema_bootstrap)
    print(
        json.dumps(
            summary,
            ensure_ascii=True,
            sort_keys=True,
            indent=2 if args.pretty else None,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
