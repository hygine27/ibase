"""Application-layer ingest validators for gateway writes."""

from __future__ import annotations

from typing import Iterable

from ibase.contracts.ingest import ChunkPushRequest


class IngestValidationError(ValueError):
    """Raised when an ingest request violates a frozen application contract."""


def validate_ingest_request(
    request: ChunkPushRequest,
    *,
    existing_entity_ids: Iterable[str] = (),
) -> None:
    """Validate one normalized chunk push before any truth write happens."""
    errors: list[str] = []
    known_entity_ids = set(existing_entity_ids)
    request_entity_ids = {entity.entity_id for entity in request.entities}

    if request.artifact.doc_id != request.document.doc_id:
        errors.append("artifact.doc_id must match document.doc_id")
    if request.artifact_extraction.doc_id != request.document.doc_id:
        errors.append("artifact_extraction.doc_id must match document.doc_id")
    if request.chunk.doc_id != request.document.doc_id:
        errors.append("chunk.doc_id must match document.doc_id")

    if request.artifact_extraction.artifact_id != request.artifact.artifact_id:
        errors.append("artifact_extraction.artifact_id must match artifact.artifact_id")
    if request.chunk.artifact_id != request.artifact.artifact_id:
        errors.append("chunk.artifact_id must match artifact.artifact_id")
    if request.chunk.extraction_id != request.artifact_extraction.extraction_id:
        errors.append("chunk.extraction_id must match artifact_extraction.extraction_id")
    if request.chunk.extraction_version != request.artifact_extraction.extraction_version:
        errors.append(
            "chunk.extraction_version must match artifact_extraction.extraction_version"
        )
    if request.chunk.source_type != request.document.source_type:
        errors.append("chunk.source_type must match document.source_type")

    if request.chunk.page_start is not None and request.chunk.page_start < 1:
        errors.append("chunk.page_start must be >= 1 when present")
    if request.chunk.page_end is not None and request.chunk.page_end < 1:
        errors.append("chunk.page_end must be >= 1 when present")
    if (
        request.chunk.page_start is not None
        and request.chunk.page_end is not None
        and request.chunk.page_end < request.chunk.page_start
    ):
        errors.append("chunk.page_end must be >= chunk.page_start")
    if request.chunk.unit_end_ordinal < request.chunk.unit_start_ordinal:
        errors.append("chunk.unit_end_ordinal must be >= chunk.unit_start_ordinal")

    for relation in request.entity_relations:
        if relation.subject_kind == "document":
            if relation.doc_id != request.document.doc_id or relation.chunk_id is not None:
                errors.append(
                    f"document relation {relation.relation_id} must only reference doc_id"
                )
        elif relation.subject_kind == "chunk":
            if relation.chunk_id != request.chunk.chunk_id or relation.doc_id is not None:
                errors.append(
                    f"chunk relation {relation.relation_id} must only reference chunk_id"
                )
        else:
            errors.append(
                f"relation {relation.relation_id} has unsupported subject_kind"
            )

        if relation.entity_id not in request_entity_ids and relation.entity_id not in known_entity_ids:
            errors.append(
                f"relation {relation.relation_id} references unknown entity_id {relation.entity_id}"
            )

    if errors:
        raise IngestValidationError("; ".join(errors))
