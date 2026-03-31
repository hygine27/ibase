"""psycopg-backed PostgreSQL ingest adapters."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from ibase.contracts.ingest import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkRecord,
    DocumentRecord,
    EntityRecord,
    EntityRelationRecord,
    JsonValue,
)
from ibase.domain import (
    PipelineRunRecord,
    PipelineRunStage,
    PipelineRunStatus,
    SyncStateRecord,
    SyncStatus,
)
from ibase.shared import utc_now

from .repositories import IngestRepository, StoredChunk


class MissingPostgresDependencyError(ImportError):
    """Raised when service-side PostgreSQL dependencies are unavailable."""


def _import_psycopg() -> tuple[Any, Any, Callable[[Any], Any]]:
    try:
        import psycopg
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
    except ImportError as exc:
        raise MissingPostgresDependencyError(
            "psycopg is required for the iBase PostgreSQL adapter; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return psycopg, dict_row, Jsonb


def _as_object(value: Any) -> dict[str, JsonValue]:
    if not isinstance(value, Mapping):
        return {}
    return dict(value)


def _as_text_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    return tuple(value)


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _map_document_row(row: Mapping[str, Any]) -> DocumentRecord:
    return DocumentRecord(
        doc_id=row["doc_id"],
        source_type=row["source_type"],
        source_family=row["source_family"],
        source_path=row["source_path"],
        observed_at=row["observed_at"],
        content_hash=row["content_hash"],
        ingest_status=row["ingest_status"],
        lifecycle_status=row["lifecycle_status"],
        external_id=row["external_id"],
        title=row["title"],
        language=row["language"],
        created_at=row["created_at"],
        published_at=row["published_at"],
        author=row["author"],
        provider=row["provider"],
        raw_metadata=_as_object(row["raw_metadata"]),
    )


def _map_artifact_extraction_row(row: Mapping[str, Any]) -> ArtifactExtractionRecord:
    return ArtifactExtractionRecord(
        extraction_id=row["extraction_id"],
        doc_id=row["doc_id"],
        artifact_id=row["artifact_id"],
        extraction_version=row["extraction_version"],
        extractor_name=row["extractor_name"],
        extractor_config_hash=row["extractor_config_hash"],
        manifest_path=row["manifest_path"],
        manifest_format=row["manifest_format"],
        manifest_hash=row["manifest_hash"],
        unit_count=row["unit_count"],
        status=row["status"],
    )


def _map_chunk_row(row: Mapping[str, Any]) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=row["chunk_id"],
        doc_id=row["doc_id"],
        artifact_id=row["artifact_id"],
        extraction_id=row["extraction_id"],
        chunk_type=row["chunk_type"],
        chunk_version=row["chunk_version"],
        extraction_version=row["extraction_version"],
        source_type=row["source_type"],
        text=row["text"],
        content_hash=row["content_hash"],
        title=row["title"],
        section_path=_as_text_tuple(row["section_path"]),
        text_short=row["text_short"],
        page_start=row["page_start"],
        page_end=row["page_end"],
        order_index=row["order_index"],
        unit_start_ordinal=row["unit_start_ordinal"],
        unit_end_ordinal=row["unit_end_ordinal"],
        char_count=row["char_count"],
        token_estimate=row["token_estimate"],
        quality_score=_as_float(row["quality_score"]),
        ocr_noise_score=_as_float(row["ocr_noise_score"]),
        entity_density=_as_float(row["entity_density"]),
        numeric_density=_as_float(row["numeric_density"]),
        published_at=row["published_at"],
        is_active=row["is_active"],
        chunk_metadata=_as_object(row["chunk_metadata"]),
    )


def _map_entity_row(row: Mapping[str, Any]) -> EntityRecord:
    return EntityRecord(
        entity_id=row["entity_id"],
        entity_type=row["entity_type"],
        canonical_name=row["canonical_name"],
        aliases=_as_text_tuple(row["aliases"]),
        external_keys=_as_object(row["external_keys"]),
        status=row["status"],
        entity_metadata=_as_object(row["entity_metadata"]),
    )


def _map_entity_relation_row(row: Mapping[str, Any]) -> EntityRelationRecord:
    return EntityRelationRecord(
        relation_id=row["relation_id"],
        entity_id=row["entity_id"],
        subject_kind=row["subject_kind"],
        relation_type=row["relation_type"],
        doc_id=row["doc_id"],
        chunk_id=row["chunk_id"],
        confidence=_as_float(row["confidence"]),
        sources=_as_text_tuple(row["sources"]),
        evidence_span=_as_object(row["evidence_span"]),
        as_of_date=row["as_of_date"],
        is_primary=row["is_primary"],
        relation_metadata=_as_object(row["relation_metadata"]),
    )


def _map_sync_state_row(row: Mapping[str, Any]) -> SyncStateRecord:
    return SyncStateRecord(
        chunk_id=row["chunk_id"],
        collection_name=row["collection_name"],
        point_id=str(row["point_id"]),
        projection_hash=row["projection_hash"],
        synced_projection_hash=row["synced_projection_hash"],
        synced_chunk_version=row["synced_chunk_version"],
        synced_dense_model=row["synced_dense_model"],
        synced_sparse_model=row["synced_sparse_model"],
        sync_status=SyncStatus(row["sync_status"]),
        lock_version=row["lock_version"],
        retry_count=row["retry_count"],
        syncing_started_at=row["syncing_started_at"],
        last_enqueued_at=row["last_enqueued_at"],
        last_attempted_at=row["last_attempted_at"],
        last_synced_at=row["last_synced_at"],
        last_error_code=row["last_error_code"],
        last_error_message=row["last_error_message"],
    )


def _map_pipeline_run_row(row: Mapping[str, Any]) -> PipelineRunRecord:
    return PipelineRunRecord(
        run_id=row["run_id"],
        doc_id=row["doc_id"],
        artifact_id=row["artifact_id"],
        extraction_id=row["extraction_id"],
        chunk_id=row["chunk_id"],
        stage=PipelineRunStage(row["stage"]),
        trigger_source=row["trigger_source"],
        status=PipelineRunStatus(row["status"]),
        input_version=row["input_version"],
        output_version=row["output_version"],
        job_payload=_as_object(row["job_payload"]),
        error_code=row["error_code"],
        error_message=row["error_message"],
        queued_at=row["queued_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


@dataclass
class PsycopgIngestRepository:
    """PostgreSQL repository used by the service-side gateway."""

    connection: Any
    jsonb_factory: Callable[[Any], Any]
    clock: Callable[[], datetime] = utc_now

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        cursor = self.connection.execute(
            """
            select
                doc_id,
                source_type,
                source_family,
                external_id,
                title,
                language,
                source_path,
                created_at,
                observed_at,
                published_at,
                author,
                provider,
                content_hash,
                ingest_status,
                lifecycle_status,
                raw_metadata
            from public.documents
            where doc_id = %s
            """,
            (doc_id,),
        )
        row = cursor.fetchone()
        return None if row is None else _map_document_row(row)

    def upsert_document(self, record: DocumentRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.documents (
                doc_id,
                source_type,
                source_family,
                external_id,
                title,
                language,
                source_path,
                created_at,
                observed_at,
                published_at,
                author,
                provider,
                content_hash,
                ingest_status,
                lifecycle_status,
                raw_metadata,
                created_ts,
                updated_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (doc_id) do update
            set
                source_type = excluded.source_type,
                source_family = excluded.source_family,
                external_id = excluded.external_id,
                title = excluded.title,
                language = excluded.language,
                source_path = excluded.source_path,
                created_at = excluded.created_at,
                observed_at = excluded.observed_at,
                published_at = excluded.published_at,
                author = excluded.author,
                provider = excluded.provider,
                content_hash = excluded.content_hash,
                ingest_status = excluded.ingest_status,
                lifecycle_status = excluded.lifecycle_status,
                raw_metadata = excluded.raw_metadata,
                updated_ts = excluded.updated_ts
            """,
            (
                record.doc_id,
                record.source_type,
                record.source_family,
                record.external_id,
                record.title,
                record.language,
                record.source_path,
                record.created_at,
                record.observed_at,
                record.published_at,
                record.author,
                record.provider,
                record.content_hash,
                record.ingest_status,
                record.lifecycle_status,
                self.jsonb_factory(record.raw_metadata),
                now_ts,
                now_ts,
            ),
        )

    def upsert_artifact(self, record: ArtifactRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.artifacts (
                artifact_id,
                doc_id,
                artifact_type,
                artifact_role,
                format,
                path,
                mime_type,
                content_hash,
                byte_size,
                parser_name,
                parser_version,
                generated_at,
                is_primary,
                status,
                artifact_metadata,
                created_ts,
                updated_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (artifact_id) do update
            set
                doc_id = excluded.doc_id,
                artifact_type = excluded.artifact_type,
                artifact_role = excluded.artifact_role,
                format = excluded.format,
                path = excluded.path,
                mime_type = excluded.mime_type,
                content_hash = excluded.content_hash,
                byte_size = excluded.byte_size,
                parser_name = excluded.parser_name,
                parser_version = excluded.parser_version,
                generated_at = excluded.generated_at,
                is_primary = excluded.is_primary,
                status = excluded.status,
                artifact_metadata = excluded.artifact_metadata,
                updated_ts = excluded.updated_ts
            """,
            (
                record.artifact_id,
                record.doc_id,
                record.artifact_type,
                record.artifact_role,
                record.format,
                record.path,
                record.mime_type,
                record.content_hash,
                record.byte_size,
                record.parser_name,
                record.parser_version,
                record.generated_at,
                record.is_primary,
                record.status,
                self.jsonb_factory(record.artifact_metadata),
                now_ts,
                now_ts,
            ),
        )

    def upsert_artifact_extraction(self, record: ArtifactExtractionRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.artifact_extractions (
                extraction_id,
                doc_id,
                artifact_id,
                extraction_version,
                extractor_name,
                extractor_config_hash,
                manifest_path,
                manifest_format,
                manifest_hash,
                unit_count,
                status,
                created_ts,
                updated_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (extraction_id) do update
            set
                doc_id = excluded.doc_id,
                artifact_id = excluded.artifact_id,
                extraction_version = excluded.extraction_version,
                extractor_name = excluded.extractor_name,
                extractor_config_hash = excluded.extractor_config_hash,
                manifest_path = excluded.manifest_path,
                manifest_format = excluded.manifest_format,
                manifest_hash = excluded.manifest_hash,
                unit_count = excluded.unit_count,
                status = excluded.status,
                updated_ts = excluded.updated_ts
            """,
            (
                record.extraction_id,
                record.doc_id,
                record.artifact_id,
                record.extraction_version,
                record.extractor_name,
                record.extractor_config_hash,
                record.manifest_path,
                record.manifest_format,
                record.manifest_hash,
                record.unit_count,
                record.status,
                now_ts,
                now_ts,
            ),
        )

    def get_chunk(self, chunk_id: str) -> ChunkRecord | None:
        stored = self.get_stored_chunk(chunk_id)
        return None if stored is None else stored.record

    def get_stored_chunk(self, chunk_id: str) -> StoredChunk | None:
        cursor = self.connection.execute(
            """
            select
                chunk_id,
                doc_id,
                artifact_id,
                extraction_id,
                chunk_type,
                chunk_version,
                extraction_version,
                source_type,
                title,
                section_path,
                text,
                text_short,
                page_start,
                page_end,
                order_index,
                unit_start_ordinal,
                unit_end_ordinal,
                citation_anchor,
                content_hash,
                char_count,
                token_estimate,
                quality_score,
                ocr_noise_score,
                entity_density,
                numeric_density,
                published_at,
                is_active,
                chunk_metadata
            from public.chunks
            where chunk_id = %s
            """,
            (chunk_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return StoredChunk(
            record=_map_chunk_row(row),
            citation_anchor=_as_object(row["citation_anchor"]),
        )

    def upsert_chunk(
        self,
        record: ChunkRecord,
        citation_anchor: dict[str, JsonValue],
    ) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.chunks (
                chunk_id,
                doc_id,
                artifact_id,
                extraction_id,
                chunk_type,
                chunk_version,
                extraction_version,
                source_type,
                title,
                section_path,
                text,
                text_short,
                page_start,
                page_end,
                order_index,
                unit_start_ordinal,
                unit_end_ordinal,
                citation_anchor,
                content_hash,
                char_count,
                token_estimate,
                quality_score,
                ocr_noise_score,
                entity_density,
                numeric_density,
                published_at,
                is_active,
                chunk_metadata,
                created_ts,
                updated_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (chunk_id) do update
            set
                doc_id = excluded.doc_id,
                artifact_id = excluded.artifact_id,
                extraction_id = excluded.extraction_id,
                chunk_type = excluded.chunk_type,
                chunk_version = excluded.chunk_version,
                extraction_version = excluded.extraction_version,
                source_type = excluded.source_type,
                title = excluded.title,
                section_path = excluded.section_path,
                text = excluded.text,
                text_short = excluded.text_short,
                page_start = excluded.page_start,
                page_end = excluded.page_end,
                order_index = excluded.order_index,
                unit_start_ordinal = excluded.unit_start_ordinal,
                unit_end_ordinal = excluded.unit_end_ordinal,
                citation_anchor = excluded.citation_anchor,
                content_hash = excluded.content_hash,
                char_count = excluded.char_count,
                token_estimate = excluded.token_estimate,
                quality_score = excluded.quality_score,
                ocr_noise_score = excluded.ocr_noise_score,
                entity_density = excluded.entity_density,
                numeric_density = excluded.numeric_density,
                published_at = excluded.published_at,
                is_active = excluded.is_active,
                chunk_metadata = excluded.chunk_metadata,
                updated_ts = excluded.updated_ts
            """,
            (
                record.chunk_id,
                record.doc_id,
                record.artifact_id,
                record.extraction_id,
                record.chunk_type,
                record.chunk_version,
                record.extraction_version,
                record.source_type,
                record.title,
                list(record.section_path),
                record.text,
                record.text_short,
                record.page_start,
                record.page_end,
                record.order_index,
                record.unit_start_ordinal,
                record.unit_end_ordinal,
                self.jsonb_factory(citation_anchor),
                record.content_hash,
                record.char_count,
                record.token_estimate,
                record.quality_score,
                record.ocr_noise_score,
                record.entity_density,
                record.numeric_density,
                record.published_at,
                record.is_active,
                self.jsonb_factory(record.chunk_metadata),
                now_ts,
                now_ts,
            ),
        )

    def get_entity(self, entity_id: str) -> EntityRecord | None:
        cursor = self.connection.execute(
            """
            select
                entity_id,
                entity_type,
                canonical_name,
                aliases,
                external_keys,
                status,
                entity_metadata
            from public.entities
            where entity_id = %s
            """,
            (entity_id,),
        )
        row = cursor.fetchone()
        return None if row is None else _map_entity_row(row)

    def upsert_entity(self, record: EntityRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.entities (
                entity_id,
                entity_type,
                canonical_name,
                aliases,
                external_keys,
                status,
                entity_metadata,
                created_ts,
                updated_ts
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (entity_id) do update
            set
                entity_type = excluded.entity_type,
                canonical_name = excluded.canonical_name,
                aliases = excluded.aliases,
                external_keys = excluded.external_keys,
                status = excluded.status,
                entity_metadata = excluded.entity_metadata,
                updated_ts = excluded.updated_ts
            """,
            (
                record.entity_id,
                record.entity_type,
                record.canonical_name,
                list(record.aliases),
                self.jsonb_factory(record.external_keys),
                record.status,
                self.jsonb_factory(record.entity_metadata),
                now_ts,
                now_ts,
            ),
        )

    def find_entity_relation(
        self,
        relation: EntityRelationRecord,
    ) -> EntityRelationRecord | None:
        cursor = self.connection.execute(
            """
            select
                relation_id,
                entity_id,
                doc_id,
                chunk_id,
                subject_kind,
                relation_type,
                confidence,
                sources,
                evidence_span,
                as_of_date,
                is_primary,
                relation_metadata
            from public.entity_relations
            where
                subject_kind = %s
                and doc_id is not distinct from %s
                and chunk_id is not distinct from %s
                and entity_id = %s
                and relation_type = %s
                and as_of_date is not distinct from %s
            limit 1
            """,
            (
                relation.subject_kind,
                relation.doc_id,
                relation.chunk_id,
                relation.entity_id,
                relation.relation_type,
                relation.as_of_date,
            ),
        )
        row = cursor.fetchone()
        return None if row is None else _map_entity_relation_row(row)

    def upsert_entity_relation(self, record: EntityRelationRecord) -> None:
        existing = self.find_entity_relation(record)
        now_ts = self.clock()
        if existing is None:
            self.connection.execute(
                """
                insert into public.entity_relations (
                    relation_id,
                    entity_id,
                    doc_id,
                    chunk_id,
                    subject_kind,
                    relation_type,
                    confidence,
                    sources,
                    evidence_span,
                    as_of_date,
                    is_primary,
                    relation_metadata,
                    created_ts,
                    updated_ts
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    record.relation_id,
                    record.entity_id,
                    record.doc_id,
                    record.chunk_id,
                    record.subject_kind,
                    record.relation_type,
                    record.confidence,
                    list(record.sources),
                    self.jsonb_factory(record.evidence_span),
                    record.as_of_date,
                    record.is_primary,
                    self.jsonb_factory(record.relation_metadata),
                    now_ts,
                    now_ts,
                ),
            )
            return

        self.connection.execute(
            """
            update public.entity_relations
            set
                entity_id = %s,
                doc_id = %s,
                chunk_id = %s,
                subject_kind = %s,
                relation_type = %s,
                confidence = %s,
                sources = %s,
                evidence_span = %s,
                as_of_date = %s,
                is_primary = %s,
                relation_metadata = %s,
                updated_ts = %s
            where relation_id = %s
            """,
            (
                record.entity_id,
                record.doc_id,
                record.chunk_id,
                record.subject_kind,
                record.relation_type,
                record.confidence,
                list(record.sources),
                self.jsonb_factory(record.evidence_span),
                record.as_of_date,
                record.is_primary,
                self.jsonb_factory(record.relation_metadata),
                now_ts,
                record.relation_id,
            ),
        )

    def list_chunk_entity_relations(
        self,
        chunk_id: str,
    ) -> tuple[EntityRelationRecord, ...]:
        cursor = self.connection.execute(
            """
            select
                relation_id,
                entity_id,
                doc_id,
                chunk_id,
                subject_kind,
                relation_type,
                confidence,
                sources,
                evidence_span,
                as_of_date,
                is_primary,
                relation_metadata
            from public.entity_relations
            where chunk_id = %s
            order by relation_id
            """,
            (chunk_id,),
        )
        return tuple(_map_entity_relation_row(row) for row in cursor.fetchall())

    def get_sync_state(self, chunk_id: str) -> SyncStateRecord | None:
        cursor = self.connection.execute(
            """
            select
                chunk_id,
                collection_name,
                point_id,
                projection_hash,
                synced_projection_hash,
                synced_chunk_version,
                synced_dense_model,
                synced_sparse_model,
                sync_status,
                lock_version,
                retry_count,
                syncing_started_at,
                last_enqueued_at,
                last_attempted_at,
                last_synced_at,
                last_error_code,
                last_error_message
            from public.qdrant_sync_state
            where chunk_id = %s
            """,
            (chunk_id,),
        )
        row = cursor.fetchone()
        return None if row is None else _map_sync_state_row(row)

    def upsert_sync_state(self, record: SyncStateRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.qdrant_sync_state (
                chunk_id,
                collection_name,
                point_id,
                projection_hash,
                synced_projection_hash,
                synced_chunk_version,
                synced_dense_model,
                synced_sparse_model,
                sync_status,
                lock_version,
                retry_count,
                syncing_started_at,
                last_enqueued_at,
                last_attempted_at,
                last_synced_at,
                last_error_code,
                last_error_message,
                created_ts,
                updated_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (chunk_id) do update
            set
                collection_name = excluded.collection_name,
                point_id = excluded.point_id,
                projection_hash = excluded.projection_hash,
                synced_projection_hash = excluded.synced_projection_hash,
                synced_chunk_version = excluded.synced_chunk_version,
                synced_dense_model = excluded.synced_dense_model,
                synced_sparse_model = excluded.synced_sparse_model,
                sync_status = excluded.sync_status,
                lock_version = excluded.lock_version,
                retry_count = excluded.retry_count,
                syncing_started_at = excluded.syncing_started_at,
                last_enqueued_at = excluded.last_enqueued_at,
                last_attempted_at = excluded.last_attempted_at,
                last_synced_at = excluded.last_synced_at,
                last_error_code = excluded.last_error_code,
                last_error_message = excluded.last_error_message,
                updated_ts = excluded.updated_ts
            """,
            (
                record.chunk_id,
                record.collection_name,
                record.point_id,
                record.projection_hash,
                record.synced_projection_hash,
                record.synced_chunk_version,
                record.synced_dense_model,
                record.synced_sparse_model,
                record.sync_status,
                record.lock_version,
                record.retry_count,
                record.syncing_started_at,
                record.last_enqueued_at,
                record.last_attempted_at,
                record.last_synced_at,
                record.last_error_code,
                record.last_error_message,
                now_ts,
                now_ts,
            ),
        )

    def put_sync_state_if_version(
        self,
        record: SyncStateRecord,
        *,
        expected_lock_version: int,
        expected_status: SyncStatus,
    ) -> bool:
        now_ts = self.clock()
        cursor = self.connection.execute(
            """
            update public.qdrant_sync_state
            set
                collection_name = %s,
                point_id = %s,
                projection_hash = %s,
                synced_projection_hash = %s,
                synced_chunk_version = %s,
                synced_dense_model = %s,
                synced_sparse_model = %s,
                sync_status = %s,
                lock_version = %s,
                retry_count = %s,
                syncing_started_at = %s,
                last_enqueued_at = %s,
                last_attempted_at = %s,
                last_synced_at = %s,
                last_error_code = %s,
                last_error_message = %s,
                updated_ts = %s
            where
                chunk_id = %s
                and lock_version = %s
                and sync_status = %s
            returning chunk_id
            """,
            (
                record.collection_name,
                record.point_id,
                record.projection_hash,
                record.synced_projection_hash,
                record.synced_chunk_version,
                record.synced_dense_model,
                record.synced_sparse_model,
                record.sync_status,
                record.lock_version,
                record.retry_count,
                record.syncing_started_at,
                record.last_enqueued_at,
                record.last_attempted_at,
                record.last_synced_at,
                record.last_error_code,
                record.last_error_message,
                now_ts,
                record.chunk_id,
                expected_lock_version,
                expected_status,
            ),
        )
        return cursor.fetchone() is not None

    def get_pipeline_run(self, run_id: str) -> PipelineRunRecord | None:
        cursor = self.connection.execute(
            """
            select
                run_id,
                doc_id,
                artifact_id,
                extraction_id,
                chunk_id,
                stage,
                trigger_source,
                status,
                input_version,
                output_version,
                job_payload,
                error_code,
                error_message,
                queued_at,
                started_at,
                finished_at
            from public.pipeline_runs
            where run_id = %s
            """,
            (run_id,),
        )
        row = cursor.fetchone()
        return None if row is None else _map_pipeline_run_row(row)

    def upsert_pipeline_run(self, record: PipelineRunRecord) -> None:
        now_ts = self.clock()
        self.connection.execute(
            """
            insert into public.pipeline_runs (
                run_id,
                doc_id,
                artifact_id,
                extraction_id,
                chunk_id,
                stage,
                trigger_source,
                status,
                input_version,
                output_version,
                job_payload,
                error_code,
                error_message,
                queued_at,
                started_at,
                finished_at,
                created_ts
            )
            values (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            on conflict (run_id) do update
            set
                doc_id = excluded.doc_id,
                artifact_id = excluded.artifact_id,
                extraction_id = excluded.extraction_id,
                chunk_id = excluded.chunk_id,
                stage = excluded.stage,
                trigger_source = excluded.trigger_source,
                status = excluded.status,
                input_version = excluded.input_version,
                output_version = excluded.output_version,
                job_payload = excluded.job_payload,
                error_code = excluded.error_code,
                error_message = excluded.error_message,
                queued_at = excluded.queued_at,
                started_at = excluded.started_at,
                finished_at = excluded.finished_at
            """,
            (
                record.run_id,
                record.doc_id,
                record.artifact_id,
                record.extraction_id,
                record.chunk_id,
                record.stage.value,
                record.trigger_source,
                record.status.value,
                record.input_version,
                record.output_version,
                self.jsonb_factory(record.job_payload),
                record.error_code,
                record.error_message,
                record.queued_at,
                record.started_at,
                record.finished_at,
                now_ts,
            ),
        )

    def find_latest_running_pipeline_run(
        self,
        chunk_id: str,
        *,
        stage: PipelineRunStage,
    ) -> PipelineRunRecord | None:
        cursor = self.connection.execute(
            """
            select
                run_id,
                doc_id,
                artifact_id,
                extraction_id,
                chunk_id,
                stage,
                trigger_source,
                status,
                input_version,
                output_version,
                job_payload,
                error_code,
                error_message,
                queued_at,
                started_at,
                finished_at
            from public.pipeline_runs
            where
                chunk_id = %s
                and stage = %s
                and status = %s
            order by started_at desc nulls last, created_ts desc
            limit 1
            """,
            (
                chunk_id,
                stage.value,
                PipelineRunStatus.RUNNING.value,
            ),
        )
        row = cursor.fetchone()
        return None if row is None else _map_pipeline_run_row(row)

    def list_timed_out_sync_states(
        self,
        *,
        started_before: datetime,
        limit: int,
    ) -> tuple[SyncStateRecord, ...]:
        cursor = self.connection.execute(
            """
            select
                chunk_id,
                collection_name,
                point_id,
                projection_hash,
                synced_projection_hash,
                synced_chunk_version,
                synced_dense_model,
                synced_sparse_model,
                sync_status,
                lock_version,
                retry_count,
                syncing_started_at,
                last_enqueued_at,
                last_attempted_at,
                last_synced_at,
                last_error_code,
                last_error_message
            from public.qdrant_sync_state
            where
                sync_status = %s
                and syncing_started_at is not null
                and syncing_started_at < %s
            order by syncing_started_at asc
            limit %s
            """,
            (
                SyncStatus.SYNCING.value,
                started_before,
                limit,
            ),
        )
        return tuple(_map_sync_state_row(row) for row in cursor.fetchall())

    def list_recent_chunk_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        cursor = self.connection.execute(
            """
            select chunk_id
            from public.chunks
            where updated_ts >= %s
            order by updated_ts desc
            limit %s
            """,
            (
                updated_since,
                limit,
            ),
        )
        return tuple(row["chunk_id"] for row in cursor.fetchall())

    def list_recent_sync_state_ids(
        self,
        *,
        updated_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        cursor = self.connection.execute(
            """
            select chunk_id
            from public.qdrant_sync_state
            where updated_ts >= %s
            order by updated_ts desc
            limit %s
            """,
            (
                updated_since,
                limit,
            ),
        )
        return tuple(row["chunk_id"] for row in cursor.fetchall())

    def list_recently_synced_chunk_ids(
        self,
        *,
        synced_since: datetime,
        limit: int,
    ) -> tuple[str, ...]:
        cursor = self.connection.execute(
            """
            select chunk_id
            from public.qdrant_sync_state
            where
                sync_status = %s
                and last_synced_at is not null
                and last_synced_at >= %s
            order by last_synced_at desc
            limit %s
            """,
            (
                SyncStatus.SYNCED.value,
                synced_since,
                limit,
            ),
        )
        return tuple(row["chunk_id"] for row in cursor.fetchall())


@dataclass
class PsycopgIngestUnitOfWork:
    """Unit of work backed by one psycopg connection."""

    connection_factory: Callable[[], Any]
    jsonb_factory: Callable[[Any], Any]
    clock: Callable[[], datetime] = utc_now
    connection: Any | None = None
    repository: IngestRepository | None = None
    _committed: bool = False

    def __enter__(self) -> "PsycopgIngestUnitOfWork":
        self.connection = self.connection_factory()
        self.repository = PsycopgIngestRepository(
            connection=self.connection,
            jsonb_factory=self.jsonb_factory,
            clock=self.clock,
        )
        self._committed = False
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.connection is None:
            return
        if exc_type is not None or not self._committed:
            self.rollback()
        self.connection.close()
        self.connection = None
        self.repository = None

    def commit(self) -> None:
        if self.connection is None:
            raise RuntimeError("unit of work has not been entered")
        self.connection.commit()
        self._committed = True

    def rollback(self) -> None:
        if self.connection is None:
            return
        self.connection.rollback()
        self._committed = False


def build_psycopg_unit_of_work_factory(
    database_url: str,
    *,
    clock: Callable[[], datetime] = utc_now,
    connection_factory: Callable[[], Any] | None = None,
    jsonb_factory: Callable[[Any], Any] | None = None,
) -> Callable[[], PsycopgIngestUnitOfWork]:
    """Build a unit-of-work factory for remote PostgreSQL deployment."""

    if connection_factory is None or jsonb_factory is None:
        psycopg, dict_row, imported_jsonb_factory = _import_psycopg()
        if connection_factory is None:
            connection_factory = lambda: psycopg.connect(
                database_url,
                autocommit=False,
                row_factory=dict_row,
            )
        if jsonb_factory is None:
            jsonb_factory = imported_jsonb_factory

    def factory() -> PsycopgIngestUnitOfWork:
        return PsycopgIngestUnitOfWork(
            connection_factory=connection_factory,
            jsonb_factory=jsonb_factory,
            clock=clock,
        )

    return factory
