from __future__ import annotations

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
from ibase.gw import IngestValidationError, validate_ingest_request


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
        external_keys={"symbol": "600000.SH"},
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


def test_validate_ingest_request_accepts_consistent_request():
    validate_ingest_request(_build_request())


def test_validate_ingest_request_rejects_cross_object_mismatch():
    request = _build_request()
    broken = ChunkPushRequest(
        document=request.document,
        artifact=request.artifact,
        artifact_extraction=request.artifact_extraction,
        chunk=ChunkRecord(
            **{
                **request.chunk.__dict__,
                "artifact_id": "artifact-999",
            }
        ),
        entities=request.entities,
        entity_relations=request.entity_relations,
        request_metadata=request.request_metadata,
    )

    with pytest.raises(IngestValidationError):
        validate_ingest_request(broken)


def test_validate_ingest_request_rejects_unknown_relation_entity():
    request = _build_request()
    broken_relation = EntityRelationRecord(
        relation_id="rel-002",
        entity_id="missing-entity",
        subject_kind="chunk",
        chunk_id=request.chunk.chunk_id,
        relation_type="mentions",
    )
    broken = ChunkPushRequest(
        document=request.document,
        artifact=request.artifact,
        artifact_extraction=request.artifact_extraction,
        chunk=request.chunk,
        entities=(),
        entity_relations=(broken_relation,),
        request_metadata=request.request_metadata,
    )

    with pytest.raises(IngestValidationError):
        validate_ingest_request(broken)
