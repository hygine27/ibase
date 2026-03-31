from __future__ import annotations

from datetime import datetime, timezone

from apps.service.ibase_job_runner.runtime import build_job_runner_runtime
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
from ibase.domain import build_evidence_identity
from ibase.gw import GatewayIngestService, InMemorySyncTaskQueue
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe
from ibase.shared import load_job_runner_settings


class InMemoryProjectionWriter:
    def __init__(self):
        self.projections = []

    def upsert_chunk_projection(self, projection) -> None:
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
    )
    relation = EntityRelationRecord(
        relation_id="rel-001",
        entity_id=entity.entity_id,
        subject_kind="chunk",
        chunk_id=chunk.chunk_id,
        relation_type="about",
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


def test_job_runner_runtime_handles_sync_payload_through_thin_adapter():
    settings = load_job_runner_settings()
    repository = InMemoryIngestRepository()
    writer = InMemoryProjectionWriter()
    gateway_service = GatewayIngestService(
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=InMemorySyncTaskQueue(),
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
        clock=lambda: datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )
    gateway_service.ingest_chunk(_build_request())
    runtime = build_job_runner_runtime(
        settings,
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        projection_writer=writer,
        projection_recipe=ProjectionRecipe(dense_model="dense-v1", sparse_model="sparse-v1"),
    )

    response = runtime.handle_sync_payload({"chunk_id": "chunk-001"})

    assert response["chunk_id"] == "chunk-001"
    assert response["status"] == "synced"
    assert response["claimed"] is True
    assert writer.projections[0].point_id == build_evidence_identity("chunk-001").point_id
