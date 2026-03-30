"""PostgreSQL adapters for iBase."""

from .psycopg_ingest import (
    MissingPostgresDependencyError,
    PsycopgIngestRepository,
    PsycopgIngestUnitOfWork,
    build_psycopg_unit_of_work_factory,
)
from .repositories import InMemoryIngestRepository, IngestRepository, StoredChunk
from .schema import (
    DEFAULT_SCHEMA_PATH,
    REQUIRED_TABLES,
    SchemaBootstrapError,
    SchemaBootstrapSummary,
    apply_schema,
)
from .unit_of_work import InMemoryIngestUnitOfWork, IngestUnitOfWork

__all__ = [
    "DEFAULT_SCHEMA_PATH",
    "InMemoryIngestRepository",
    "InMemoryIngestUnitOfWork",
    "IngestRepository",
    "IngestUnitOfWork",
    "MissingPostgresDependencyError",
    "PsycopgIngestRepository",
    "PsycopgIngestUnitOfWork",
    "REQUIRED_TABLES",
    "SchemaBootstrapError",
    "SchemaBootstrapSummary",
    "StoredChunk",
    "apply_schema",
    "build_psycopg_unit_of_work_factory",
]
