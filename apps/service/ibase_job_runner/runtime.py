"""Service-side runtime wiring for the job runner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from ibase.jr import (
    JobRunnerSyncService,
    ProjectionWriter,
    SyncChunkTaskMessage,
    SyncUnitOfWork,
    decode_sync_chunk_task_message,
    encode_sync_attempt_result,
)
from ibase.qd import ProjectionRecipe
from ibase.shared import JobRunnerAppSettings


@dataclass
class JobRunnerRuntime:
    """Thin app-layer runtime wrapper around the sync service."""

    settings: JobRunnerAppSettings
    sync_service: JobRunnerSyncService

    def handle_sync_message(self, message: SyncChunkTaskMessage) -> dict[str, Any]:
        return encode_sync_attempt_result(self.sync_service.sync_chunk(message))

    def handle_sync_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.handle_sync_message(decode_sync_chunk_task_message(payload))


def build_job_runner_runtime(
    settings: JobRunnerAppSettings,
    *,
    unit_of_work_factory: Callable[[], SyncUnitOfWork],
    projection_writer: ProjectionWriter,
    projection_recipe: ProjectionRecipe,
) -> JobRunnerRuntime:
    """Build a job-runner runtime with injectable dependencies."""

    return JobRunnerRuntime(
        settings=settings,
        sync_service=JobRunnerSyncService(
            unit_of_work_factory=unit_of_work_factory,
            projection_writer=projection_writer,
            projection_recipe=projection_recipe,
        ),
    )
