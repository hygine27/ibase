"""Reconciliation and batch projection-target refresh services."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Callable, Protocol
from uuid import uuid4

from ibase.domain import (
    PipelineRunStage,
    PipelineTriggerSource,
    SyncStateRecord,
    SyncStatus,
)
from ibase.qd import ProjectionRecipe, aggregate_chunk_entity_projection, build_chunk_projection
from ibase.shared import utc_now

from .audit import build_failed_pipeline_run, build_running_pipeline_run, build_succeeded_pipeline_run
from .claim import (
    CHUNK_MISSING_ERROR_CODE,
    DOCUMENT_MISSING_ERROR_CODE,
    PROJECTION_MISSING_ERROR_CODE,
)
from .repositories import SyncUnitOfWork


def _default_run_id() -> str:
    return f"run-{uuid4().hex}"


class PointInspector(Protocol):
    """Abstraction used by reconciliation to verify point existence."""

    def point_exists(self, *, collection_name: str, point_id: str) -> bool: ...


@dataclass(frozen=True)
class ReconcileSummary:
    created_missing_state_count: int = 0
    refreshed_target_count: int = 0
    marked_projection_missing_count: int = 0
    skipped_truth_missing_count: int = 0
    point_check_skipped: bool = False


@dataclass(frozen=True)
class ProjectionRefreshSummary:
    updated_count: int = 0
    noop_count: int = 0
    failed_count: int = 0


def _build_refreshed_sync_state(
    current_state: SyncStateRecord,
    *,
    projection_hash: str,
    collection_name: str,
    point_id: str,
    chunk_version: str | None = None,
) -> SyncStateRecord | None:
    target_changed = (
        current_state.projection_hash != projection_hash
        or current_state.collection_name != collection_name
        or current_state.point_id != point_id
    )
    version_changed = (
        chunk_version is not None
        and current_state.synced_chunk_version is not None
        and current_state.synced_chunk_version != chunk_version
    )
    if not target_changed and not version_changed:
        return None
    next_status = SyncStatus.STALE if current_state.synced_projection_hash else SyncStatus.PENDING
    updated = replace(
        current_state,
        collection_name=collection_name,
        point_id=point_id,
        projection_hash=projection_hash,
        sync_status=next_status,
        syncing_started_at=None,
        last_error_code=None,
        last_error_message=None,
    )
    if updated == current_state:
        return None
    return updated


def _build_projection_missing_sync_state(
    current_state: SyncStateRecord,
    *,
    error_message: str,
) -> SyncStateRecord:
    return replace(
        current_state,
        sync_status=SyncStatus.FAILED,
        retry_count=current_state.retry_count + 1,
        syncing_started_at=None,
        last_error_code=PROJECTION_MISSING_ERROR_CODE,
        last_error_message=error_message,
    )


@dataclass
class SyncReconcileService:
    """Repair PG-side sync metadata and verify recent Qdrant point existence."""

    unit_of_work_factory: Callable[[], SyncUnitOfWork]
    projection_recipe: ProjectionRecipe
    point_inspector: PointInspector | None = None
    clock: Callable[[], object] = utc_now

    def reconcile_recent_sync_state(
        self,
        *,
        recent_window_minutes: int,
        point_audit_window_hours: int,
        limit: int,
    ) -> ReconcileSummary:
        updated_since = self.clock() - timedelta(minutes=recent_window_minutes)
        with self.unit_of_work_factory() as unit_of_work:
            recent_chunk_ids = unit_of_work.repository.list_recent_chunk_ids(
                updated_since=updated_since,
                limit=limit,
            )
            recent_state_ids = unit_of_work.repository.list_recent_sync_state_ids(
                updated_since=updated_since,
                limit=limit,
            )

        candidate_ids = tuple(dict.fromkeys((*recent_chunk_ids, *recent_state_ids)))
        summary = ReconcileSummary()
        for chunk_id in candidate_ids:
            outcome = self._reconcile_pg_state(chunk_id)
            if outcome == "created_missing_state":
                summary = replace(
                    summary,
                    created_missing_state_count=summary.created_missing_state_count + 1,
                )
            elif outcome == "refreshed_target":
                summary = replace(
                    summary,
                    refreshed_target_count=summary.refreshed_target_count + 1,
                )
            elif outcome == "skipped_truth_missing":
                summary = replace(
                    summary,
                    skipped_truth_missing_count=summary.skipped_truth_missing_count + 1,
                )

        if self.point_inspector is None:
            return replace(summary, point_check_skipped=True)

        point_check_since = self.clock() - timedelta(hours=point_audit_window_hours)
        with self.unit_of_work_factory() as unit_of_work:
            recent_synced_ids = unit_of_work.repository.list_recently_synced_chunk_ids(
                synced_since=point_check_since,
                limit=limit,
            )

        try:
            for chunk_id in recent_synced_ids:
                if self._mark_projection_missing_if_needed(chunk_id):
                    summary = replace(
                        summary,
                        marked_projection_missing_count=(
                            summary.marked_projection_missing_count + 1
                        ),
                    )
        except Exception:
            return replace(summary, point_check_skipped=True)

        return summary

    def _reconcile_pg_state(self, chunk_id: str) -> str:
        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository
            stored_chunk = repository.get_stored_chunk(chunk_id)
            if stored_chunk is None:
                return "skipped_truth_missing"
            document = repository.get_document(stored_chunk.record.doc_id)
            if document is None:
                return "skipped_truth_missing"

            relations = repository.list_chunk_entity_relations(chunk_id)
            entities_by_id = {
                relation.entity_id: entity
                for relation in relations
                if (entity := repository.get_entity(relation.entity_id)) is not None
            }
            projection = build_chunk_projection(
                document,
                stored_chunk.record,
                aggregate_chunk_entity_projection(chunk_id, entities_by_id, relations),
                self.projection_recipe,
            )
            current_state = repository.get_sync_state(chunk_id)
            if current_state is None:
                repository.upsert_sync_state(
                    SyncStateRecord(
                        chunk_id=chunk_id,
                        collection_name=projection.collection_name,
                        point_id=projection.point_id,
                        projection_hash=projection.projection_hash,
                        sync_status=SyncStatus.PENDING,
                    )
                )
                unit_of_work.commit()
                return "created_missing_state"
            if current_state.sync_status == SyncStatus.SYNCING:
                # High-frequency reconciliation must not steal ownership from an in-flight worker.
                return "noop"

            target_state = _build_refreshed_sync_state(
                current_state,
                projection_hash=projection.projection_hash,
                collection_name=projection.collection_name,
                point_id=projection.point_id,
                chunk_version=stored_chunk.record.chunk_version,
            )
            if target_state is None:
                return "noop"

            updated = repository.put_sync_state_if_version(
                target_state,
                expected_lock_version=current_state.lock_version,
                expected_status=current_state.sync_status,
            )
            if updated:
                unit_of_work.commit()
                return "refreshed_target"
            return "conflict"

    def _mark_projection_missing_if_needed(self, chunk_id: str) -> bool:
        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository
            current_state = repository.get_sync_state(chunk_id)
            if current_state is None or current_state.sync_status != SyncStatus.SYNCED:
                return False
            if self.point_inspector is None:
                return False
            exists = self.point_inspector.point_exists(
                collection_name=current_state.collection_name,
                point_id=current_state.point_id,
            )
            if exists:
                return False
            failed_state = _build_projection_missing_sync_state(
                current_state,
                error_message="Qdrant point is missing for a row marked synced in PostgreSQL",
            )
            updated = repository.put_sync_state_if_version(
                failed_state,
                expected_lock_version=current_state.lock_version,
                expected_status=SyncStatus.SYNCED,
            )
            if updated:
                unit_of_work.commit()
            return updated


@dataclass
class ProjectionTargetRefreshService:
    """Recompute projection targets for rebuild / re-embedding batches."""

    unit_of_work_factory: Callable[[], SyncUnitOfWork]
    projection_recipe: ProjectionRecipe
    clock: Callable[[], object] = utc_now
    run_id_factory: Callable[[], str] = _default_run_id

    def refresh_chunk_targets(
        self,
        chunk_ids: tuple[str, ...],
        *,
        stage: PipelineRunStage,
        trigger_source: PipelineTriggerSource | str = PipelineTriggerSource.MANUAL_BATCH,
    ) -> ProjectionRefreshSummary:
        summary = ProjectionRefreshSummary()
        for chunk_id in chunk_ids:
            outcome = self._refresh_one_chunk(
                chunk_id,
                stage=stage,
                trigger_source=trigger_source,
            )
            if outcome == "updated":
                summary = replace(summary, updated_count=summary.updated_count + 1)
            elif outcome == "noop":
                summary = replace(summary, noop_count=summary.noop_count + 1)
            else:
                summary = replace(summary, failed_count=summary.failed_count + 1)
        return summary

    def _refresh_one_chunk(
        self,
        chunk_id: str,
        *,
        stage: PipelineRunStage,
        trigger_source: PipelineTriggerSource | str,
    ) -> str:
        started_at = self.clock()
        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository
            current_state = repository.get_sync_state(chunk_id)
            running_run = build_running_pipeline_run(
                run_id=self.run_id_factory(),
                stage=stage,
                trigger_source=trigger_source,
                started_at=started_at,
                chunk_id=chunk_id,
                input_version=None if current_state is None else current_state.projection_hash,
                job_payload={"chunk_id": chunk_id},
            )
            repository.upsert_pipeline_run(running_run)
            stored_chunk = repository.get_stored_chunk(chunk_id)
            if stored_chunk is None:
                repository.upsert_pipeline_run(
                    build_failed_pipeline_run(
                        running_run,
                        finished_at=started_at,
                        error_code=CHUNK_MISSING_ERROR_CODE,
                        error_message="truth chunk is missing from PostgreSQL",
                    )
                )
                unit_of_work.commit()
                return "failed"
            document = repository.get_document(stored_chunk.record.doc_id)
            if document is None:
                repository.upsert_pipeline_run(
                    build_failed_pipeline_run(
                        running_run,
                        finished_at=started_at,
                        error_code=DOCUMENT_MISSING_ERROR_CODE,
                        error_message="truth document is missing from PostgreSQL",
                    )
                )
                unit_of_work.commit()
                return "failed"

            relations = repository.list_chunk_entity_relations(chunk_id)
            entities_by_id = {
                relation.entity_id: entity
                for relation in relations
                if (entity := repository.get_entity(relation.entity_id)) is not None
            }
            projection = build_chunk_projection(
                document,
                stored_chunk.record,
                aggregate_chunk_entity_projection(chunk_id, entities_by_id, relations),
                self.projection_recipe,
            )
            if current_state is None:
                repository.upsert_sync_state(
                    SyncStateRecord(
                        chunk_id=chunk_id,
                        collection_name=projection.collection_name,
                        point_id=projection.point_id,
                        projection_hash=projection.projection_hash,
                        sync_status=SyncStatus.PENDING,
                    )
                )
                repository.upsert_pipeline_run(
                    build_succeeded_pipeline_run(
                        running_run,
                        finished_at=started_at,
                        output_version=projection.projection_hash,
                    )
                )
                unit_of_work.commit()
                return "updated"

            target_state = _build_refreshed_sync_state(
                current_state,
                projection_hash=projection.projection_hash,
                collection_name=projection.collection_name,
                point_id=projection.point_id,
            )
            if target_state is None:
                repository.upsert_pipeline_run(
                    build_succeeded_pipeline_run(
                        running_run,
                        finished_at=started_at,
                        output_version=current_state.projection_hash,
                    )
                )
                unit_of_work.commit()
                return "noop"

            updated = repository.put_sync_state_if_version(
                target_state,
                expected_lock_version=current_state.lock_version,
                expected_status=current_state.sync_status,
            )
            repository.upsert_pipeline_run(
                build_succeeded_pipeline_run(
                    running_run,
                    finished_at=started_at,
                    output_version=projection.projection_hash,
                )
                if updated
                else build_failed_pipeline_run(
                    running_run,
                    finished_at=started_at,
                    error_code="refresh_conflict",
                    error_message="sync state changed before projection target refresh could commit",
                )
            )
            unit_of_work.commit()
            return "updated" if updated else "failed"
