"""Transport adapters for gateway ingest payloads."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, datetime
from typing import Any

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

from .ingest_service import IngestResult


class IngestPayloadDecodeError(ValueError):
    """Raised when one incoming transport payload cannot be decoded."""


def _expect_mapping(value: Any, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise IngestPayloadDecodeError(f"{field_name} must be an object")
    return value


def _get_required(mapping: Mapping[str, Any], key: str, field_name: str) -> Any:
    if key not in mapping:
        raise IngestPayloadDecodeError(f"{field_name}.{key} is required")
    return mapping[key]


def _parse_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise IngestPayloadDecodeError(f"{field_name} must be a string")
    return value


def _parse_datetime(value: Any, field_name: str) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise IngestPayloadDecodeError(f"{field_name} must be ISO datetime") from exc
    raise IngestPayloadDecodeError(f"{field_name} must be ISO datetime")


def _parse_required_datetime(value: Any, field_name: str) -> datetime:
    parsed = _parse_datetime(value, field_name)
    if parsed is None:
        raise IngestPayloadDecodeError(f"{field_name} is required")
    return parsed


def _parse_date(value: Any, field_name: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise IngestPayloadDecodeError(f"{field_name} must be ISO date") from exc
    raise IngestPayloadDecodeError(f"{field_name} must be ISO date")


def _parse_int(value: Any, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise IngestPayloadDecodeError(f"{field_name} must be an integer")
    return value


def _parse_required_int(value: Any, field_name: str) -> int:
    parsed = _parse_int(value, field_name)
    if parsed is None:
        raise IngestPayloadDecodeError(f"{field_name} is required")
    return parsed


def _parse_float(value: Any, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IngestPayloadDecodeError(f"{field_name} must be numeric")
    return float(value)


def _parse_bool(value: Any, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise IngestPayloadDecodeError(f"{field_name} must be a boolean")


def _parse_str_list(value: Any, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise IngestPayloadDecodeError(f"{field_name} must be a string array")
    return tuple(value)


def _parse_object(value: Any, field_name: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise IngestPayloadDecodeError(f"{field_name} must be an object")
    return dict(value)


def decode_document_record(payload: Mapping[str, Any]) -> DocumentRecord:
    document = _expect_mapping(payload, "document")
    return DocumentRecord(
        doc_id=_parse_str(_get_required(document, "doc_id", "document"), "document.doc_id"),
        source_type=_parse_str(
            _get_required(document, "source_type", "document"),
            "document.source_type",
        ),
        source_family=_parse_str(
            _get_required(document, "source_family", "document"),
            "document.source_family",
        ),
        source_path=_parse_str(
            _get_required(document, "source_path", "document"),
            "document.source_path",
        ),
        observed_at=_parse_required_datetime(
            _get_required(document, "observed_at", "document"),
            "document.observed_at",
        ),
        content_hash=_parse_str(
            _get_required(document, "content_hash", "document"),
            "document.content_hash",
        ),
        ingest_status=_parse_str(
            _get_required(document, "ingest_status", "document"),
            "document.ingest_status",
        ),
        lifecycle_status=_parse_str(
            document.get("lifecycle_status", "active"),
            "document.lifecycle_status",
        ),
        external_id=document.get("external_id"),
        title=document.get("title"),
        language=document.get("language"),
        created_at=_parse_datetime(document.get("created_at"), "document.created_at"),
        published_at=_parse_datetime(document.get("published_at"), "document.published_at"),
        author=document.get("author"),
        provider=document.get("provider"),
        raw_metadata=_parse_object(document.get("raw_metadata"), "document.raw_metadata"),
    )


def decode_artifact_record(payload: Mapping[str, Any]) -> ArtifactRecord:
    artifact = _expect_mapping(payload, "artifact")
    return ArtifactRecord(
        artifact_id=_parse_str(
            _get_required(artifact, "artifact_id", "artifact"),
            "artifact.artifact_id",
        ),
        doc_id=_parse_str(_get_required(artifact, "doc_id", "artifact"), "artifact.doc_id"),
        artifact_type=_parse_str(
            _get_required(artifact, "artifact_type", "artifact"),
            "artifact.artifact_type",
        ),
        artifact_role=_parse_str(
            _get_required(artifact, "artifact_role", "artifact"),
            "artifact.artifact_role",
        ),
        format=_parse_str(_get_required(artifact, "format", "artifact"), "artifact.format"),
        path=_parse_str(_get_required(artifact, "path", "artifact"), "artifact.path"),
        content_hash=_parse_str(
            _get_required(artifact, "content_hash", "artifact"),
            "artifact.content_hash",
        ),
        status=_parse_str(_get_required(artifact, "status", "artifact"), "artifact.status"),
        mime_type=artifact.get("mime_type"),
        byte_size=_parse_int(artifact.get("byte_size"), "artifact.byte_size"),
        parser_name=artifact.get("parser_name"),
        parser_version=artifact.get("parser_version"),
        generated_at=_parse_datetime(artifact.get("generated_at"), "artifact.generated_at"),
        is_primary=_parse_bool(artifact.get("is_primary", False), "artifact.is_primary"),
        artifact_metadata=_parse_object(
            artifact.get("artifact_metadata"),
            "artifact.artifact_metadata",
        ),
    )


def decode_artifact_extraction_record(payload: Mapping[str, Any]) -> ArtifactExtractionRecord:
    extraction = _expect_mapping(payload, "artifact_extraction")
    return ArtifactExtractionRecord(
        extraction_id=_parse_str(
            _get_required(extraction, "extraction_id", "artifact_extraction"),
            "artifact_extraction.extraction_id",
        ),
        doc_id=_parse_str(
            _get_required(extraction, "doc_id", "artifact_extraction"),
            "artifact_extraction.doc_id",
        ),
        artifact_id=_parse_str(
            _get_required(extraction, "artifact_id", "artifact_extraction"),
            "artifact_extraction.artifact_id",
        ),
        extraction_version=_parse_str(
            _get_required(extraction, "extraction_version", "artifact_extraction"),
            "artifact_extraction.extraction_version",
        ),
        extractor_name=_parse_str(
            _get_required(extraction, "extractor_name", "artifact_extraction"),
            "artifact_extraction.extractor_name",
        ),
        extractor_config_hash=_parse_str(
            _get_required(extraction, "extractor_config_hash", "artifact_extraction"),
            "artifact_extraction.extractor_config_hash",
        ),
        manifest_path=_parse_str(
            _get_required(extraction, "manifest_path", "artifact_extraction"),
            "artifact_extraction.manifest_path",
        ),
        manifest_format=_parse_str(
            _get_required(extraction, "manifest_format", "artifact_extraction"),
            "artifact_extraction.manifest_format",
        ),
        manifest_hash=_parse_str(
            _get_required(extraction, "manifest_hash", "artifact_extraction"),
            "artifact_extraction.manifest_hash",
        ),
        unit_count=_parse_required_int(
            _get_required(extraction, "unit_count", "artifact_extraction"),
            "artifact_extraction.unit_count",
        ),
        status=_parse_str(
            _get_required(extraction, "status", "artifact_extraction"),
            "artifact_extraction.status",
        ),
    )


def decode_chunk_record(payload: Mapping[str, Any]) -> ChunkRecord:
    chunk = _expect_mapping(payload, "chunk")
    return ChunkRecord(
        chunk_id=_parse_str(_get_required(chunk, "chunk_id", "chunk"), "chunk.chunk_id"),
        doc_id=_parse_str(_get_required(chunk, "doc_id", "chunk"), "chunk.doc_id"),
        artifact_id=_parse_str(
            _get_required(chunk, "artifact_id", "chunk"),
            "chunk.artifact_id",
        ),
        extraction_id=_parse_str(
            _get_required(chunk, "extraction_id", "chunk"),
            "chunk.extraction_id",
        ),
        chunk_type=_parse_str(
            _get_required(chunk, "chunk_type", "chunk"),
            "chunk.chunk_type",
        ),
        chunk_version=_parse_str(
            _get_required(chunk, "chunk_version", "chunk"),
            "chunk.chunk_version",
        ),
        extraction_version=_parse_str(
            _get_required(chunk, "extraction_version", "chunk"),
            "chunk.extraction_version",
        ),
        source_type=_parse_str(
            _get_required(chunk, "source_type", "chunk"),
            "chunk.source_type",
        ),
        text=_parse_str(_get_required(chunk, "text", "chunk"), "chunk.text"),
        content_hash=_parse_str(
            _get_required(chunk, "content_hash", "chunk"),
            "chunk.content_hash",
        ),
        title=chunk.get("title"),
        section_path=_parse_str_list(chunk.get("section_path"), "chunk.section_path"),
        text_short=chunk.get("text_short"),
        page_start=_parse_int(chunk.get("page_start"), "chunk.page_start"),
        page_end=_parse_int(chunk.get("page_end"), "chunk.page_end"),
        order_index=_parse_required_int(
            _get_required(chunk, "order_index", "chunk"),
            "chunk.order_index",
        ),
        unit_start_ordinal=_parse_required_int(
            _get_required(chunk, "unit_start_ordinal", "chunk"),
            "chunk.unit_start_ordinal",
        ),
        unit_end_ordinal=_parse_required_int(
            _get_required(chunk, "unit_end_ordinal", "chunk"),
            "chunk.unit_end_ordinal",
        ),
        char_count=_parse_int(chunk.get("char_count"), "chunk.char_count"),
        token_estimate=_parse_int(chunk.get("token_estimate"), "chunk.token_estimate"),
        quality_score=_parse_float(chunk.get("quality_score"), "chunk.quality_score"),
        ocr_noise_score=_parse_float(
            chunk.get("ocr_noise_score"),
            "chunk.ocr_noise_score",
        ),
        entity_density=_parse_float(chunk.get("entity_density"), "chunk.entity_density"),
        numeric_density=_parse_float(chunk.get("numeric_density"), "chunk.numeric_density"),
        published_at=_parse_datetime(chunk.get("published_at"), "chunk.published_at"),
        is_active=_parse_bool(chunk.get("is_active", True), "chunk.is_active"),
        chunk_metadata=_parse_object(chunk.get("chunk_metadata"), "chunk.chunk_metadata"),
    )


def decode_entity_record(payload: Mapping[str, Any]) -> EntityRecord:
    entity = _expect_mapping(payload, "entity")
    return EntityRecord(
        entity_id=_parse_str(_get_required(entity, "entity_id", "entity"), "entity.entity_id"),
        entity_type=_parse_str(
            _get_required(entity, "entity_type", "entity"),
            "entity.entity_type",
        ),
        canonical_name=_parse_str(
            _get_required(entity, "canonical_name", "entity"),
            "entity.canonical_name",
        ),
        aliases=_parse_str_list(entity.get("aliases"), "entity.aliases"),
        external_keys=_parse_object(entity.get("external_keys"), "entity.external_keys"),
        status=_parse_str(entity.get("status", "active"), "entity.status"),
        entity_metadata=_parse_object(entity.get("entity_metadata"), "entity.entity_metadata"),
    )


def decode_entity_relation_record(payload: Mapping[str, Any]) -> EntityRelationRecord:
    relation = _expect_mapping(payload, "entity_relation")
    return EntityRelationRecord(
        relation_id=_parse_str(
            _get_required(relation, "relation_id", "entity_relation"),
            "entity_relation.relation_id",
        ),
        entity_id=_parse_str(
            _get_required(relation, "entity_id", "entity_relation"),
            "entity_relation.entity_id",
        ),
        subject_kind=_parse_str(
            _get_required(relation, "subject_kind", "entity_relation"),
            "entity_relation.subject_kind",
        ),
        relation_type=_parse_str(
            _get_required(relation, "relation_type", "entity_relation"),
            "entity_relation.relation_type",
        ),
        doc_id=relation.get("doc_id"),
        chunk_id=relation.get("chunk_id"),
        confidence=_parse_float(relation.get("confidence"), "entity_relation.confidence"),
        sources=_parse_str_list(relation.get("sources"), "entity_relation.sources") or ("system",),
        evidence_span=_parse_object(
            relation.get("evidence_span"),
            "entity_relation.evidence_span",
        ),
        as_of_date=_parse_date(relation.get("as_of_date"), "entity_relation.as_of_date"),
        is_primary=_parse_bool(
            relation.get("is_primary", False),
            "entity_relation.is_primary",
        ),
        relation_metadata=_parse_object(
            relation.get("relation_metadata"),
            "entity_relation.relation_metadata",
        ),
    )


def decode_request_metadata(payload: Mapping[str, Any]) -> RequestMetadata:
    metadata = _expect_mapping(payload, "request_metadata")
    return RequestMetadata(
        producer=_parse_str(
            _get_required(metadata, "producer", "request_metadata"),
            "request_metadata.producer",
        ),
        request_ts=_parse_required_datetime(
            _get_required(metadata, "request_ts", "request_metadata"),
            "request_metadata.request_ts",
        ),
        chunking_version=_parse_str(
            _get_required(metadata, "chunking_version", "request_metadata"),
            "request_metadata.chunking_version",
        ),
        producer_request_id=_parse_str(
            _get_required(metadata, "producer_request_id", "request_metadata"),
            "request_metadata.producer_request_id",
        ),
    )


def decode_chunk_push_request(payload: Mapping[str, Any]) -> ChunkPushRequest:
    """Decode one normalized push package and ignore derived transport fields."""
    entities_raw = payload.get("entities", [])
    relations_raw = payload.get("entity_relations", [])
    if not isinstance(entities_raw, list):
        raise IngestPayloadDecodeError("entities must be an array")
    if not isinstance(relations_raw, list):
        raise IngestPayloadDecodeError("entity_relations must be an array")

    return ChunkPushRequest(
        document=decode_document_record(_expect_mapping(payload.get("document"), "document")),
        artifact=decode_artifact_record(_expect_mapping(payload.get("artifact"), "artifact")),
        artifact_extraction=decode_artifact_extraction_record(
            _expect_mapping(payload.get("artifact_extraction"), "artifact_extraction")
        ),
        chunk=decode_chunk_record(_expect_mapping(payload.get("chunk"), "chunk")),
        entities=tuple(
            decode_entity_record(_expect_mapping(item, "entities[]"))
            for item in entities_raw
        ),
        entity_relations=tuple(
            decode_entity_relation_record(_expect_mapping(item, "entity_relations[]"))
            for item in relations_raw
        ),
        request_metadata=decode_request_metadata(
            _expect_mapping(payload.get("request_metadata"), "request_metadata")
        ),
    )


def _encode_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_encode_value(item) for item in value]
    if isinstance(value, list):
        return [_encode_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _encode_value(val) for key, val in value.items()}
    return value


def encode_chunk_push_request(request: ChunkPushRequest) -> dict[str, Any]:
    """Encode one normalized push package into transport-safe JSON data."""

    return _encode_value(asdict(request))


def encode_ingest_result(result: IngestResult) -> dict[str, Any]:
    """Encode one ingest service result to a transport-safe response body."""
    return {
        "chunk_id": result.chunk_id,
        "replayed": result.replayed,
        "updated": result.updated,
        "projection_hash": result.projection_hash,
        "sync_status": result.sync_status.value,
        "enqueued": result.enqueued,
        "citation_anchor": dict(result.citation_anchor),
    }
