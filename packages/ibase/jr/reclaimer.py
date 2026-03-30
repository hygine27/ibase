"""Timeout recovery for stuck `syncing` rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable
from uuid import uuid4

from ibase.domain import PipelineRunStage, PipelineTriggerSource, SyncStatus
from ibase.shared import utc_now

from .audit import build_failed_pipeline_run, build_running_pipeline_run
from .claim import SYNC_TIMEOUT_ERROR_CODE, SYNC_TIMEOUT_RUN_MISSING_ERROR_CODE, build_failed_sync_state
from .repositories import SyncUnitOfWork


def _default_run_id() -> str:
    return f"run-{uuid4().hex}"


@dataclass(frozen=True)
class TimeoutReclaimSummary:
    reclaimed_count: int = 0
    skipped_count: int = 0
    run_missing_count: int = 0


@dataclass
class TimeoutReclaimerService:
    """Reclaim timed-out syncing states and close their audit runs."""

    unit_of_work_factory: Callable[[], SyncUnitOfWork]
    clock: Callable[[], object] = utc_now
    run_id_factory: Callable[[], str] = _default_run_id

    def reclaim_timed_out_syncs(
        self,
        *,
        timeout_seconds: int,
        limit: int,
    ) -> TimeoutReclaimSummary:
        started_before = self.clock() - timedelta(seconds=timeout_seconds)
        with self.unit_of_work_factory() as unit_of_work:
            candidates = unit_of_work.repository.list_timed_out_sync_states(
                started_before=started_before,
                limit=limit,
            )

        summary = TimeoutReclaimSummary()
        for candidate in candidates:
            completed_at = self.clock()
            reclaimed_state = build_failed_sync_state(
                candidate,
                error_code=SYNC_TIMEOUT_ERROR_CODE,
                error_message=(
                    "syncing state exceeded timeout window and was reclaimed by IB-JR"
                ),
            )
            with self.unit_of_work_factory() as unit_of_work:
                updated = unit_of_work.repository.put_sync_state_if_version(
                    reclaimed_state,
                    expected_lock_version=candidate.lock_version,
                    expected_status=SyncStatus.SYNCING,
                )
                if not updated:
                    summary = TimeoutReclaimSummary(
                        reclaimed_count=summary.reclaimed_count,
                        skipped_count=summary.skipped_count + 1,
                        run_missing_count=summary.run_missing_count,
                    )
                    continue

                running_run = unit_of_work.repository.find_latest_running_pipeline_run(
                    candidate.chunk_id,
                    stage=PipelineRunStage.SYNC_QDRANT,
                )
                if running_run is None:
                    summary = TimeoutReclaimSummary(
                        reclaimed_count=summary.reclaimed_count + 1,
                        skipped_count=summary.skipped_count,
                        run_missing_count=summary.run_missing_count + 1,
                    )
                    timeout_run = build_failed_pipeline_run(
                        build_running_pipeline_run(
                            run_id=self.run_id_factory(),
                            stage=PipelineRunStage.SYNC_QDRANT,
                            trigger_source=PipelineTriggerSource.TIMEOUT_RECLAIMER,
                            started_at=completed_at,
                            chunk_id=candidate.chunk_id,
                            input_version=candidate.projection_hash,
                            job_payload={"chunk_id": candidate.chunk_id},
                        ),
                        finished_at=completed_at,
                        error_code=SYNC_TIMEOUT_RUN_MISSING_ERROR_CODE,
                        error_message=(
                            "timed-out syncing state was reclaimed but no running audit row was found"
                        ),
                    )
                    unit_of_work.repository.upsert_pipeline_run(timeout_run)
                else:
                    summary = TimeoutReclaimSummary(
                        reclaimed_count=summary.reclaimed_count + 1,
                        skipped_count=summary.skipped_count,
                        run_missing_count=summary.run_missing_count,
                    )
                    unit_of_work.repository.upsert_pipeline_run(
                        build_failed_pipeline_run(
                            running_run,
                            finished_at=completed_at,
                            error_code=SYNC_TIMEOUT_ERROR_CODE,
                            error_message=(
                                "syncing state exceeded timeout window and was reclaimed by IB-JR"
                            ),
                        )
                    )
                unit_of_work.commit()

        return summary
