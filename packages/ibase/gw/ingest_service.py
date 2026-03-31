"""Gateway ingest service for truth-first write path."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Callable, Protocol

from ibase.contracts.ingest import (
    ChunkPushRequest,
    ChunkRecord,
    EntityRecord,
    EntityRelationRecord,
    JsonValue,
)
from ibase.domain.sync_state import SyncStateRecord, SyncStatus, build_evidence_identity
from ibase.pg import IngestUnitOfWork
from ibase.qd.payloads import aggregate_chunk_entity_projection
from ibase.qd.projection import ProjectionRecipe, build_chunk_projection
from ibase.shared import utc_now

from .validators import validate_ingest_request


class IngestConflictError(ValueError):
    """Raised when one write would corrupt frozen truth semantics."""


@dataclass(frozen=True)
class SyncTask:
    """Minimal async task handed to the job runner."""

    chunk_id: str


class SyncTaskQueue(Protocol):
    """Queue abstraction used to defer Qdrant writes until after truth write."""

    def enqueue(self, task: SyncTask) -> None: ...


@dataclass
class InMemorySyncTaskQueue:
    """Test double that records enqueue attempts."""

    tasks: list[SyncTask]

    def __init__(self) -> None:
        self.tasks = []

    def enqueue(self, task: SyncTask) -> None:
        self.tasks.append(task)


@dataclass(frozen=True)
class IngestResult:
    """Outcome returned by the gateway ingest service."""

    chunk_id: str
    replayed: bool
    updated: bool
    projection_hash: str
    sync_status: SyncStatus
    enqueued: bool
    citation_anchor: dict[str, JsonValue]


def build_citation_anchor(chunk: ChunkRecord) -> dict[str, JsonValue]:
    """Regenerate the authority citation snapshot from chunk structure fields."""
    anchor: dict[str, JsonValue] = {
        "doc_id": chunk.doc_id,
        "artifact_id": chunk.artifact_id,
        "extraction_id": chunk.extraction_id,
        "unit_start_ordinal": chunk.unit_start_ordinal,
        "unit_end_ordinal": chunk.unit_end_ordinal,
    }
    if chunk.page_start is not None:
        anchor["page_start"] = chunk.page_start
    if chunk.page_end is not None:
        anchor["page_end"] = chunk.page_end
    if chunk.section_path:
        anchor["section_path"] = list(chunk.section_path)
    return anchor


def _sorted_union(existing: tuple[str, ...], incoming: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(sorted(set(existing) | set(incoming)))


def merge_entity(existing: EntityRecord, incoming: EntityRecord) -> EntityRecord:
    """Apply the frozen conservative entity upsert rules."""
    protected = (
        ("entity_type", existing.entity_type, incoming.entity_type),
        ("canonical_name", existing.canonical_name, incoming.canonical_name),
        ("status", existing.status, incoming.status),
    )
    for field_name, current, new_value in protected:
        if current != new_value:
            raise IngestConflictError(
                f"entity {existing.entity_id} cannot change {field_name}"
            )

    external_keys = dict(existing.external_keys)
    for key, value in incoming.external_keys.items():
        current = external_keys.get(key)
        if current is None:
            external_keys[key] = value
        elif current != value:
            raise IngestConflictError(
                f"entity {existing.entity_id} cannot overwrite external key {key}"
            )

    entity_metadata = dict(existing.entity_metadata)
    for key, value in incoming.entity_metadata.items():
        current = entity_metadata.get(key)
        if current is None:
            entity_metadata[key] = value
        elif current != value:
            raise IngestConflictError(
                f"entity {existing.entity_id} cannot overwrite metadata key {key}"
            )

    return replace(
        existing,
        aliases=_sorted_union(existing.aliases, incoming.aliases),
        external_keys=external_keys,
        entity_metadata=entity_metadata,
    )


def merge_entity_relation(
    existing: EntityRelationRecord,
    incoming: EntityRelationRecord,
) -> EntityRelationRecord:
    """Upsert one semantic relation without destructive overwrite."""
    if existing.relation_id != incoming.relation_id:
        raise IngestConflictError(
            "semantic relation already exists with a different relation_id"
        )

    return replace(
        existing,
        confidence=incoming.confidence,
        sources=_sorted_union(existing.sources, incoming.sources),
        evidence_span=dict(incoming.evidence_span),
        is_primary=incoming.is_primary,
        relation_metadata=dict(incoming.relation_metadata),
    )


@dataclass
class GatewayIngestService:
    """Truth-first ingest path used by IB-GW."""

    unit_of_work_factory: Callable[[], IngestUnitOfWork]
    task_queue: SyncTaskQueue
    projection_recipe: ProjectionRecipe
    clock: Callable[[], datetime] = utc_now

    def _mark_sync_state_enqueued(
        self,
        *,
        chunk_id: str,
        baseline_state: SyncStateRecord,
        enqueue_ts: datetime,
    ) -> SyncStateRecord:
        """Record enqueue without clobbering a worker claim that won the race."""

        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository
            current_state = repository.get_sync_state(chunk_id)
            if current_state is None:
                return replace(
                    baseline_state,
                    sync_status=SyncStatus.ENQUEUED,
                    last_enqueued_at=enqueue_ts,
                )

            if (
                current_state.lock_version == baseline_state.lock_version
                and current_state.sync_status == baseline_state.sync_status
            ):
                target_state = replace(
                    current_state,
                    sync_status=SyncStatus.ENQUEUED,
                    last_enqueued_at=enqueue_ts,
                )
            else:
                target_state = replace(
                    current_state,
                    last_enqueued_at=enqueue_ts,
                )

            updated = repository.put_sync_state_if_version(
                target_state,
                expected_lock_version=current_state.lock_version,
                expected_status=current_state.sync_status,
            )
            if updated:
                unit_of_work.commit()
                return target_state

            latest_state = repository.get_sync_state(chunk_id)
            return target_state if latest_state is None else latest_state

    def ingest_chunk(self, request: ChunkPushRequest) -> IngestResult:
        """Validate, persist, and schedule one normalized chunk package."""
        with self.unit_of_work_factory() as unit_of_work:
            repository = unit_of_work.repository

            known_entity_ids = {
                relation.entity_id
                for relation in request.entity_relations
                if repository.get_entity(relation.entity_id) is not None
            }
            validate_ingest_request(request, existing_entity_ids=known_entity_ids)

            existing_chunk = repository.get_chunk(request.chunk.chunk_id)
            replayed = existing_chunk == request.chunk
            updated = existing_chunk is not None and existing_chunk != request.chunk

            repository.upsert_document(request.document)
            repository.upsert_artifact(request.artifact)
            repository.upsert_artifact_extraction(request.artifact_extraction)

            citation_anchor = build_citation_anchor(request.chunk)
            repository.upsert_chunk(request.chunk, citation_anchor)

            for entity in request.entities:
                existing_entity = repository.get_entity(entity.entity_id)
                merged = (
                    entity if existing_entity is None else merge_entity(existing_entity, entity)
                )
                repository.upsert_entity(merged)

            for relation in request.entity_relations:
                existing_relation = repository.find_entity_relation(relation)
                merged = (
                    relation
                    if existing_relation is None
                    else merge_entity_relation(existing_relation, relation)
                )
                repository.upsert_entity_relation(merged)

            relations = repository.list_chunk_entity_relations(request.chunk.chunk_id)
            entities_by_id = {
                relation.entity_id: repository.get_entity(relation.entity_id)
                for relation in relations
                if repository.get_entity(relation.entity_id) is not None
            }
            entity_projection = aggregate_chunk_entity_projection(
                request.chunk.chunk_id,
                {
                    entity_id: entity
                    for entity_id, entity in entities_by_id.items()
                    if entity is not None
                },
                relations,
            )
            projection = build_chunk_projection(
                request.document,
                request.chunk,
                entity_projection,
                self.projection_recipe,
            )

            existing_sync_state = repository.get_sync_state(request.chunk.chunk_id)
            sync_state, should_enqueue = self._plan_sync_state(
                request.chunk,
                projection.projection_hash,
                existing_sync_state,
            )
            repository.upsert_sync_state(sync_state)
            unit_of_work.commit()

        if should_enqueue:
            enqueue_ts = self.clock()
            self.task_queue.enqueue(
                SyncTask(
                    chunk_id=request.chunk.chunk_id,
                )
            )
            sync_state = self._mark_sync_state_enqueued(
                chunk_id=request.chunk.chunk_id,
                baseline_state=sync_state,
                enqueue_ts=enqueue_ts,
            )

        return IngestResult(
            chunk_id=request.chunk.chunk_id,
            replayed=replayed,
            updated=updated,
            projection_hash=projection.projection_hash,
            sync_status=sync_state.sync_status,
            enqueued=should_enqueue,
            citation_anchor=citation_anchor,
        )

    def _plan_sync_state(
        self,
        chunk: ChunkRecord,
        projection_hash: str,
        existing: SyncStateRecord | None,
    ) -> tuple[SyncStateRecord, bool]:
        """Apply the frozen sync-state transition rules for gateway writes."""
        identity = build_evidence_identity(chunk.chunk_id)
        if existing is None:
            return (
                SyncStateRecord(
                    chunk_id=chunk.chunk_id,
                    collection_name=self.projection_recipe.collection_name,
                    point_id=identity.point_id,
                    projection_hash=projection_hash,
                    sync_status=SyncStatus.PENDING,
                ),
                True,
            )

        if existing.projection_hash == projection_hash:
            return (
                replace(
                    existing,
                    collection_name=self.projection_recipe.collection_name,
                    point_id=identity.point_id,
                    projection_hash=projection_hash,
                ),
                False,
            )

        next_status = (
            SyncStatus.STALE
            if existing.sync_status == SyncStatus.SYNCED
            else SyncStatus.PENDING
        )
        return (
            replace(
                existing,
                collection_name=self.projection_recipe.collection_name,
                point_id=identity.point_id,
                projection_hash=projection_hash,
                sync_status=next_status,
            ),
            True,
        )
