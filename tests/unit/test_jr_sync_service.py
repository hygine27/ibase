from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import replace

from ibase.contracts import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkPushRequest,
    ChunkRecord,
    DocumentRecord,
    EntityRecord,
    EntityRelationRecord,
    RequestMetadata,
)
from ibase.domain import PipelineRunStatus, build_evidence_identity
from ibase.domain.sync_state import SyncStatus
from ibase.gw import GatewayIngestService, InMemorySyncTaskQueue
from ibase.jr import (
    JobRunnerSyncService,
    PROJECTION_HASH_MISMATCH_ERROR_CODE,
    PROJECTION_WRITE_FAILED_ERROR_CODE,
    SyncAttemptStatus,
    SyncChunkTaskMessage,
)
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe


class InMemoryProjectionWriter:
    def __init__(self, *, error: Exception | None = None):
        self.error = error
        self.projections = []

    def upsert_chunk_projection(self, projection) -> None:
        if self.error is not None:
            raise self.error
        self.projections.append(projection)


def _build_request() -> ChunkPushRequest:
    document = DocumentRecord(
        doc_id="doc-001",
        source_type="onepage_stock",
        source_family="onepage",
        source_path="library/onepage-stock/doc-001.md",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
        content_hash="doc-hash",
        ingest_status="chunk_ready",
    )
    artifact = ArtifactRecord(
        artifact_id="artifact-001",
        doc_id=document.doc_id,
        artifact_type="markdown",
        artifact_role="primary_text",
        format="md",
        path=document.source_path,
        content_hash="artifact-hash",
        status="available",
        is_primary=True,
    )
    extraction = ArtifactExtractionRecord(
        extraction_id="extract-001",
        doc_id=document.doc_id,
        artifact_id=artifact.artifact_id,
        extraction_version="ext-v1",
        extractor_name="unit-extractor",
        extractor_config_hash="cfg-001",
        manifest_path="runtime/source/extract-001.jsonl",
        manifest_format="jsonl",
        manifest_hash="manifest-hash",
        unit_count=4,
        status="available",
    )
    chunk = ChunkRecord(
        chunk_id="chunk-001",
        doc_id=document.doc_id,
        artifact_id=artifact.artifact_id,
        extraction_id=extraction.extraction_id,
        chunk_type="section",
        chunk_version="v1",
        extraction_version=extraction.extraction_version,
        source_type=document.source_type,
        title="收入增长",
        section_path=("经营情况", "收入"),
        text="正文",
        content_hash="chunk-hash",
        order_index=0,
        unit_start_ordinal=0,
        unit_end_ordinal=1,
    )
    entity = EntityRecord(
        entity_id="entity-001",
        entity_type="company",
        canonical_name="示例公司",
        aliases=("示例股份",),
        external_keys={"symbol": "600000.SH"},
    )
    relation = EntityRelationRecord(
        relation_id="rel-001",
        entity_id=entity.entity_id,
        subject_kind="chunk",
        chunk_id=chunk.chunk_id,
        relation_type="about",
        sources=("producer-a",),
    )
    return ChunkPushRequest(
        document=document,
        artifact=artifact,
        artifact_extraction=extraction,
        chunk=chunk,
        entities=(entity,),
        entity_relations=(relation,),
        request_metadata=RequestMetadata(
            producer="unit-test",
            request_ts=datetime(2026, 3, 29, tzinfo=timezone.utc),
            chunking_version="chunking-v1",
            producer_request_id="req-001",
        ),
    )


def _seed_repository() -> InMemoryIngestRepository:
    repository = InMemoryIngestRepository()
    gateway_service = GatewayIngestService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=InMemorySyncTaskQueue(),
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )
    gateway_service.ingest_chunk(_build_request())
    return repository


def _build_sync_service(
    repository: InMemoryIngestRepository,
    *,
    writer: InMemoryProjectionWriter | None = None,
    recipe: ProjectionRecipe | None = None,
) -> tuple[JobRunnerSyncService, InMemoryProjectionWriter]:
    writer = writer or InMemoryProjectionWriter()
    recipe = recipe or ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1")
    return (
        JobRunnerSyncService(
            unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
            projection_writer=writer,
            projection_recipe=recipe,
            clock=lambda: datetime(2026, 3, 29, 12, 5, tzinfo=timezone.utc),
        ),
        writer,
    )


