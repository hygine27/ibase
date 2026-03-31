from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
from uuid import uuid4

import pytest

psycopg = pytest.importorskip("psycopg")
redis = pytest.importorskip("redis")
fastapi_testclient = pytest.importorskip("fastapi.testclient")
qdrant_client_module = pytest.importorskip("qdrant_client")

from apps.service.ibase_gateway.bootstrap import build_service_gateway_runtime
from apps.service.ibase_gateway.http_api import create_gateway_http_app
from apps.service.ibase_job_runner.bootstrap import build_service_job_runner_runtime
from apps.service.ibase_reconcile.bootstrap import build_service_reconcile_runtime
from ibase.domain import PipelineRunStage, PipelineRunStatus, SyncStatus
from ibase.domain import build_evidence_identity
from ibase.gw import encode_chunk_push_request
from ibase.jr import (
    PROJECTION_MISSING_ERROR_CODE,
    SYNC_TIMEOUT_ERROR_CODE,
    SyncChunkTaskMessage,
    build_running_pipeline_run,
)
from ibase.pg import apply_schema, build_psycopg_unit_of_work_factory
from ibase.qd import HashingSparseEmbedder, build_qdrant_point_inspector
from ibase.shared import load_gateway_settings, load_job_runner_settings, load_reconcile_settings
from ibase.up import build_markdown_push_requests


pytestmark = pytest.mark.skipif(
    os.getenv("IBASE_RUN_LIVE_INTEGRATION") != "1",
    reason="set IBASE_RUN_LIVE_INTEGRATION=1 to run live PG/Redis/Qdrant integration tests",
)

TestClient = fastapi_testclient.TestClient
QdrantClient = qdrant_client_module.QdrantClient


class DeterministicDenseEmbedder:
    def __init__(self, vector_size: int = 8):
        self.vector_size = vector_size

    def embed(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [
            int.from_bytes(digest[index * 4 : (index + 1) * 4], "big") / 4294967295.0
            for index in range(self.vector_size)
        ]


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        pytest.skip(f"{name} is required for live integration tests")
    return value


def _optional_env(name: str) -> str | None:
    value = os.getenv(name)
    return value or None


def _redis_queue_depth(redis_client, queue_name: str) -> int:
    direct_depth = redis_client.llen(queue_name)
    if direct_depth:
        return direct_depth

    depth = 0
    for key in redis_client.scan_iter(match=f"*{queue_name}*"):
        if redis_client.type(key) == b"list":
            depth += redis_client.llen(key)
    return depth


def _cleanup_database(database_url: str, *, doc_id: str, artifact_id: str, extraction_id: str, chunk_ids: tuple[str, ...]) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "delete from public.pipeline_runs where chunk_id = any(%s)",
            (list(chunk_ids),),
        )
        connection.execute(
            "delete from public.qdrant_sync_state where chunk_id = any(%s)",
            (list(chunk_ids),),
        )
        connection.execute(
            "delete from public.entity_relations where chunk_id = any(%s) or doc_id = %s",
            (list(chunk_ids), doc_id),
        )
        connection.execute(
            "delete from public.chunks where chunk_id = any(%s)",
            (list(chunk_ids),),
        )
        connection.execute(
            "delete from public.artifact_extractions where extraction_id = %s",
            (extraction_id,),
        )
        connection.execute(
            "delete from public.artifacts where artifact_id = %s",
            (artifact_id,),
        )
        connection.execute(
            "delete from public.documents where doc_id = %s",
            (doc_id,),
        )
        connection.commit()


def _build_live_requests(tmp_path: Path, *, run_id: str):
    source_root = tmp_path / "library"
    source_root.mkdir()
    file_path = source_root / f"onepage-stock-live-{run_id}.md"
    file_path.write_text(
        "# 总览\n营收增长 25%，利润率提升 3pct。\n\n## 风险\n原材料波动。\n",
        encoding="utf-8",
    )
    observed_at = datetime(2026, 3, 30, 12, 0, tzinfo=timezone.utc)
    requests = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="integration-test",
        observed_at=observed_at,
    )
    assert requests
    return requests


@pytest.fixture
def live_services():
    database_url = _required_env("IBASE_LIVE_DATABASE_URL")
    redis_url = _required_env("IBASE_LIVE_REDIS_URL")
    qdrant_url = _required_env("IBASE_LIVE_QDRANT_URL")
    qdrant_api_key = _optional_env("IBASE_LIVE_QDRANT_API_KEY")
    apply_schema(database_url)
    return {
        "database_url": database_url,
        "redis_url": redis_url,
        "qdrant_url": qdrant_url,
        "qdrant_api_key": qdrant_api_key,
    }


