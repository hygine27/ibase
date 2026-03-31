from __future__ import annotations

from datetime import datetime, timezone

from ibase.domain.sync_state import SyncStateRecord, SyncStatus, build_evidence_identity
from ibase.jr import (
    PROJECTION_HASH_MISMATCH_ERROR_CODE,
    build_claimed_sync_state,
    build_failed_sync_state,
    build_synced_sync_state,
    is_claimable_sync_state,
)


def _build_state(**kwargs) -> SyncStateRecord:
    sync_status = kwargs.pop("sync_status", SyncStatus.ENQUEUED)
    return SyncStateRecord(
        chunk_id="chunk-001",
        collection_name="ibase_evidence_chunks",
        point_id=build_evidence_identity("chunk-001").point_id,
        projection_hash="hash-001",
        sync_status=sync_status,
        **kwargs,
    )


def test_build_claimed_sync_state_claims_enqueued_and_increments_lock_version():
    claimed = build_claimed_sync_state(
        _build_state(lock_version=0),
        claimed_at=datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    assert claimed is not None
    assert claimed.sync_status == SyncStatus.SYNCING
    assert claimed.lock_version == 1
    assert claimed.last_attempted_at is not None
    assert claimed.syncing_started_at is not None


def test_terminal_projection_hash_mismatch_failed_state_is_not_claimable():
    state = _build_state(
        sync_status=SyncStatus.FAILED,
        last_error_code=PROJECTION_HASH_MISMATCH_ERROR_CODE,
    )

    assert is_claimable_sync_state(state) is False
    assert build_claimed_sync_state(
        state,
        claimed_at=datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    ) is None


def test_success_and_failure_transitions_reset_or_increment_retry_state():
    syncing = _build_state(
        sync_status=SyncStatus.SYNCING,
        lock_version=1,
        retry_count=2,
        syncing_started_at=datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
        last_error_code="old_error",
        last_error_message="old",
    )

    failed = build_failed_sync_state(
        syncing,
        error_code="projection_write_failed",
        error_message="qdrant down",
    )
    synced = build_synced_sync_state(
        syncing,
        chunk_version="v2",
        dense_model="dense-v1",
        sparse_model="sparse-v1",
        synced_at=datetime(2026, 3, 29, 12, 5, tzinfo=timezone.utc),
    )

    assert failed.sync_status == SyncStatus.FAILED
    assert failed.retry_count == 3
    assert failed.last_error_code == "projection_write_failed"
    assert failed.syncing_started_at is None

    assert synced.sync_status == SyncStatus.SYNCED
    assert synced.retry_count == 0
    assert synced.synced_projection_hash == "hash-001"
    assert synced.synced_chunk_version == "v2"
    assert synced.last_error_code is None
    assert synced.syncing_started_at is None
