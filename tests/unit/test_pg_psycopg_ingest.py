from __future__ import annotations

from datetime import datetime, timezone

import pytest

import ibase.pg.psycopg_ingest as pg_psycopg
from ibase.contracts import ChunkRecord
from ibase.domain import (
    PipelineRunRecord,
    PipelineRunStage,
    PipelineRunStatus,
    SyncStateRecord,
    SyncStatus,
    build_evidence_identity,
)
from ibase.pg import (
    MissingPostgresDependencyError,
    PsycopgIngestRepository,
    PsycopgIngestUnitOfWork,
    build_psycopg_unit_of_work_factory,
)


class FakeCursor:
    def __init__(self, *, row=None, rows=None):
        self._row = row
        self._rows = rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


class FakeConnection:
    def __init__(self):
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.commit_calls = 0
        self.rollback_calls = 0
        self.closed = False
        self.next_row = None
        self.next_rows = []

    def execute(self, statement, params=()):
        self.calls.append((statement, tuple(params)))
        cursor = FakeCursor(row=self.next_row, rows=self.next_rows)
        self.next_row = None
        self.next_rows = []
        return cursor

    def commit(self):
        self.commit_calls += 1

    def rollback(self):
        self.rollback_calls += 1

    def close(self):
        self.closed = True


def _build_chunk() -> ChunkRecord:
    return ChunkRecord(
        chunk_id="chunk-001",
        doc_id="doc-001",
        artifact_id="artifact-001",
        extraction_id="extract-001",
        chunk_type="section",
        chunk_version="v1",
        extraction_version="ext-v1",
        source_type="onepage_stock",
        title="标题",
        section_path=("总览", "经营"),
        text="正文",
        text_short="正文",
        page_start=1,
        page_end=2,
        order_index=0,
        unit_start_ordinal=0,
        unit_end_ordinal=1,
        content_hash="chunk-hash",
        char_count=2,
        token_estimate=1,
        quality_score=0.9,
        published_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
        chunk_metadata={"lang": "zh"},
    )


def test_psycopg_repository_upsert_chunk_adapts_arrays_and_json():
    connection = FakeConnection()
    repository = PsycopgIngestRepository(
        connection=connection,
        jsonb_factory=lambda value: ("jsonb", value),
    )
    chunk = _build_chunk()
    citation_anchor = {
        "doc_id": chunk.doc_id,
        "artifact_id": chunk.artifact_id,
        "extraction_id": chunk.extraction_id,
        "unit_start_ordinal": chunk.unit_start_ordinal,
        "unit_end_ordinal": chunk.unit_end_ordinal,
    }

    repository.upsert_chunk(chunk, citation_anchor)

    statement, params = connection.calls[-1]
    assert "insert into public.chunks" in statement
    assert params[9] == ["总览", "经营"]
    assert params[17] == ("jsonb", citation_anchor)
    assert params[27] == ("jsonb", {"lang": "zh"})


def test_psycopg_unit_of_work_commits_and_closes_connection():
    connection = FakeConnection()
    unit_of_work = PsycopgIngestUnitOfWork(
        connection_factory=lambda: connection,
        jsonb_factory=lambda value: value,
    )

    with unit_of_work as active:
        assert active.repository is not None
        active.commit()

    assert connection.commit_calls == 1
    assert connection.rollback_calls == 0
    assert connection.closed is True


def test_psycopg_unit_of_work_rolls_back_on_error():
    connection = FakeConnection()
    unit_of_work = PsycopgIngestUnitOfWork(
        connection_factory=lambda: connection,
        jsonb_factory=lambda value: value,
    )

    with pytest.raises(RuntimeError):
        with unit_of_work:
            raise RuntimeError("boom")

    assert connection.commit_calls == 0
    assert connection.rollback_calls == 1
    assert connection.closed is True