def test_live_http_ingest_to_redis_enqueue_to_qdrant_sync(live_services, tmp_path):
    run_id = uuid4().hex[:12]
    queue_name = f"ibase.sync_qdrant.live.{run_id}"
    collection_name = f"ibase_evidence_chunks_live_{run_id}"
    api_key = f"live-key-{run_id}"

    redis_client = redis.Redis.from_url(live_services["redis_url"])
    redis_client.delete(queue_name)

    qdrant_client = QdrantClient(
        url=live_services["qdrant_url"],
        api_key=live_services["qdrant_api_key"],
    )
    if qdrant_client.collection_exists(collection_name=collection_name):
        qdrant_client.delete_collection(collection_name=collection_name)

    requests = _build_live_requests(tmp_path, run_id=run_id)
    doc_id = requests[0].document.doc_id
    artifact_id = requests[0].artifact.artifact_id
    extraction_id = requests[0].artifact_extraction.extraction_id
    chunk_ids = tuple(request.chunk.chunk_id for request in requests)
    point_ids = {chunk_id: build_evidence_identity(chunk_id).point_id for chunk_id in chunk_ids}

    gateway_settings = replace(
        load_gateway_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        api_key=api_key,
        qdrant_api_key=live_services["qdrant_api_key"],
    )
    job_runner_settings = replace(
        load_job_runner_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        qdrant_api_key=live_services["qdrant_api_key"],
        dense_model=gateway_settings.dense_model,
        sparse_model=gateway_settings.sparse_model,
    )

    _cleanup_database(
        live_services["database_url"],
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_id=extraction_id,
        chunk_ids=chunk_ids,
    )

    try:
        gateway_runtime = build_service_gateway_runtime(gateway_settings)
        client = TestClient(create_gateway_http_app(gateway_runtime))
        response = client.post(
            "/v1/ingest/chunks:batch",
            json=[encode_chunk_push_request(request) for request in requests],
            headers={"X-IBASE-API-Key": api_key},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["success_count"] == len(requests)
        assert body["error_count"] == 0

        unit_of_work_factory = build_psycopg_unit_of_work_factory(live_services["database_url"])
        with unit_of_work_factory() as unit_of_work:
            for chunk_id in chunk_ids:
                stored_chunk = unit_of_work.repository.get_chunk(chunk_id)
                stored_state = unit_of_work.repository.get_sync_state(chunk_id)
                assert stored_chunk is not None
                assert stored_state is not None
                assert stored_state.sync_status.value == "enqueued"
                assert stored_state.last_enqueued_at is not None

        assert _redis_queue_depth(redis_client, queue_name) >= len(requests)

        job_runner_runtime = build_service_job_runner_runtime(
            job_runner_settings,
            dense_embedder=DeterministicDenseEmbedder(),
            sparse_embedder=HashingSparseEmbedder(max_features=128),
        )
        for chunk_id in chunk_ids:
            result = job_runner_runtime.handle_sync_message(
                SyncChunkTaskMessage(chunk_id=chunk_id)
            )
            assert result["status"] == "synced"
            assert result["sync_status"] == "synced"

        point_inspector = build_qdrant_point_inspector(
            live_services["qdrant_url"],
            qdrant_api_key=live_services["qdrant_api_key"],
            client=qdrant_client,
        )
        with unit_of_work_factory() as unit_of_work:
            for chunk_id in chunk_ids:
                stored_state = unit_of_work.repository.get_sync_state(chunk_id)
                assert stored_state is not None
                assert stored_state.sync_status.value == "synced"
                assert stored_state.last_synced_at is not None
                assert point_inspector.point_exists(
                    collection_name=collection_name,
                    point_id=point_ids[chunk_id],
                )
    finally:
        redis_client.delete(queue_name)
        if qdrant_client.collection_exists(collection_name=collection_name):
            qdrant_client.delete_collection(collection_name=collection_name)
        _cleanup_database(
            live_services["database_url"],
            doc_id=doc_id,
            artifact_id=artifact_id,
            extraction_id=extraction_id,
            chunk_ids=chunk_ids,
        )


def test_live_reconcile_marks_missing_qdrant_projection(live_services, tmp_path):
    run_id = uuid4().hex[:12]
    queue_name = f"ibase.sync_qdrant.live.{run_id}"
    collection_name = f"ibase_evidence_chunks_live_{run_id}"
    api_key = f"live-key-{run_id}"
    mutated_point_id = str(uuid4())

    redis_client = redis.Redis.from_url(live_services["redis_url"])
    redis_client.delete(queue_name)

    qdrant_client = QdrantClient(
        url=live_services["qdrant_url"],
        api_key=live_services["qdrant_api_key"],
    )
    if qdrant_client.collection_exists(collection_name=collection_name):
        qdrant_client.delete_collection(collection_name=collection_name)

    requests = _build_live_requests(tmp_path, run_id=run_id)
    doc_id = requests[0].document.doc_id
    artifact_id = requests[0].artifact.artifact_id
    extraction_id = requests[0].artifact_extraction.extraction_id
    chunk_ids = tuple(request.chunk.chunk_id for request in requests)
    target_chunk_id = chunk_ids[0]
    target_point_id = build_evidence_identity(target_chunk_id).point_id

    gateway_settings = replace(
        load_gateway_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        api_key=api_key,
        qdrant_api_key=live_services["qdrant_api_key"],
    )
    job_runner_settings = replace(
        load_job_runner_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        qdrant_api_key=live_services["qdrant_api_key"],
    )
    reconcile_settings = replace(
        load_reconcile_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        evidence_collection_name=collection_name,
        qdrant_api_key=live_services["qdrant_api_key"],
        reconcile_recent_window_minutes=60,
        point_audit_window_hours=24,
        batch_size=50,
    )

    _cleanup_database(
        live_services["database_url"],
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_id=extraction_id,
        chunk_ids=chunk_ids,
    )

    try:
        gateway_runtime = build_service_gateway_runtime(gateway_settings)
        client = TestClient(create_gateway_http_app(gateway_runtime))
        response = client.post(
            "/v1/ingest/chunks:batch",
            json=[encode_chunk_push_request(request) for request in requests],
            headers={"X-IBASE-API-Key": api_key},
        )
        assert response.status_code == 200
        assert response.json()["success_count"] == len(requests)

        job_runner_runtime = build_service_job_runner_runtime(
            job_runner_settings,
            dense_embedder=DeterministicDenseEmbedder(),
            sparse_embedder=HashingSparseEmbedder(max_features=128),
        )
        for chunk_id in chunk_ids:
            result = job_runner_runtime.handle_sync_message(
                SyncChunkTaskMessage(chunk_id=chunk_id)
            )
            assert result["status"] == "synced"

        unit_of_work_factory = build_psycopg_unit_of_work_factory(live_services["database_url"])
        with unit_of_work_factory() as unit_of_work:
            current_state = unit_of_work.repository.get_sync_state(target_chunk_id)
            assert current_state is not None
            unit_of_work.repository.upsert_sync_state(
                replace(current_state, point_id=mutated_point_id)
            )
            unit_of_work.commit()

        reconcile_runtime = build_service_reconcile_runtime(reconcile_settings)
        summary = reconcile_runtime.reconcile_recent_sync_state()

        assert summary.point_check_skipped is False
        assert summary.marked_projection_missing_count >= 1

        point_inspector = build_qdrant_point_inspector(
            live_services["qdrant_url"],
            qdrant_api_key=live_services["qdrant_api_key"],
            client=qdrant_client,
        )
        assert point_inspector.point_exists(
            collection_name=collection_name,
            point_id=target_point_id,
        )
        assert not point_inspector.point_exists(
            collection_name=collection_name,
            point_id=mutated_point_id,
        )

        with unit_of_work_factory() as unit_of_work:
            failed_state = unit_of_work.repository.get_sync_state(target_chunk_id)
            assert failed_state is not None
            assert failed_state.sync_status.value == "failed"
            assert failed_state.last_error_code == PROJECTION_MISSING_ERROR_CODE
    finally:
        redis_client.delete(queue_name)
        if qdrant_client.collection_exists(collection_name=collection_name):
            qdrant_client.delete_collection(collection_name=collection_name)
        _cleanup_database(
            live_services["database_url"],
            doc_id=doc_id,
            artifact_id=artifact_id,
            extraction_id=extraction_id,
            chunk_ids=chunk_ids,
        )


def test_live_timeout_reclaimer_marks_sync_failed_and_closes_running_run(
    live_services,
    tmp_path,
):
    run_id = uuid4().hex[:12]
    queue_name = f"ibase.sync_qdrant.live.{run_id}"
    collection_name = f"ibase_evidence_chunks_live_{run_id}"
    api_key = f"live-key-{run_id}"
    audit_run_id = f"run-live-timeout-{run_id}"

    redis_client = redis.Redis.from_url(live_services["redis_url"])
    redis_client.delete(queue_name)

    qdrant_client = QdrantClient(
        url=live_services["qdrant_url"],
        api_key=live_services["qdrant_api_key"],
    )
    if qdrant_client.collection_exists(collection_name=collection_name):
        qdrant_client.delete_collection(collection_name=collection_name)

    requests = _build_live_requests(tmp_path, run_id=run_id)
    doc_id = requests[0].document.doc_id
    artifact_id = requests[0].artifact.artifact_id
    extraction_id = requests[0].artifact_extraction.extraction_id
    chunk_ids = tuple(request.chunk.chunk_id for request in requests)
    target_chunk_id = chunk_ids[0]

    gateway_settings = replace(
        load_gateway_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        api_key=api_key,
        qdrant_api_key=live_services["qdrant_api_key"],
    )
    job_runner_settings = replace(
        load_job_runner_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        sync_task_queue=queue_name,
        evidence_collection_name=collection_name,
        qdrant_api_key=live_services["qdrant_api_key"],
    )
    reconcile_settings = replace(
        load_reconcile_settings(),
        database_url=live_services["database_url"],
        redis_url=live_services["redis_url"],
        qdrant_url=live_services["qdrant_url"],
        evidence_collection_name=collection_name,
        qdrant_api_key=live_services["qdrant_api_key"],
        sync_timeout_seconds=600,
        batch_size=50,
    )

    _cleanup_database(
        live_services["database_url"],
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_id=extraction_id,
        chunk_ids=chunk_ids,
    )

    try:
        gateway_runtime = build_service_gateway_runtime(gateway_settings)
        client = TestClient(create_gateway_http_app(gateway_runtime))
        response = client.post(
            "/v1/ingest/chunks:batch",
            json=[encode_chunk_push_request(request) for request in requests],
            headers={"X-IBASE-API-Key": api_key},
        )
        assert response.status_code == 200
        assert response.json()["success_count"] == len(requests)

        job_runner_runtime = build_service_job_runner_runtime(
            job_runner_settings,
            dense_embedder=DeterministicDenseEmbedder(),
            sparse_embedder=HashingSparseEmbedder(max_features=128),
        )
        for chunk_id in chunk_ids:
            result = job_runner_runtime.handle_sync_message(
                SyncChunkTaskMessage(chunk_id=chunk_id)
            )
            assert result["status"] == "synced"

        timed_out_at = datetime.now(timezone.utc) - timedelta(hours=1)
        unit_of_work_factory = build_psycopg_unit_of_work_factory(live_services["database_url"])
        with unit_of_work_factory() as unit_of_work:
            current_state = unit_of_work.repository.get_sync_state(target_chunk_id)
            assert current_state is not None
            unit_of_work.repository.upsert_sync_state(
                replace(
                    current_state,
                    sync_status=SyncStatus.SYNCING,
                    syncing_started_at=timed_out_at,
                    last_error_code=None,
                    last_error_message=None,
                )
            )
            unit_of_work.repository.upsert_pipeline_run(
                build_running_pipeline_run(
                    run_id=audit_run_id,
                    stage=PipelineRunStage.SYNC_QDRANT,
                    trigger_source="gateway_enqueue",
                    started_at=timed_out_at,
                    chunk_id=target_chunk_id,
                    input_version=current_state.projection_hash,
                    job_payload={"chunk_id": target_chunk_id},
                )
            )
            unit_of_work.commit()

        reconcile_runtime = build_service_reconcile_runtime(reconcile_settings)
        summary = reconcile_runtime.reclaim_timeouts()

        assert summary.reclaimed_count >= 1
        assert summary.run_missing_count == 0

        with unit_of_work_factory() as unit_of_work:
            failed_state = unit_of_work.repository.get_sync_state(target_chunk_id)
            audit_run = unit_of_work.repository.get_pipeline_run(audit_run_id)
            assert failed_state is not None
            assert failed_state.sync_status.value == "failed"
            assert failed_state.last_error_code == SYNC_TIMEOUT_ERROR_CODE
            assert failed_state.syncing_started_at is None
            assert audit_run is not None
            assert audit_run.status == PipelineRunStatus.FAILED
            assert audit_run.error_code == SYNC_TIMEOUT_ERROR_CODE
            assert audit_run.finished_at is not None
    finally:
        redis_client.delete(queue_name)
        if qdrant_client.collection_exists(collection_name=collection_name):
            qdrant_client.delete_collection(collection_name=collection_name)
        _cleanup_database(
            live_services["database_url"],
            doc_id=doc_id,
            artifact_id=artifact_id,
            extraction_id=extraction_id,
            chunk_ids=chunk_ids,
        )
