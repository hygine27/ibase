"""Repository protocols for the job-runner sync path."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ibase.contracts import DocumentRecord, EntityRecord, EntityRelationRecord
from ibase.domain import PipelineRunRecord, PipelineRunStage, SyncStateRecord, SyncStatus
from ibase.pg.repositories import StoredChunk


class SyncWorkRepository(Protocol):
    """Minimal repository surface needed by the job-runner sync service."""

    def get_document(self, doc_id: str) -> DocumentRecord | None: ...

    def get_stored_chunk(self, chunk_id: str) -> StoredChunk | None: ...

    def get_entity(self, entity_id: str) -> EntityRecord | None: ...

    def list_chunk_entity_relations(
        self,
        chunk_id: str,
    ) -> tuple[EntityRelationRecord, ...]: ...

    def get_sync_state(self, chunk_id: str) -> SyncStateRecord | None: ...

    def put_sync_state_if_version(
        self,
        record: SyncStateRecord,
        *,
        expected_lock_version: int,
        expected_status: SyncStatus,
    ) -> bool: ...

    def get_pipeline_run(self, run_id: str) -> PipelineRunRecord | None: ...

    def upsert_pipeline_run(self, record: PipelineRunRecord) -> None: ...

    def find_latest_running_pipeline_run(
        self,
        chunk_id: str,
        *,
        stage: PipelineRunStage,
    ) -> PipelineRunRecord | None: ...

    def list_timed_out_sync_states(
        self,
        *,
        started_before: datetime,
        limit: int,
    ) -> tuple[SyncStateRecord, ...]: ...

    def list_recent_chunk_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]: ...

    def list_recent_sync_state_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]: ...

    def list_recently_synced_chunk_ids(
        self,
        *,
        synced_since: datetime,
        limit: int,
    ) -> tuple[str, ...]: ...


class SyncUnitOfWork(Protocol):
    """Unit-of-work boundary for one job-runner sync attempt."""

    repository: SyncWorkRepository

    def __enter__(self) -> "SyncUnitOfWork": ...

    def __exit__(self, exc_type, exc, tb) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
