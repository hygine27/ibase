"""PostgreSQL schema bootstrap helpers for iBase."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Sequence

from .psycopg_ingest import MissingPostgresDependencyError, _import_psycopg


DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "sql" / "001_ib_pg_v1_schema.sql"
REQUIRED_TABLES = (
    "documents",
    "artifacts",
    "artifact_extractions",
    "chunks",
    "entities",
    "entity_relations",
    "qdrant_sync_state",
    "pipeline_runs",
    "retrieval_queries",
    "retrieval_hits",
)


class SchemaBootstrapError(RuntimeError):
    """Raised when the schema bootstrap cannot proceed safely."""


@dataclass(frozen=True)
class SchemaBootstrapSummary:
    status: str
    schema_path: str
    existing_table_count: int


def _default_database_url() -> str:
    return os.getenv("IBASE_DATABASE_URL", "postgresql://localhost/ibase")


def _load_schema_sql(schema_path: Path) -> str:
    if not schema_path.is_file():
        raise SchemaBootstrapError(f"schema file not found: {schema_path}")
    return schema_path.read_text(encoding="utf-8")


def _fetch_existing_tables(connection: Any) -> tuple[str, ...]:
    cursor = connection.execute(
        """
        select tablename
        from pg_catalog.pg_tables
        where schemaname = 'public'
          and tablename = any(%s)
        order by tablename asc
        """,
        (list(REQUIRED_TABLES),),
    )
    return tuple(row[0] for row in cursor.fetchall())


def apply_schema(
    database_url: str,
    *,
    schema_path: str | Path = DEFAULT_SCHEMA_PATH,
) -> SchemaBootstrapSummary:
    """Apply the frozen v1 schema to an empty database, or no-op if already initialized."""

    psycopg, _, _ = _import_psycopg()
    resolved_schema_path = Path(schema_path)
    schema_sql = _load_schema_sql(resolved_schema_path)
    with psycopg.connect(database_url) as connection:
        existing_tables = _fetch_existing_tables(connection)
        existing_count = len(existing_tables)
        if existing_count == len(REQUIRED_TABLES):
            return SchemaBootstrapSummary(
                status="already_initialized",
                schema_path=str(resolved_schema_path),
                existing_table_count=existing_count,
            )
        if existing_count != 0:
            raise SchemaBootstrapError(
                "partial iBase schema detected; refusing automatic bootstrap. "
                f"existing tables: {', '.join(existing_tables)}"
            )
        connection.execute(schema_sql)
        verified_tables = _fetch_existing_tables(connection)
        if len(verified_tables) != len(REQUIRED_TABLES):
            raise SchemaBootstrapError(
                "schema bootstrap finished without all required iBase tables present"
            )
        return SchemaBootstrapSummary(
            status="applied",
            schema_path=str(resolved_schema_path),
            existing_table_count=0,
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ibase-init-db",
        description="Apply the frozen iBase PostgreSQL schema to a target database.",
    )
    parser.add_argument(
        "--database-url",
        default=_default_database_url(),
        help="PostgreSQL connection URL. Defaults to IBASE_DATABASE_URL.",
    )
    parser.add_argument(
        "--schema-file",
        default=str(DEFAULT_SCHEMA_PATH),
        help="Path to the SQL schema file. Defaults to sql/001_ib_pg_v1_schema.sql.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else [])
    summary = apply_schema(args.database_url, schema_path=args.schema_file)
    print(json.dumps(summary.__dict__, ensure_ascii=True, sort_keys=True))
    return 0


__all__ = [
    "DEFAULT_SCHEMA_PATH",
    "REQUIRED_TABLES",
    "MissingPostgresDependencyError",
    "SchemaBootstrapError",
    "SchemaBootstrapSummary",
    "apply_schema",
    "main",
]
