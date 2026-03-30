"""Searchable payload builders for evidence projections."""

from __future__ import annotations

from dataclasses import dataclass

from ibase.contracts.ingest import (
    ChunkRecord,
    DocumentRecord,
    EntityRecord,
    EntityRelationRecord,
)


def _sorted_unique(values: list[str]) -> tuple[str, ...]:
    return tuple(sorted(set(values)))


def _extract_canonical_symbol(entity: EntityRecord) -> str | None:
    for key in ("symbol", "canonical_symbol", "ticker"):
        value = entity.external_keys.get(key)
        if isinstance(value, str) and value:
            return value
    return None


@dataclass(frozen=True)
class ChunkEntityProjection:
    entity_ids: tuple[str, ...] = ()
    canonical_symbols: tuple[str, ...] = ()
    concept_ids: tuple[str, ...] = ()
    industry_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "entity_ids": list(self.entity_ids),
            "canonical_symbols": list(self.canonical_symbols),
            "concept_ids": list(self.concept_ids),
            "industry_ids": list(self.industry_ids),
        }


@dataclass(frozen=True)
class EvidencePayload:
    chunk_id: str
    doc_id: str
    artifact_id: str
    source_type: str
    source_family: str
    chunk_type: str
    chunk_version: str
    published_at: object | None
    page_start: int | None
    page_end: int | None
    order_index: int
    is_active: bool
    quality_score: float | None
    ocr_noise_score: float | None
    entity_density: float | None
    numeric_density: float | None
    entity_ids: tuple[str, ...] = ()
    canonical_symbols: tuple[str, ...] = ()
    concept_ids: tuple[str, ...] = ()
    industry_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "artifact_id": self.artifact_id,
            "source_type": self.source_type,
            "source_family": self.source_family,
            "chunk_type": self.chunk_type,
            "chunk_version": self.chunk_version,
            "published_at": self.published_at,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "order_index": self.order_index,
            "is_active": self.is_active,
            "quality_score": self.quality_score,
            "ocr_noise_score": self.ocr_noise_score,
            "entity_density": self.entity_density,
            "numeric_density": self.numeric_density,
            "entity_ids": list(self.entity_ids),
            "canonical_symbols": list(self.canonical_symbols),
            "concept_ids": list(self.concept_ids),
            "industry_ids": list(self.industry_ids),
        }


def aggregate_chunk_entity_projection(
    chunk_id: str,
    entities_by_id: dict[str, EntityRecord],
    relations: tuple[EntityRelationRecord, ...],
) -> ChunkEntityProjection:
    """Aggregate chunk-level relation filters for Qdrant payloads."""
    entity_ids: list[str] = []
    canonical_symbols: list[str] = []
    concept_ids: list[str] = []
    industry_ids: list[str] = []

    for relation in relations:
        if relation.subject_kind != "chunk" or relation.chunk_id != chunk_id:
            continue

        entity = entities_by_id.get(relation.entity_id)
        if entity is None:
            continue

        entity_ids.append(entity.entity_id)
        strong_mentions = relation.relation_type == "about" or (
            relation.relation_type == "mentions" and relation.is_primary
        )

        if entity.entity_type == "company" and strong_mentions:
            symbol = _extract_canonical_symbol(entity)
            if symbol:
                canonical_symbols.append(symbol)
        elif entity.entity_type == "concept" and (
            relation.relation_type == "belongs_to_concept"
            or (relation.relation_type == "mentions" and relation.is_primary)
        ):
            concept_ids.append(entity.entity_id)
        elif entity.entity_type == "industry" and (
            relation.relation_type == "belongs_to_industry"
            or (relation.relation_type == "mentions" and relation.is_primary)
        ):
            industry_ids.append(entity.entity_id)

    return ChunkEntityProjection(
        entity_ids=_sorted_unique(entity_ids),
        canonical_symbols=_sorted_unique(canonical_symbols),
        concept_ids=_sorted_unique(concept_ids),
        industry_ids=_sorted_unique(industry_ids),
    )


def build_evidence_payload(
    document: DocumentRecord,
    chunk: ChunkRecord,
    entity_projection: ChunkEntityProjection,
) -> EvidencePayload:
    """Build the frozen evidence payload written to Qdrant."""
    return EvidencePayload(
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        artifact_id=chunk.artifact_id,
        source_type=chunk.source_type,
        source_family=document.source_family,
        chunk_type=chunk.chunk_type,
        chunk_version=chunk.chunk_version,
        published_at=chunk.published_at,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        order_index=chunk.order_index,
        is_active=chunk.is_active,
        quality_score=chunk.quality_score,
        ocr_noise_score=chunk.ocr_noise_score,
        entity_density=chunk.entity_density,
        numeric_density=chunk.numeric_density,
        entity_ids=entity_projection.entity_ids,
        canonical_symbols=entity_projection.canonical_symbols,
        concept_ids=entity_projection.concept_ids,
        industry_ids=entity_projection.industry_ids,
    )
