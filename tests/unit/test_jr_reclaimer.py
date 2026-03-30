from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import replace

from ibase.domain import PipelineRunRecord, PipelineRunStage, PipelineRunStatus, SyncStatus
from ibase.jr import (
    SYNC_TIMEOUT_ERROR_CODE,
    SYNC_TIMEOUT_RUN_MISSING_ERROR_CODE,
    TimeoutReclaimerService,
)
from ibase.pg import InMemoryIngestUnitOfWork

from test_jr_sync_service import _seed_repository


def test_timeout_reclaimer_marks_sync_state_failed_and_closes_running_run():
    repository = _seed_repository()
    timed_out_at = datetime(2026, 3, 29, 11, 40, tzinfo=timezone.utc)
    repository.upsert_sync_state(
        replace(
            repository.get_sync_state("chunk-001"),
            sync_status=SyncStatus.SYNCING,
            lock_version=1,
            syncing_started_at=timed_out_at,
        )
    )
    repository.upsert_pipeline_run(
        PipelineRunRecord(
            run_id="run-001",
            stage=PipelineRunStage.SYNC_QDRANT,
            trigger_source="gateway_enqueue",
            status=PipelineRunStatus.RUNNING,
            chunk_id="chunk-001",
            input_version="hash-001",
            job_payload={"chunk_id": "chunk-001"},
            started_at=timed_out_at,
        )
    )
    service = TimeoutReclaimerService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
        run_id_factory=lambda: "unused",
    )

    summary = service.reclaim_timed_out_syncs(timeout_seconds=600, limit=10)

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run("run-001")
    assert summary.reclaimed_count == 1
    assert summary.run_missing_count == 0
    assert state.sync_status == SyncStatus.FAILED
    assert state.last_error_code == SYNC_TIMEOUT_ERROR_CODE
    assert run.status == PipelineRunStatus.FAILED
    assert run.error_code == SYNC_TIMEOUT_ERROR_CODE


def test_timeout_reclaimer_creates_failed_audit_when_running_run_is_missing():
    repository = _seed_repository()
    repository.upsert_sync_state(
        replace(
            repository.get_sync_state("chunk-001"),
            sync_status=SyncStatus.SYNCING,
            lock_version=1,
            syncing_started_at=datetime(2026, 3, 29, 11, 40, tzinfo=timezone.utc),
        )
    )
    service = TimeoutReclaimerService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
        run_id_factory=lambda: "run-timeout-missing",
    )

    summary = service.reclaim_timed_out_syncs(timeout_seconds=600, limit=10)

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run("run-timeout-missing")
    assert summary.reclaimed_count == 1
    assert summary.run_missing_count == 1
    assert state.last_error_code == SYNC_TIMEOUT_ERROR_CODE
    assert run.status == PipelineRunStatus.FAILED
    assert run.error_code == SYNC_TIMEOUT_RUN_MISSING_ERROR_CODE
