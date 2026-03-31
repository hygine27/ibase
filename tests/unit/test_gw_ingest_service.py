from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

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
from ibase.domain.sync_state import SyncStateRecord, SyncStatus, build_evidence_identity
from ibase.gw import GatewayIngestService, InMemorySyncTaskQueue, IngestConflictError
from ibase.jr import build_claimed_sync_state
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe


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


def _build_service(
    repository: InMemoryIngestRepository | None = None,
    queue: InMemorySyncTaskQueue | None = None,
) -> tuple[GatewayIngestService, InMemoryIngestRepository, InMemorySyncTaskQueue]:
    repository = repository or InMemoryIngestRepository()
    queue = queue or InMemorySyncTaskQueue()
    service = GatewayIngestService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=queue,
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )
    return service, repository, queue


def test_ingest_chunk_writes_truth_before_enqueueing_projection_task():
    service, repository, queue = _build_service()

    result = service.ingest_chunk(_build_request())

    stored_chunk = repository.get_stored_chunk("chunk-001")
    assert stored_chunk is not None
    assert stored_chunk.citation_anchor["doc_id"] == "doc-001"
    assert stored_chunk.citation_anchor["artifact_id"] == "artifact-001"
    assert repository.get_sync_state("chunk-001") is not None
    assert queue.tasks[0].chunk_id == "chunk-001"
    assert result.enqueued is True
    assert result.sync_status == SyncStatus.ENQUEUED


def test_ingest_chunk_preserves_synced_state_on_noop_replay():
    repository = InMemoryIngestRepository()
    request = _build_request()
    repository.upsert_document(request.document)
    repository.upsert_artifact(request.artifact)
    repository.upsert_artifact_extraction(request.artifact_extraction)
    repository.upsert_chunk(
        request.chunk,
        {
            "doc_id": request.chunk.doc_id,
            "artifact_id": request.chunk.artifact_id,
            "extraction_id": request.chunk.extraction_id,
            "unit_start_ordinal": request.chunk.unit_start_ordinal,
            "unit_end_ordinal": request.chunk.unit_end_ordinal,
        },
    )
    repository.upsert_entity(request.entities[0])
    repository.upsert_entity_relation(request.entity_relations[0])
    service, repository, queue = _build_service(repository=repository)
    initial = service.ingest_chunk(request)
    repository.upsert_sync_state(
        SyncStateRecord(
            chunk_id=request.chunk.chunk_id,
            collection_name=service.projection_recipe.collection_name,
            point_id=build_evidence_identity(request.chunk.chunk_id).point_id,
            projection_hash=initial.projection_hash,
            sync_status=SyncStatus.SYNCED,
            synced_projection_hash=initial.projection_hash,
            synced_chunk_version=request.chunk.chunk_version,
            synced_dense_model=service.projection_recipe.dense_model,
            synced_sparse_model=service.projection_recipe.sparse_model,
        )
    )
    queue.tasks.clear()

    result = service.ingest_chunk(request)

    assert result.replayed is True
    assert result.enqueued is False
    assert repository.get_sync_state(request.chunk.chunk_id).sync_status == SyncStatus.SYNCED
    assert queue.tasks == []


def test_ingest_chunk_marks_synced_projection_stale_on_effective_update():
    service, repository, queue = _build_service()
    first = service.ingest_chunk(_build_request())
    repository.upsert_sync_state(
        SyncStateRecord(
            chunk_id="chunk-001",
            collection_name=service.projection_recipe.collection_name,
            point_id=build_evidence_identity("chunk-001").point_id,
            projection_hash=first.projection_hash,
            sync_status=SyncStatus.SYNCED,
            synced_projection_hash=first.projection_hash,
            synced_chunk_version="v1",
            synced_dense_model=service.projection_recipe.dense_model,
            synced_sparse_model=service.projection_recipe.sparse_model,
        )
    )
    queue.tasks.clear()
    changed_chunk = replace(
        _build_request().chunk,
        chunk_version="v2",
        text="更新后的正文",
    )
    updated_request = ChunkPushRequest(
        document=_build_request().document,
        artifact=_build_request().artifact,
        artifact_extraction=_build_request().artifact_extraction,
        chunk=changed_chunk,
        entities=_build_request().entities,
        entity_relations=_build_request().entity_relations,
        request_metadata=_build_request().request_metadata,
    )

    result = service.ingest_chunk(updated_request)

    assert result.updated is True
    assert result.enqueued is True
    assert repository.get_sync_state("chunk-001").sync_status == SyncStatus.ENQUEUED
    assert queue.tasks[0].chunk_id == "chunk-001"


