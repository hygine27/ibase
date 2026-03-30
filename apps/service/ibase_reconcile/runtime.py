"""Service-side runtime wiring for reconcile and recovery batches."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ibase.domain import PipelineRunStage
from ibase.jr import (
    PointInspector,
    ProjectionRefreshSummary,
    ProjectionTargetRefreshService,
    ReconcileSummary,
    SyncReconcileService,
    SyncUnitOfWork,
    TimeoutReclaimSummary,
    TimeoutReclaimerService,
)
from ibase.qd import ProjectionRecipe
from ibase.shared import ReconcileAppSettings


@dataclass
class ReconcileRuntime:
    """Thin app-layer wrapper around recovery and reconciliation services."""

    settings: ReconcileAppSettings
    reclaimer: TimeoutReclaimerService
    reconcile_service: SyncReconcileService
    refresh_service: ProjectionTargetRefreshService

    def reclaim_timeouts(self) -> TimeoutReclaimSummary:
        return self.reclaimer.reclaim_timed_out_syncs(
            timeout_seconds=self.settings.sync_timeout_seconds,
            limit=self.settings.batch_size,
        )

    def reconcile_recent_sync_state(self) -> ReconcileSummary:
        return self.reconcile_service.reconcile_recent_sync_state(
            recent_window_minutes=self.settings.reconcile_recent_window_minutes,
            point_audit_window_hours=self.settings.point_audit_window_hours,
            limit=self.settings.batch_size,
        )

    def rebuild_chunk_targets(self, chunk_ids: tuple[str, ...]) -> ProjectionRefreshSummary:
        return self.refresh_service.refresh_chunk_targets(
            chunk_ids,
            stage=PipelineRunStage.REBUILD,
        )

    def reembed_chunk_targets(self, chunk_ids: tuple[str, ...]) -> ProjectionRefreshSummary:
        return self.refresh_service.refresh_chunk_targets(
            chunk_ids,
            stage=PipelineRunStage.REEMBED,
        )

    def run_recovery_cycle(self) -> dict[str, object]:
        timeout_summary = self.reclaim_timeouts()
        reconcile_summary = self.reconcile_recent_sync_state()
        return {
            "reclaimed_count": timeout_summary.reclaimed_count,
            "reclaim_skipped_count": timeout_summary.skipped_count,
            "reclaim_run_missing_count": timeout_summary.run_missing_count,
            "created_missing_state_count": reconcile_summary.created_missing_state_count,
            "refreshed_target_count": reconcile_summary.refreshed_target_count,
            "marked_projection_missing_count": (
                reconcile_summary.marked_projection_missing_count
            ),
            "skipped_truth_missing_count": reconcile_summary.skipped_truth_missing_count,
            "point_check_skipped": reconcile_summary.point_check_skipped,
        }


def build_reconcile_runtime(
    settings: ReconcileAppSettings,
    *,
    unit_of_work_factory: Callable[[], SyncUnitOfWork],
    projection_recipe: ProjectionRecipe,
    point_inspector: PointInspector | None,
) -> ReconcileRuntime:
    """Build a reconcile runtime with injectable dependencies."""

    return ReconcileRuntime(
        settings=settings,
        reclaimer=TimeoutReclaimerService(unit_of_work_factory=unit_of_work_factory),
        reconcile_service=SyncReconcileService(
            unit_of_work_factory=unit_of_work_factory,
            projection_recipe=projection_recipe,
            point_inspector=point_inspector,
        ),
        refresh_service=ProjectionTargetRefreshService(
            unit_of_work_factory=unit_of_work_factory,
            projection_recipe=projection_recipe,
        ),
    )
