from __future__ import annotations

from datetime import datetime, timezone

from apps.service.ibase_reconcile.runtime import build_reconcile_runtime
from ibase.jr import SyncChunkTaskMessage
from ibase.pg import InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe
from ibase.shared import load_reconcile_settings

from test_jr_sync_service import _build_sync_service, _seed_repository


class StaticPointInspector:
    def point_exists(self, *, collection_name: str, point_id: str) -> bool:
        return True


def test_reconcile_runtime_runs_recovery_cycle_and_batch_refresh():
    repository = _seed_repository()
    sync_service, _writer = _build_sync_service(repository)
    sync_service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))
    settings = load_reconcile_settings()
    runtime = build_reconcile_runtime(
        settings,
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        point_inspector=StaticPointInspector(),
    )

    summary = runtime.run_recovery_cycle()
    refresh = runtime.rebuild_chunk_targets(("chunk-001",))

    assert summary["reclaimed_count"] == 0
    assert "point_check_skipped" in summary
    assert refresh.updated_count in (0, 1)
