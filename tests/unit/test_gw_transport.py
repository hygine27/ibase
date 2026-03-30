from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ibase.gw import (
    IngestPayloadDecodeError,
    decode_chunk_push_request,
    encode_chunk_push_request,
    encode_ingest_result,
)
from ibase.gw.ingest_service import IngestResult
from ibase.domain.sync_state import SyncStatus


def _build_payload() -> dict[str, object]:
    return {
        "document": {
            "doc_id": "doc-001",
            "source_type": "onepage_stock",
            "source_family": "onepage",
            "source_path": "library/onepage-stock/doc-001.md",
            "observed_at": "2026-03-29T00:00:00+00:00",
            "content_hash": "doc-hash",
            "ingest_status": "chunk_ready",
        },
        "artifact": {
            "artifact_id": "artifact-001",
            "doc_id": "doc-001",
            "artifact_type": "markdown",
            "artifact_role": "primary_text",
            "format": "md",
            "path": "library/onepage-stock/doc-001.md",
            "content_hash": "artifact-hash",
            "status": "available",
            "is_primary": True,
        },
        "artifact_extraction": {
            "extraction_id": "extract-001",
            "doc_id": "doc-001",
            "artifact_id": "artifact-001",
            "extraction_version": "ext-v1",
            "extractor_name": "unit-extractor",
            "extractor_config_hash": "cfg-001",
            "manifest_path": "runtime/source/extract-001.jsonl",
            "manifest_format": "jsonl",
            "manifest_hash": "manifest-hash",
            "unit_count": 4,
            "status": "available",
        },
        "chunk": {
            "chunk_id": "chunk-001",
            "doc_id": "doc-001",
            "artifact_id": "artifact-001",
            "extraction_id": "extract-001",
            "chunk_type": "section",
            "chunk_version": "v1",
            "extraction_version": "ext-v1",
            "source_type": "onepage_stock",
            "title": "收入增长",
            "section_path": ["经营情况", "收入"],
            "text": "正文",
            "text_short": "摘要",
            "order_index": 0,
            "unit_start_ordinal": 0,
            "unit_end_ordinal": 1,
            "content_hash": "chunk-hash",
            "projection_hash": "ignored-derived-field",
            "citation_anchor": {"ignored": True},
        },
        "entities": [
            {
                "entity_id": "entity-001",
                "entity_type": "company",
                "canonical_name": "示例公司",
                "external_keys": {"symbol": "600000.SH"},
            }
        ],
        "entity_relations": [
            {
                "relation_id": "rel-001",
                "entity_id": "entity-001",
                "subject_kind": "chunk",
                "chunk_id": "chunk-001",
                "relation_type": "about",
            }
        ],
        "request_metadata": {
            "producer": "ib-up",
            "request_ts": "2026-03-29T00:01:00+00:00",
            "chunking_version": "chunking-v1",
            "producer_request_id": "req-001",
        },
    }


def test_decode_chunk_push_request_ignores_derived_transport_fields():
    request = decode_chunk_push_request(_build_payload())

    assert request.chunk.chunk_id == "chunk-001"
    assert request.chunk.section_path == ("经营情况", "收入")
    assert request.request_metadata.producer == "ib-up"


def test_encode_chunk_push_request_returns_transport_safe_request_body():
    request = decode_chunk_push_request(_build_payload())

    encoded = encode_chunk_push_request(request)

    assert encoded["document"]["doc_id"] == "doc-001"
    assert encoded["chunk"]["section_path"] == ["经营情况", "收入"]
    assert encoded["request_metadata"]["request_ts"] == "2026-03-29T00:01:00+00:00"


def test_decode_chunk_push_request_rejects_invalid_shape():
    payload = _build_payload()
    payload["entities"] = {"not": "a-list"}

    with pytest.raises(IngestPayloadDecodeError):
        decode_chunk_push_request(payload)


def test_decode_chunk_push_request_rejects_invalid_required_field_type():
    payload = _build_payload()
    payload["chunk"]["order_index"] = "zero"

    with pytest.raises(IngestPayloadDecodeError):
        decode_chunk_push_request(payload)


def test_encode_ingest_result_returns_transport_safe_response():
    result = IngestResult(
        chunk_id="chunk-001",
        replayed=False,
        updated=False,
        projection_hash="hash-001",
        sync_status=SyncStatus.ENQUEUED,
        enqueued=True,
        citation_anchor={
            "doc_id": "doc-001",
            "artifact_id": "artifact-001",
        },
    )

    encoded = encode_ingest_result(result)

    assert encoded == {
        "chunk_id": "chunk-001",
        "replayed": False,
        "updated": False,
        "projection_hash": "hash-001",
        "sync_status": "enqueued",
        "enqueued": True,
        "citation_anchor": {
            "doc_id": "doc-001",
            "artifact_id": "artifact-001",
        },
    }