def test_sync_chunk_claims_enqueued_state_writes_projection_and_marks_synced():
    repository = _seed_repository()
    service, writer = _build_sync_service(repository)

    result = service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run(result.run_id)
    assert result.status == SyncAttemptStatus.SYNCED
    assert state.sync_status == SyncStatus.SYNCED
    assert state.lock_version == 1
    assert state.synced_projection_hash == state.projection_hash
    assert state.retry_count == 0
    assert writer.projections[0].point_id == build_evidence_identity("chunk-001").point_id
    assert run.status == PipelineRunStatus.SUCCEEDED
    assert run.output_version == state.projection_hash


def test_sync_chunk_marks_projection_hash_mismatch_as_terminal_failure():
    repository = _seed_repository()
    service, writer = _build_sync_service(
        repository,
        recipe=ProjectionRecipe(dense_model="dense-v2", sparse_model="sparse-v1"),
    )

    result = service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run(result.run_id)
    assert result.status == SyncAttemptStatus.FAILED
    assert result.error_code == PROJECTION_HASH_MISMATCH_ERROR_CODE
    assert state.sync_status == SyncStatus.FAILED
    assert state.last_error_code == PROJECTION_HASH_MISMATCH_ERROR_CODE
    assert state.retry_count == 1
    assert writer.projections == []
    assert run.status == PipelineRunStatus.FAILED
    assert run.error_code == PROJECTION_HASH_MISMATCH_ERROR_CODE


def test_sync_chunk_marks_failed_when_projection_writer_raises():
    repository = _seed_repository()
    service, _writer = _build_sync_service(
        repository,
        writer=InMemoryProjectionWriter(error=RuntimeError("qdrant down")),
    )

    result = service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))

    state = repository.get_sync_state("chunk-001")
    run = repository.get_pipeline_run(result.run_id)
    assert result.status == SyncAttemptStatus.FAILED
    assert result.error_code == PROJECTION_WRITE_FAILED_ERROR_CODE
    assert state.sync_status == SyncStatus.FAILED
    assert state.last_error_message == "qdrant down"
    assert state.retry_count == 1
    assert run.status == PipelineRunStatus.FAILED
    assert run.error_code == PROJECTION_WRITE_FAILED_ERROR_CODE


def test_sync_chunk_skips_unclaimable_synced_state():
    repository = _seed_repository()
    repository.upsert_sync_state(
        replace(
            repository.get_sync_state("chunk-001"),
            sync_status=SyncStatus.SYNCED,
        )
    )
    service, writer = _build_sync_service(repository)

    result = service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))

    assert result.status == SyncAttemptStatus.SKIPPED
    assert result.error_code == "sync_state_not_claimable"
    assert writer.projections == []


def test_sync_chunk_retries_claim_when_state_moves_from_pending_to_enqueued():
    class PendingToEnqueuedRepository(InMemoryIngestRepository):
        def __init__(self) -> None:
            super().__init__()
            self.pending_flip_done = False

        def get_sync_state(self, chunk_id: str):  # type: ignore[override]
            current = super().get_sync_state(chunk_id)
            if (
                not self.pending_flip_done
                and current is not None
                and current.sync_status == SyncStatus.PENDING
            ):
                self.pending_flip_done = True
                self.sync_states[chunk_id] = replace(
                    current,
                    sync_status=SyncStatus.ENQUEUED,
                )
                return current
            return current

    repository = PendingToEnqueuedRepository()
    gateway_service = GatewayIngestService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=InMemorySyncTaskQueue(),
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )
    gateway_service.ingest_chunk(_build_request())
    repository.upsert_sync_state(
        replace(
            repository.get_sync_state("chunk-001"),
            sync_status=SyncStatus.PENDING,
            lock_version=0,
            last_enqueued_at=None,
        )
    )
    service, writer = _build_sync_service(repository)

    result = service.sync_chunk(SyncChunkTaskMessage(chunk_id="chunk-001"))

    state = repository.get_sync_state("chunk-001")
    assert result.status == SyncAttemptStatus.SYNCED
    assert state.sync_status == SyncStatus.SYNCED
    assert state.lock_version == 1
    assert repository.pending_flip_done is True
    assert writer.projections[0].point_id == build_evidence_identity("chunk-001").point_id
