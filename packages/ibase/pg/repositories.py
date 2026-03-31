"""Repository protocols and in-memory test doubles for gateway ingest."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from ibase.contracts.ingest import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkRecord,
    DocumentRecord,
    EntityRecord,
    EntityRelationRecord,
    JsonValue,
)
from ibase.domain import PipelineRunRecord, PipelineRunStage, PipelineRunStatus, SyncStateRecord, SyncStatus
from ibase.shared import utc_now


def build_relation_semantic_key(
    relation: EntityRelationRecord,
) -> tuple[str, str | None, str | None, str, str, object | None]:
    """Build the frozen semantic uniqueness key for one relation."""
    return (
        relation.subject_kind,
        relation.doc_id,
        relation.chunk_id,
        relation.entity_id,
        relation.relation_type,
        relation.as_of_date,
    )


@dataclass(frozen=True)
class StoredChunk:
    """Persisted chunk row plus gateway-generated citation snapshot."""

    record: ChunkRecord
    citation_anchor: dict[str, JsonValue]


class IngestRepository(Protocol):
    """Minimal repository surface needed by the gateway ingest service."""

    def get_document(self, doc_id: str) -> DocumentRecord | None: ...

    def upsert_document(self, record: DocumentRecord) -> None: ...

    def upsert_artifact(self, record: ArtifactRecord) -> None: ...

    def upsert_artifact_extraction(self, record: ArtifactExtractionRecord) -> None: ...

    def get_chunk(self, chunk_id: str) -> ChunkRecord | None: ...

    def get_stored_chunk(self, chunk_id: str) -> StoredChunk | None: ...

    def upsert_chunk(
        self,
        record: ChunkRecord,
        citation_anchor: dict[str, JsonValue],
    ) -> None: ...

    def get_entity(self, entity_id: str) -> EntityRecord | None: ...

    def upsert_entity(self, record: EntityRecord) -> None: ...

    def find_entity_relation(
        self,
        relation: EntityRelationRecord,
    ) -> EntityRelationRecord | None: ...

    def upsert_entity_relation(self, record: EntityRelationRecord) -> None: ...

    def list_chunk_entity_relations(
        self,
        chunk_id: str,
    ) -> tuple[EntityRelationRecord, ...]: ...

    def get_sync_state(self, chunk_id: str) -> SyncStateRecord | None: ...

    def upsert_sync_state(self, record: SyncStateRecord) -> None: ...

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


@dataclass
class InMemoryIngestRepository:
    """Simple in-memory repository used by the unit test suite."""

    clock: callable = utc_now
    documents: dict[str, DocumentRecord] = field(default_factory=dict)
    artifacts: dict[str, ArtifactRecord] = field(default_factory=dict)
    artifact_extractions: dict[str, ArtifactExtractionRecord] = field(default_factory=dict)
    chunks: dict[str, StoredChunk] = field(default_factory=dict)
    chunk_updated_at: dict[str, datetime] = field(default_factory=dict)
    entities: dict[str, EntityRecord] = field(default_factory=dict)
    entity_relations: dict[
        tuple[str, str | None, str | None, str, str, object | None],
        EntityRelationRecord,
    ] = field(default_factory=dict)
    sync_states: dict[str, SyncStateRecord] = field(default_factory=dict)
    sync_state_updated_at: dict[str, datetime] = field(default_factory=dict)
    pipeline_runs: dict[str, PipelineRunRecord] = field(default_factory=dict)

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        return self.documents.get(doc_id)

    def upsert_document(self, record: DocumentRecord) -> None:
        self.documents[record.doc_id] = record

    def upsert_artifact(self, record: ArtifactRecord) -> None:
        self.artifacts[record.artifact_id] = record

    def upsert_artifact_extraction(self, record: ArtifactExtractionRecord) -> None:
        self.artifact_extractions[record.extraction_id] = record

    def get_chunk(self, chunk_id: str) -> ChunkRecord | None:
        stored = self.chunks.get(chunk_id)
        return stored.record if stored else None

    def get_stored_chunk(self, chunk_id: str) -> StoredChunk | None:
        return self.chunks.get(chunk_id)

    def upsert_chunk(
        self,
        record: ChunkRecord,
        citation_anchor: dict[str, JsonValue],
    ) -> None:
        self.chunks[record.chunk_id] = StoredChunk(
            record=record,
            citation_anchor=dict(citation_anchor),
        )
        self.chunk_updated_at[record.chunk_id] = self.clock()

    def get_entity(self, entity_id: str) -> EntityRecord | None:
        return self.entities.get(entity_id)

    def upsert_entity(self, record: EntityRecord) -> None:
        self.entities[record.entity_id] = record

    def find_entity_relation(
        self,
        relation: EntityRelationRecord,
    ) -> EntityRelationRecord | None:
        return self.entity_relations.get(build_relation_semantic_key(relation))

    def upsert_entity_relation(self, record: EntityRelationRecord) -> None:
        self.entity_relations[build_relation_semantic_key(record)] = record

    def list_chunk_entity_relations(
        self,
        chunk_id: str,
    ) -> tuple[EntityRelationRecord, ...]:
        relations = [
            relation
            for relation in self.entity_relations.values()
            if relation.chunk_id == chunk_id
        ]
        return tuple(sorted(relations, key=lambda relation: relation.relation_id))

    def get_sync_state(self, chunk_id: str) -> SyncStateRecord | None:
        return self.sync_states.get(chunk_id)

    def upsert_sync_state(self, record: SyncStateRecord) -> None:
        self.sync_states[record.chunk_id] = record
        self.sync_state_updated_at[record.chunk_id] = self.clock()

    def put_sync_state_if_version(
        self,
        record: SyncStateRecord,
        *,
        expected_lock_version: int,
        expected_status: SyncStatus,
    ) -> bool:
        current = self.sync_states.get(record.chunk_id)
        if current is None:
            return False
        if current.lock_version != expected_lock_version:
            return False
        if current.sync_status != expected_status:
            return False
        self.sync_states[record.chunk_id] = record
        self.sync_state_updated_at[record.chunk_id] = self.clock()
        return True

    def get_pipeline_run(self, run_id: str) -> PipelineRunRecord | None:
        return self.pipeline_runs.get(run_id)

    def upsert_pipeline_run(self, record: PipelineRunRecord) -> None:
        self.pipeline_runs[record.run_id] = record

    def find_latest_running_pipeline_run(
        self,
        chunk_id: str,
        *,
        stage: PipelineRunStage,
    ) -> PipelineRunRecord | None:
        sentinel = datetime.min.replace(tzinfo=timezone.utc)
        matches = [
            record
            for record in self.pipeline_runs.values()
            if record.chunk_id == chunk_id
            and record.stage == stage
            and record.status == PipelineRunStatus.RUNNING
        ]
        if not matches:
            return None
        return max(matches, key=lambda record: record.started_at or sentinel)

    def list_timed_out_sync_states(
        self,
        *,
        started_before: datetime,
        limit: int,
    ) -> tuple[SyncStateRecord, ...]:
        candidates = [
            state
            for state in self.sync_states.values()
            if state.sync_status == SyncStatus.SYNCING
            and state.syncing_started_at is not None
            and state.syncing_started_at < started_before
        ]
        candidates.sort(key=lambda state: state.syncing_started_at or started_before)
        return tuple(candidates[:limit])

    def list_recent_chunk_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        chunk_ids = [
            chunk_id
            for chunk_id, updated_at in self.chunk_updated_at.items()
            if updated_at >= updated_since
        ]
        chunk_ids.sort(key=lambda chunk_id: self.chunk_updated_at[chunk_id], reverse=True)
        return tuple(chunk_ids[:limit])

    def list_recent_sync_state_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        chunk_ids = [
            chunk_id
            for chunk_id, updated_at in self.sync_state_updated_at.items()
            if updated_at >= updated_since
        ]
        chunk_ids.sort(key=lambda chunk_id: self.sync_state_updated_at[chunk_id], reverse=True)
        return tuple(chunk_ids[:limit])

    def list_recently_synced_chunk_ids(
        self,
        *,
        synced_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        chunk_ids = [
            state.chunk_id
            for state in self.sync_states.values()
            if state.sync_status == SyncStatus.SYNCED
            and state.last_synced_at is not None
            and state.last_synced_at >= synced_since
        ]
        chunk_ids.sort(
            key=lambda chunk_id: self.sync_states[chunk_id].last_synced_at or synced_since,
            reverse=True,
        )
        return tuple(chunk_ids[:limit])