def test_build_psycopg_unit_of_work_factory_raises_clear_error_on_missing_dependency(
    monkeypatch,
):
    def _raise_missing():
        raise MissingPostgresDependencyError("missing psycopg")

    monkeypatch.setattr(pg_psycopg, "_import_psycopg", _raise_missing)

    with pytest.raises(MissingPostgresDependencyError, match="missing psycopg"):
        build_psycopg_unit_of_work_factory("postgresql://service/ibase")


def test_build_psycopg_unit_of_work_factory_uses_injected_connection_factory():
    connection = FakeConnection()
    factory = build_psycopg_unit_of_work_factory(
        "postgresql://service/ibase",
        connection_factory=lambda: connection,
        jsonb_factory=lambda value: value,
    )

    with factory() as unit_of_work:
        unit_of_work.commit()

    assert connection.commit_calls == 1


def test_psycopg_repository_put_sync_state_if_version_updates_matching_row():
    connection = FakeConnection()
    connection.next_row = {"chunk_id": "chunk-001"}
    repository = PsycopgIngestRepository(
        connection=connection,
        jsonb_factory=lambda value: value,
    )
    record = SyncStateRecord(
        chunk_id="chunk-001",
        collection_name="ibase_evidence_chunks",
        point_id=build_evidence_identity("chunk-001").point_id,
        projection_hash="hash-001",
        sync_status=SyncStatus.SYNCING,
        lock_version=1,
    )

    updated = repository.put_sync_state_if_version(
        record,
        expected_lock_version=0,
        expected_status=SyncStatus.ENQUEUED,
    )

    statement, params = connection.calls[-1]
    assert updated is True
    assert "update public.qdrant_sync_state" in statement
    assert params[-2] == 0
    assert params[-1] == SyncStatus.ENQUEUED


def test_psycopg_repository_upsert_pipeline_run_adapts_enums_and_json():
    connection = FakeConnection()
    repository = PsycopgIngestRepository(
        connection=connection,
        jsonb_factory=lambda value: ("jsonb", value),
    )
    run = PipelineRunRecord(
        run_id="run-001",
        stage=PipelineRunStage.SYNC_QDRANT,
        trigger_source="gateway_enqueue",
        status=PipelineRunStatus.RUNNING,
        chunk_id="chunk-001",
        input_version="hash-001",
        job_payload={"chunk_id": "chunk-001"},
        started_at=datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
    )

    repository.upsert_pipeline_run(run)

    statement, params = connection.calls[-1]
    assert "insert into public.pipeline_runs" in statement
    assert params[5] == PipelineRunStage.SYNC_QDRANT.value
    assert params[7] == PipelineRunStatus.RUNNING.value
    assert params[10] == ("jsonb", {"chunk_id": "chunk-001"})


def test_psycopg_repository_find_latest_running_pipeline_run_maps_row():
    connection = FakeConnection()
    connection.next_row = {
        "run_id": "run-001",
        "doc_id": None,
        "artifact_id": None,
        "extraction_id": None,
        "chunk_id": "chunk-001",
        "stage": "sync_qdrant",
        "trigger_source": "gateway_enqueue",
        "status": "running",
        "input_version": "hash-001",
        "output_version": None,
        "job_payload": {"chunk_id": "chunk-001"},
        "error_code": None,
        "error_message": None,
        "queued_at": None,
        "started_at": datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc),
        "finished_at": None,
    }
    repository = PsycopgIngestRepository(
        connection=connection,
        jsonb_factory=lambda value: value,
    )

    run = repository.find_latest_running_pipeline_run(
        "chunk-001",
        stage=PipelineRunStage.SYNC_QDRANT,
    )

    statement, params = connection.calls[-1]
    assert "from public.pipeline_runs" in statement
    assert params[0] == "chunk-001"
    assert params[1] == PipelineRunStage.SYNC_QDRANT.value
    assert params[2] == PipelineRunStatus.RUNNING.value
    assert run.run_id == "run-001"
    assert run.status == PipelineRunStatus.RUNNING
