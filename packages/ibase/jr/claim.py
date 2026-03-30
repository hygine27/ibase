"""Frozen sync-state transitions for IB-JR."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from ibase.domain.sync_state import SyncStateRecord, SyncStatus


PROJECTION_HASH_MISMATCH_ERROR_CODE = "projection_hash_mismatch"
PROJECTION_BUILD_FAILED_ERROR_CODE = "projection_build_failed"
PROJECTION_WRITE_FAILED_ERROR_CODE = "projection_write_failed"
CHUNK_MISSING_ERROR_CODE = "chunk_missing"
DOCUMENT_MISSING_ERROR_CODE = "document_missing"
SYNC_TIMEOUT_ERROR_CODE = "sync_timeout"
SYNC_TIMEOUT_RUN_MISSING_ERROR_CODE = "sync_timeout_run_missing"
PROJECTION_MISSING_ERROR_CODE = "projection_missing"


def is_terminal_sync_error_code(error_code: str | None) -> bool:
    return error_code == PROJECTION_HASH_MISMATCH_ERROR_CODE


def is_claimable_sync_state(record: SyncStateRecord) -> bool:
    """Return whether the current deployment may claim this sync state.

    `enqueued` is treated as claimable here because the current service-side path
    publishes broker messages directly from `IB-GW`, so the worker legitimately
    consumes queue-dispatched work without an extra dispatcher process.
    """

    if record.sync_status in (
        SyncStatus.PENDING,
        SyncStatus.ENQUEUED,
        SyncStatus.STALE,
    ):
        return True
    if record.sync_status != SyncStatus.FAILED:
        return False
    return not is_terminal_sync_error_code(record.last_error_code)


def build_claimed_sync_state(
    record: SyncStateRecord,
    *,
    claimed_at: datetime,
) -> SyncStateRecord | None:
    if not is_claimable_sync_state(record):
        return None
    return replace(
        record,
        sync_status=SyncStatus.SYNCING,
        lock_version=record.lock_version + 1,
        syncing_started_at=claimed_at,
        last_attempted_at=claimed_at,
    )


def build_synced_sync_state(
    record: SyncStateRecord,
    *,
    chunk_version: str,
    dense_model: str,
    sparse_model: str,
    synced_at: datetime,
) -> SyncStateRecord:
    if record.sync_status != SyncStatus.SYNCING:
        raise ValueError("sync success transition requires syncing state")
    return replace(
        record,
        sync_status=SyncStatus.SYNCED,
        synced_projection_hash=record.projection_hash,
        synced_chunk_version=chunk_version,
        synced_dense_model=dense_model,
        synced_sparse_model=sparse_model,
        retry_count=0,
        syncing_started_at=None,
        last_synced_at=synced_at,
        last_error_code=None,
        last_error_message=None,
    )


def build_failed_sync_state(
    record: SyncStateRecord,
    *,
    error_code: str,
    error_message: str | None,
) -> SyncStateRecord:
    if record.sync_status != SyncStatus.SYNCING:
        raise ValueError("sync failure transition requires syncing state")
    return replace(
        record,
        sync_status=SyncStatus.FAILED,
        retry_count=record.retry_count + 1,
        syncing_started_at=None,
        last_error_code=error_code,
        last_error_message=error_message,
    )
