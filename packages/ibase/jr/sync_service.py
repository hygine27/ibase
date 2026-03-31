"""IB-JR sync service for truth-driven projection execution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import uuid4
from typing import Any, Callable, Protocol

from ibase.domain import (
    PipelineRunRecord,
    PipelineRunStage,
    PipelineTriggerSource,
    SyncStateRecord,
    SyncStatus,
)
from ibase.qd import ChunkProjection, ProjectionRecipe, aggregate_chunk_entity_projection, build_chunk_projection
from ibase.shared import utc_now

from .audit import (
    build_failed_pipeline_run,
    build_running_pipeline_run,
    build_succeeded_pipeline_run,
)
from .claim import (
    CHUNK_MISSING_ERROR_CODE,
    DOCUMENT_MISSING_ERROR_CODE,
    PROJECTION_BUILD_FAILED_ERROR_CODE,
    PROJECTION_HASH_MISMATCH_ERROR_CODE,
    PROJECTION_WRITE_FAILED_ERROR_CODE,
    build_claimed_sync_state,
    build_failed_sync_state,
    build_synced_sync_state,
)
from .repositories import SyncUnitOfWork
from .task_message import SyncChunkTaskMessage

SYNC_OWNERSHIP_LOST_ERROR_CODE = "sync_ownership_lost"


class ProjectionWriter(Protocol):
    """Abstraction used by the sync service to write one chunk projection."""

    def upsert_chunk_projection(self, projection: ChunkProjection) -> None: ...


class SyncAttemptStatus(StrEnum):
    SKIPPED = "skipped"
    SYNCED = "synced"
    FAILED = "failed"
    OWNERSHIP_LOST = "ownership_lost"


@dataclass(frozen=True)
class SyncAttemptResult:
    """Outcome returned by one job-runner sync attempt."""

    chunk_id: str
    status: SyncAttemptStatus
    claimed: bool
    sync_status: SyncStatus | None
    target_projection_hash: str | None
    computed_projection_hash: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    run_id: str | None = None


@dataclass(frozen=True)
class TruthProjectionInputs:
    """Authority inputs loaded from PG before projection execution."""

    document: Any
    chunk: Any
    sync_state: SyncStateRecord
    entity_projection: Any


@dataclass(frozen=True)
class ClaimLoadResult:
    claimed_state: SyncStateRecord | None = None
    truth_inputs: TruthProjectionInputs | None = None
    pipeline_run: PipelineRunRecord | None = None
    result: SyncAttemptResult | None = None


def encode_sync_attempt_result(result: SyncAttemptResult) -> dict[str, Any]:
    return {
        "chunk_id": result.chunk_id,
        "status": result.status.value,
        "claimed": result.claimed,
        "sync_status": None if result.sync_status is None else result.sync_status.value,
        "target_projection_hash": result.target_projection_hash,
        "computed_projection_hash": result.computed_projection_hash,
        "error_code": result.error_code,
        "error_message": result.error_message,
        "run_id": result.run_id,
    }


def _default_run_id() -> str:
    return f"run-{uuid4().hex}"


@dataclass
class JobRunnerSyncService:
    """Claim, rebuild, and persist one evidence projection."""

    unit_of_work_factory: Callable[[], SyncUnitOfWork]
    projection_writer: ProjectionWriter
    projection_recipe: ProjectionRecipe
    clock: Callable[[], Any] = utc_now
    run_id_factory: Callable[[], str] = _default_run_id

    def sync_chunk(
        self,
        message: SyncChunkTaskMessage,
        *,
        stage: PipelineRunStage = PipelineRunStage.SYNC_QDRANT,
        trigger_source: PipelineTriggerSource | str = PipelineTriggerSource.GATEWAY_ENQUEUE,
    ) -> SyncAttemptResult:
        claim_load_result = self._claim_and_load_truth(
            message.chunk_id,
            stage=stage,
            trigger_source=trigger_source,
        )
        if claim_load_result.result is not None:
            return claim_load_result.result
        if (
            claim_load_result.claimed_state is None
            or claim_load_result.truth_inputs is None
            or claim_load_result.pipeline_run is None
        ):
            raise RuntimeError("claim-and-load did not return a terminal result or truth inputs")
        claimed_state = claim_load_result.claimed_state
        inputs = claim_load_result.truth_inputs
        pipeline_run = claim_load_result.pipeline_run

        try:
            projection = build_chunk_projection(
                inputs.document,
                inputs.chunk,
                inputs.entity_projection,
                self.projection_recipe,
            )
        except Exception as exc:
            return self._fail_attempt(
                claimed_state,
                pipeline_run,
                error_code=PROJECTION_BUILD_FAILED_ERROR_CODE,
                error_message=str(exc),
            )

        if projection.projection_hash != claimed_state.projection_hash:
            return self._fail_attempt(
                claimed_state,
                pipeline_run,
                error_code=PROJECTION_HASH_MISMATCH_ERROR_CODE,
                error_message=(
                    "computed projection hash does not match qdrant_sync_state target"
                ),
                computed_projection_hash=projection.projection_hash,
            )

        try:
            self.projection_writer.upsert_chunk_projection(projection)
        except Exception as exc:
            return self._fail_attempt(
                claimed_state,
                pipeline_run,
                error_code=PROJECTION_WRITE_FAILED_ERROR_CODE,
                error_message=str(exc),
                computed_projection_hash=projection.projection_hash,
            )

        completed_at = self.clock()
        synced_state = build_synced_sync_state(
            claimed_state,
            chunk_version=inputs.chunk.chunk_version,
            dense_model=self.projection_recipe.dense_model,
            sparse_model=self.projection_recipe.sparse_model,
            synced_at=completed_at,
        )
        succeeded_run = build_succeeded_pipeline_run(
            pipeline_run,
            finished_at=completed_at,
            output_version=projection.projection_hash,
        )
        with self.unit_of_work_factory() as unit_of_work:
            updated = unit_of_work.repository.put_sync_state_if_version(
                synced_state,
                expected_lock_version=claimed_state.lock_version,
                expected_status=SyncStatus.SYNCING,
            )
            unit_of_work.repository.upsert_pipeline_run(
                succeeded_run
                if updated
                else build_failed_pipeline_run(
                    pipeline_run,
                    finished_at=completed_at,
                    error_code=SYNC_OWNERSHIP_LOST_ERROR_CODE,
                    error_message="sync state changed before success could be recorded",
                )
            )
            unit_of_work.commit()
        if not updated:
            return SyncAttemptResult(
                chunk_id=claimed_state.chunk_id,
                status=SyncAttemptStatus.OWNERSHIP_LOST,
                claimed=True,
                sync_status=None,
                target_projection_hash=claimed_state.projection_hash,
                computed_projection_hash=projection.projection_hash,
                error_code=SYNC_OWNERSHIP_LOST_ERROR_CODE,
                error_message="sync state changed before success could be recorded",
                run_id=pipeline_run.run_id,
            )
        return SyncAttemptResult(
            chunk_id=claimed_state.chunk_id,
            status=SyncAttemptStatus.SYNCED,
            claimed=True,
            sync_status=synced_state.sync_status,
            target_projection_hash=claimed_state.projection_hash,
            computed_projection_hash=projection.projection_hash,
            run_id=pipeline_run.run_id,
        )

    def _claim_and_load_truth(
        self,
        chunk_id: str,
        *,
        stage: PipelineRunStage,
        trigger_source: PipelineTriggerSource | str,
    ) -> ClaimLoadResult:
        claimed_at = self.clock()
        deferred_failure: tuple[SyncStateRecord, PipelineRunRecord, str, str] | None = None
        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository
            current_state = repository.get_sync_state(chunk_id)
            if current_state is None:
                return ClaimLoadResult(
                    result=SyncAttemptResult(
                        chunk_id=chunk_id,
                        status=SyncAttemptStatus.SKIPPED,
                        claimed=False,
                        sync_status=None,
                        target_projection_hash=None,
                        error_code="sync_state_missing",
                        error_message="qdrant_sync_state row does not exist",
                    )
                )

            claimed_state = None
            claim_state = current_state
            for attempt in range(2):
                candidate = build_claimed_sync_state(claim_state, claimed_at=claimed_at)
                if candidate is None:
                    error_code = (
                        "sync_claim_conflict"
                        if attempt > 0
                        else "sync_state_not_claimable"
                    )
                    error_message = (
                        "qdrant_sync_state changed to a non-claimable state"
                        if attempt > 0
                        else "qdrant_sync_state is not claimable"
                    )
                    return ClaimLoadResult(
                        result=SyncAttemptResult(
                            chunk_id=chunk_id,
                            status=SyncAttemptStatus.SKIPPED,
                            claimed=False,
                            sync_status=claim_state.sync_status,
                            target_projection_hash=claim_state.projection_hash,
                            error_code=error_code,
                            error_message=error_message,
                        )
                    )

                updated = repository.put_sync_state_if_version(
                    candidate,
                    expected_lock_version=claim_state.lock_version,
                    expected_status=claim_state.sync_status,
                )
                if updated:
                    claimed_state = candidate
                    break

                refreshed_state = repository.get_sync_state(chunk_id)
                if refreshed_state is None:
                    return ClaimLoadResult(
                        result=SyncAttemptResult(
                            chunk_id=chunk_id,
                            status=SyncAttemptStatus.SKIPPED,
                            claimed=False,
                            sync_status=None,
                            target_projection_hash=None,
                            error_code="sync_state_missing",
                            error_message="qdrant_sync_state row disappeared during claim",
                        )
                    )
                claim_state = refreshed_state
            if claimed_state is None:
                return ClaimLoadResult(
                    result=SyncAttemptResult(
                        chunk_id=chunk_id,
                        status=SyncAttemptStatus.SKIPPED,
                        claimed=False,
                        sync_status=claim_state.sync_status,
                        target_projection_hash=claim_state.projection_hash,
                        error_code="sync_claim_conflict",
                        error_message="qdrant_sync_state was claimed by another worker",
                    )
                )

            pipeline_run = build_running_pipeline_run(
                run_id=self.run_id_factory(),
                stage=stage,
                trigger_source=trigger_source,
                started_at=claimed_at,
                chunk_id=chunk_id,
                input_version=claimed_state.projection_hash,
                job_payload={"chunk_id": chunk_id},
            )
            repository.upsert_pipeline_run(pipeline_run)
            stored_chunk = repository.get_stored_chunk(chunk_id)
            if stored_chunk is None:
                deferred_failure = (
                    claimed_state,
                    pipeline_run,
                    CHUNK_MISSING_ERROR_CODE,
                    "truth chunk is missing from PostgreSQL",
                )
                unit_of_work.commit()
            else:
                document = repository.get_document(stored_chunk.record.doc_id)
                if document is None:
                    deferred_failure = (
                        claimed_state,
                        pipeline_run,
                        DOCUMENT_MISSING_ERROR_CODE,
                        "truth document is missing from PostgreSQL",
                    )
                    unit_of_work.commit()
                else:
                    relations = repository.list_chunk_entity_relations(chunk_id)
                    entities_by_id = {
                        relation.entity_id: entity
                        for relation in relations
                        if (entity := repository.get_entity(relation.entity_id)) is not None
                    }
                    entity_projection = aggregate_chunk_entity_projection(
                        chunk_id,
                        entities_by_id,
                        relations,
                    )
                    unit_of_work.commit()
                    return ClaimLoadResult(
                        claimed_state=claimed_state,
                        pipeline_run=pipeline_run,
                        truth_inputs=TruthProjectionInputs(
                            document=document,
                            chunk=stored_chunk.record,
                            sync_state=claimed_state,
                            entity_projection=entity_projection,
                        ),
                    )

        if deferred_failure is None:
            raise RuntimeError("claim-and-load exited without truth inputs or terminal result")
        claimed_state, pipeline_run, error_code, error_message = deferred_failure
        return ClaimLoadResult(
            result=self._fail_attempt(
                claimed_state,
                pipeline_run,
                error_code=error_code,
                error_message=error_message,
            )
        )

    def _fail_attempt(
        self,
        claimed_state: SyncStateRecord,
        pipeline_run: PipelineRunRecord,
        *,
        error_code: str,
        error_message: str | None,
        computed_projection_hash: str | None = None,
    ) -> SyncAttemptResult:
        completed_at = self.clock()
        failed_state = build_failed_sync_state(
            claimed_state,
            error_code=error_code,
            error_message=error_message,
        )
        failed_run = build_failed_pipeline_run(
            pipeline_run,
            finished_at=completed_at,
            error_code=error_code,
            error_message=error_message,
        )
        with self.unit_of_work_factory() as unit_of_work:
            updated = unit_of_work.repository.put_sync_state_if_version(
                failed_state,
                expected_lock_version=claimed_state.lock_version,
                expected_status=SyncStatus.SYNCING,
            )
            unit_of_work.repository.upsert_pipeline_run(
                failed_run
                if updated
                else build_failed_pipeline_run(
                    pipeline_run,
                    finished_at=completed_at,
                    error_code=SYNC_OWNERSHIP_LOST_ERROR_CODE,
                    error_message="sync state changed before failure could be recorded",
                )
            )
            unit_of_work.commit()
        if not updated:
            return SyncAttemptResult(
                chunk_id=claimed_state.chunk_id,
                status=SyncAttemptStatus.OWNERSHIP_LOST,
                claimed=True,
                sync_status=None,
                target_projection_hash=claimed_state.projection_hash,
                computed_projection_hash=computed_projection_hash,
                error_code=SYNC_OWNERSHIP_LOST_ERROR_CODE,
                error_message="sync state changed before failure could be recorded",
                run_id=pipeline_run.run_id,
            )
        return SyncAttemptResult(
            chunk_id=claimed_state.chunk_id,
            status=SyncAttemptStatus.FAILED,
            claimed=True,
            sync_status=failed_state.sync_status,
            target_projection_hash=claimed_state.projection_hash,
            computed_projection_hash=computed_projection_hash,
            error_code=error_code,
            error_message=error_message,
            run_id=pipeline_run.run_id,
        )