def test_ingest_chunk_does_not_clobber_worker_claim_when_enqueue_races_with_sync_start():
    repository = InMemoryIngestRepository()

    class FastClaimQueue(InMemorySyncTaskQueue):
        def enqueue(self, task):  # type: ignore[override]
            super().enqueue(task)
            current_state = repository.get_sync_state(task.chunk_id)
            assert current_state is not None
            claimed_state = build_claimed_sync_state(
                current_state,
                claimed_at=datetime(2026, 3, 29, 12, 0, 1, tzinfo=timezone.utc),
            )
            assert claimed_state is not None
            updated = repository.put_sync_state_if_version(
                claimed_state,
                expected_lock_version=current_state.lock_version,
                expected_status=current_state.sync_status,
            )
            assert updated is True

    service, repository, queue = _build_service(
        repository=repository,
        queue=FastClaimQueue(),
    )

    result = service.ingest_chunk(_build_request())

    state = repository.get_sync_state("chunk-001")
    assert state is not None
    assert state.sync_status == SyncStatus.SYNCING
    assert state.lock_version == 1
    assert state.last_enqueued_at == datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc)
    assert result.enqueued is True
    assert result.sync_status == SyncStatus.SYNCING
    assert queue.tasks[0].chunk_id == "chunk-001"


def test_ingest_chunk_merges_entity_aliases_without_overwriting_identity():
    service, repository, _queue = _build_service()
    first = _build_request()
    service.ingest_chunk(first)
    second = ChunkPushRequest(
        document=first.document,
        artifact=first.artifact,
        artifact_extraction=first.artifact_extraction,
        chunk=replace(first.chunk, chunk_version="v2", text="正文 2"),
        entities=(
            replace(
                first.entities[0],
                aliases=("示例股份", "样例公司"),
            ),
        ),
        entity_relations=first.entity_relations,
        request_metadata=first.request_metadata,
    )

    service.ingest_chunk(second)

    stored = repository.get_entity("entity-001")
    assert stored.aliases == ("样例公司", "示例股份")


def test_ingest_chunk_rejects_entity_identity_drift():
    service, _repository, _queue = _build_service()
    service.ingest_chunk(_build_request())
    drifted = ChunkPushRequest(
        document=_build_request().document,
        artifact=_build_request().artifact,
        artifact_extraction=_build_request().artifact_extraction,
        chunk=replace(_build_request().chunk, chunk_version="v2", text="正文 2"),
        entities=(
            replace(
                _build_request().entities[0],
                canonical_name="另一个名字",
            ),
        ),
        entity_relations=_build_request().entity_relations,
        request_metadata=_build_request().request_metadata,
    )

    with pytest.raises(IngestConflictError):
        service.ingest_chunk(drifted)


def test_ingest_chunk_does_not_enqueue_when_transaction_commit_fails():
    repository = InMemoryIngestRepository()
    queue = InMemorySyncTaskQueue()

    class BrokenUnitOfWork(InMemoryIngestUnitOfWork):
        def commit(self) -> None:  # type: ignore[override]
            raise RuntimeError("commit failed")

    service = GatewayIngestService(
        unit_of_work_factory=lambda: BrokenUnitOfWork(repository),
        task_queue=queue,
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
    )

    with pytest.raises(RuntimeError):
        service.ingest_chunk(_build_request())

    assert queue.tasks == []
    assert repository.get_document("doc-001") is None
