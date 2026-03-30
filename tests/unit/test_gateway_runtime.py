from __future__ import annotations

from datetime import datetime, timezone

from apps.service.ibase_gateway.runtime import build_gateway_runtime
from ibase.gw import InMemorySyncTaskQueue
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import ProjectionRecipe
from ibase.shared import load_gateway_settings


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
            "text": "正文",
            "order_index": 0,
            "unit_start_ordinal": 0,
            "unit_end_ordinal": 1,
            "content_hash": "chunk-hash",
        },
        "entities": [],
        "entity_relations": [],
        "request_metadata": {
            "producer": "ib-up",
            "request_ts": "2026-03-29T00:01:00+00:00",
            "chunking_version": "chunking-v1",
            "producer_request_id": "req-001",
        },
    }


def test_gateway_runtime_handles_ingest_payload_through_thin_adapter(monkeypatch):
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)
    settings = load_gateway_settings()
    repository = InMemoryIngestRepository()
    queue = InMemorySyncTaskQueue()
    runtime = build_gateway_runtime(
        settings,
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=queue,
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
    )

    response = runtime.handle_ingest_payload(_build_payload())

    assert response["chunk_id"] == "chunk-001"
    assert response["sync_status"] == "enqueued"
    assert queue.tasks[0].chunk_id == "chunk-001"
    assert repository.get_document("doc-001") is not None


def test_gateway_runtime_handles_batch_payloads_with_partial_success(monkeypatch):
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)
    settings = load_gateway_settings()
    repository = InMemoryIngestRepository()
    queue = InMemorySyncTaskQueue()
    runtime = build_gateway_runtime(
        settings,
        unit_of_work_factory=lambda: InMemoryIngestUnitOfWork(repository),
        task_queue=queue,
        projection_recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
    )

    response = runtime.handle_ingest_batch_payload([_build_payload(), {"bad": True}])

    assert response["success_count"] == 1
    assert response["error_count"] == 1
    assert response["results"][0]["ok"] is True
    assert response["results"][1]["ok"] is False
