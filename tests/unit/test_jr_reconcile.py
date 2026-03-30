from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from ibase.domain import PipelineRunStage, PipelineRunStatus, SyncStatus
from ibase.jr import ProjectionTargetRefreshService, SyncChunkTaskMessage, SyncReconcileService
from ibase.pg import InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe

from test_jr_sync_service import _build_sync_service, _seed_repository


class StaticPointInspector:
    def __init__(self, *, exists: bool):
        self.exists = exists
        self.calls: list[tuple[str, str]] = []

    def point_exists(self, *, collection_name: str, point_id: str) -> bool:
        self.calls.append((collection_name, point_id))
        return self.exists


def test_reconcile_creates_missing_sync_state_from_recent_chunk_truth():
    repository = _seed_repository()
    repository.sync_states.pop("chunk-001")
    service = SyncReconcileService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        point_inspector=None,
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    summary = service.reconcile_recent_sync_state(
        recent_window_minutes=60,
        point_audit_window_hours=24,
        limit=10,
    )

    state = repository.get_sync_state("chunk-001")
    assert summary.created_missing_state_count == 1
    assert state.sync_status == SyncStatus.PENDING
    assert summary.point_check_skipped is True


def test_reconcile_marks_recent_target_drift_as_stale():
    repository = _seed_repository()
    sync_service, _writer = _build_sync_service(repository)
    sync_service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))
    stored_chunk = repository.get_stored_chunk("chunk-001")
    repository.upsert_chunk(
        replace(
            stored_chunk.record,
            chunk_version="v2",
            text="正文更新",
            content_hash="chunk-hash-v2",
        ),
        stored_chunk.citation_anchor,
    )
    service = SyncReconcileService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        point_inspector=StaticPointInspector(exists=True),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    summary = service.reconcile_recent_sync_state(
        recent_window_minutes=60,
        point_audit_window_hours=24,
        limit=10,
    )

    state = repository.get_sync_state("chunk-001")
    assert summary.refreshed_target_count == 1
    assert state.sync_status == SyncStatus.STALE
    assert state.projection_hash != state.synced_projection_hash


def test_reconcile_does_not_override_in_flight_syncing_state():
    repository = _seed_repository()
    repository.upsert_sync_state(
        replace(
            repository.get_sync_state("chunk-001"),
            sync_status=SyncStatus.SYNCING,
            lock_version=1,
            syncing_started_at=datetime(2026, 3, 29, 11, 55, tzinfo=timezone.utc),
        )
    )
    stored_chunk = repository.get_stored_chunk("chunk-001")
    repository.upsert_chunk(
        replace(
            stored_chunk.record,
            chunk_version="v2",
            text="正文更新",
            content_hash="chunk-hash-v2",
        ),
        stored_chunk.citation_anchor,
    )
    service = SyncReconcileService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        point_inspector=StaticPointInspector(exists=True),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    summary = service.reconcile_recent_sync_state(
        recent_window_minutes=60,
        point_audit_window_hours=24,
        limit=10,
    )

    state = repository.get_sync_state("chunk-001")
    assert summary.refreshed_target_count == 0
    assert state.sync_status == SyncStatus.SYNCING
    assert state.syncing_started_at == datetime(2026, 3, 29, 11, 55, tzinfo=timezone.utc)


def test_reconcile_marks_recent_synced_point_missing_as_failed():
    repository = _seed_repository()
    sync_service, _writer = _build_sync_service(repository)
    sync_service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))
    service = SyncReconcileService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        point_inspector=StaticPointInspector(exists=False),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    summary = service.reconcile_recent_sync_state(
        recent_window_minutes=60,
        point_audit_window_hours=24,
        limit=10,
    )

    state = repository.get_sync_state("chunk-001")
    assert summary.marked_projection_missing_count == 1
    assert state.sync_status == SyncStatus.FAILED
    assert state.last_error_code == "projection_missing"


def test_projection_refresh_service_marks_rebuild_targets_and_audits_attempt():
    repository = _seed_repository()
    sync_service, _writer = _build_sync_service(repository)
    sync_service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))
    service = ProjectionTargetRefreshService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v2", sparse_model="sparse-v1"),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
        run_id_factory=lambda: "run-rebuild-001",
    )

    summary = service.refresh_chunk_targets(
        ("chunk-001",),
        stage=PipelineRunStage.REBUILD,
    )

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run("run-rebuild-001")
    assert summary.updated_count == 1
    assert state.sync_status == SyncStatus.STALE
    assert run.stage == PipelineRunStage.REBUILD
    assert run.status == PipelineRunStatus.SUCCEEDED
