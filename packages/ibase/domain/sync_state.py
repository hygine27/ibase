"""Domain objects shared by gateway and job runner."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid5


@dataclass(frozen=True)
class SyncStateIdentity:
    """Stable identity for one evidence projection record."""

    collection_name: str
    point_id: str
    chunk_id: str


class SyncStatus(StrEnum):
    """Frozen sync status values shared by write and worker paths."""

    PENDING = "pending"
    ENQUEUED = "enqueued"
    SYNCING = "syncing"
    SYNCED = "synced"
    FAILED = "failed"
    STALE = "stale"


@dataclass(frozen=True)
class SyncStateRecord:
    """Projection sync state persisted in PostgreSQL."""

    chunk_id: str
    collection_name: str
    point_id: str
    projection_hash: str
    sync_status: SyncStatus
    synced_projection_hash: str | None = None
    synced_chunk_version: str | None = None
    synced_dense_model: str | None = None
    synced_sparse_model: str | None = None
    lock_version: int = 0
    retry_count: int = 0
    syncing_started_at: datetime | None = None
    last_enqueued_at: datetime | None = None
    last_attempted_at: datetime | None = None
    last_synced_at: datetime | None = None
    last_error_code: str | None = None
    last_error_message: str | None = None


EVIDENCE_COLLECTION_NAME = "ibase_evidence_chunks"
EVIDENCE_POINT_ID_NAMESPACE = UUID("8d43f8aa-2474-4f41-8390-8421f6272952")


def build_evidence_point_id(chunk_id: str) -> str:
    """Derive the stable Qdrant-compatible UUID point id for one chunk."""

    return str(uuid5(EVIDENCE_POINT_ID_NAMESPACE, chunk_id))


def build_evidence_identity(chunk_id: str) -> SyncStateIdentity:
    """Build the canonical evidence collection identity for a chunk."""
    return SyncStateIdentity(
        collection_name=EVIDENCE_COLLECTION_NAME,
        point_id=build_evidence_point_id(chunk_id),
        chunk_id=chunk_id,
    )
