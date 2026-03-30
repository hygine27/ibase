from __future__ import annotations

from datetime import datetime, timezone

from apps.service.ibase_gateway.runtime import build_gateway_runtime
from ibase.domain import SyncStatus
from ibase.gw import InMemorySyncTaskQueue, encode_chunk_push_request
from ibase.jr import JobRunnerSyncService, SyncChunkTaskMessage
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe
from ibase.shared import load_gateway_settings
from ibase.up import build_markdown_push_requests


class InMemoryProjectionWriter:
    def __init__(self):
        self.projections = []

    def upsert_chunk_projection(self, projection) -> None:
        self.projections.append(projection)


def test_markdown_source_to_gateway_to_job_runner_write_flow(tmp_path):
    source_root = tmp_path / "library"
    source_root.mkdir()
    file_path = source_root / "onepage-stock-demo.md"
    file_path.write_text("# 总览\n正文一\n## 风险\n正文二\n", encoding="utf-8")
    requests = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )
    repository = InMemoryIngestRepository()
    queue = InMemorySyncTaskQueue()
    recipe = ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1")
    gateway_runtime = build_gateway_runtime(
        load_gateway_settings(),
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=queue,
        projection_recipe=recipe,
    )

    for request in requests:
        response = gateway_runtime.handle_ingest_payload(encode_chunk_push_request(request))
        assert response["sync_status"] == "enqueued"

    writer = InMemoryProjectionWriter()
    job_runner = JobRunnerSyncService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_writer=writer,
        projection_recipe=recipe,
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    for task in queue.tasks:
        job_runner.sync_chunk(SyncChunkTaskMessage(chunk_id=task.chunk_id))

    assert len(writer.projections) == len(requests)
    assert all(
        repository.get_sync_state(request.chunk.chunk_id).sync_status == SyncStatus.SYNCED
        for request in requests
    )
