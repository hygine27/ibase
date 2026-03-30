"""Ingest-side contracts shared by upstream and gateway."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Mapping


JsonValue = Any


def _as_tuple(values: Iterable[str] | None) -> tuple[str, ...]:
    return tuple(values or ())


def _as_dict(values: Mapping[str, JsonValue] | None) -> dict[str, JsonValue]:
    return dict(values or {})


@dataclass(frozen=True)
class DocumentRecord:
    doc_id: str
    source_type: str
    source_family: str
    source_path: str
    observed_at: datetime
    content_hash: str
    ingest_status: str
    lifecycle_status: str = "active"
    external_id: str | None = None
    title: str | None = None
    language: str | None = None
    created_at: datetime | None = None
    published_at: datetime | None = None
    author: str | None = None
    provider: str | None = None
    raw_metadata: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "raw_metadata", _as_dict(self.raw_metadata))


@dataclass(frozen=True)
class ArtifactRecord:
    artifact_id: str
    doc_id: str
    artifact_type: str
    artifact_role: str
    format: str
    path: str
    content_hash: str
    status: str
    mime_type: str | None = None
    byte_size: int | None = None
    parser_name: str | None = None
    parser_version: str | None = None
    generated_at: datetime | None = None
    is_primary: bool = False
    artifact_metadata: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "artifact_metadata", _as_dict(self.artifact_metadata))


@dataclass(frozen=True)
class ArtifactExtractionRecord:
    extraction_id: str
    doc_id: str
    artifact_id: str
    extraction_version: str
    extractor_name: str
    extractor_config_hash: str
    manifest_path: str
    manifest_format: str
    manifest_hash: str
    unit_count: int
    status: str


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    doc_id: str
    artifact_id: str
    extraction_id: str
    chunk_type: str
    chunk_version: str
    extraction_version: str
    source_type: str
    text: str
    content_hash: str
    title: str | None = None
    section_path: tuple[str, ...] = ()
    text_short: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    order_index: int = 0
    unit_start_ordinal: int = 0
    unit_end_ordinal: int = 0
    char_count: int | None = None
    token_estimate: int | None = None
    quality_score: float | None = None
    ocr_noise_score: float | None = None
    entity_density: float | None = None
    numeric_density: float | None = None
    published_at: datetime | None = None
    is_active: bool = True
    chunk_metadata: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "section_path", _as_tuple(self.section_path))
        object.__setattr__(self, "chunk_metadata", _as_dict(self.chunk_metadata))


@dataclass(frozen=True)
class EntityRecord:
    entity_id: str
    entity_type: str
    canonical_name: str
    aliases: tuple[str, ...] = ()
    external_keys: dict[str, JsonValue] = field(default_factory=dict)
    status: str = "active"
    entity_metadata: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", _as_tuple(self.aliases))
        object.__setattr__(self, "external_keys", _as_dict(self.external_keys))
        object.__setattr__(self, "entity_metadata", _as_dict(self.entity_metadata))


@dataclass(frozen=True)
class EntityRelationRecord:
    relation_id: str
    entity_id: str
    subject_kind: str
    relation_type: str
    doc_id: str | None = None
    chunk_id: str | None = None
    confidence: float | None = None
    sources: tuple[str, ...] = ("system",)
    evidence_span: dict[str, JsonValue] = field(default_factory=dict)
    as_of_date: date | None = None
    is_primary: bool = False
    relation_metadata: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "sources", _as_tuple(self.sources))
        object.__setattr__(self, "evidence_span", _as_dict(self.evidence_span))
        object.__setattr__(self, "relation_metadata", _as_dict(self.relation_metadata))


@dataclass(frozen=True)
class RequestMetadata:
    producer: str
    request_ts: datetime
    chunking_version: str
    producer_request_id: str


@dataclass(frozen=True)
class ChunkPushRequest:
    document: DocumentRecord
    artifact: ArtifactRecord
    artifact_extraction: ArtifactExtractionRecord
    chunk: ChunkRecord
    entities: tuple[EntityRecord, ...] = ()
    entity_relations: tuple[EntityRelationRecord, ...] = ()
    request_metadata: RequestMetadata | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "entities", tuple(self.entities))
        object.__setattr__(self, "entity_relations", tuple(self.entity_relations))
        if self.request_metadata is None:
            raise ValueError("request_metadata is required")
