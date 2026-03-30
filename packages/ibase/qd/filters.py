"""Default online filter builders for evidence retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


def _as_tuple(values: Iterable[str] | None) -> tuple[str, ...]:
    return tuple(values or ())


@dataclass(frozen=True)
class EvidenceFilter:
    source_types: tuple[str, ...] = ()
    canonical_symbols: tuple[str, ...] = ()
    entity_ids: tuple[str, ...] = ()
    concept_ids: tuple[str, ...] = ()
    industry_ids: tuple[str, ...] = ()
    source_family: str | None = None
    min_quality_score: float | None = None
    published_from: datetime | None = None
    published_to: datetime | None = None
    is_active: bool = True

    def to_payload_filter(self) -> dict[str, object]:
        payload = {
            "is_active": self.is_active,
            "source_type": list(self.source_types),
            "canonical_symbols": list(self.canonical_symbols),
            "entity_ids": list(self.entity_ids),
            "concept_ids": list(self.concept_ids),
            "industry_ids": list(self.industry_ids),
        }
        if self.source_family is not None:
            payload["source_family"] = self.source_family
        if self.min_quality_score is not None:
            payload["min_quality_score"] = self.min_quality_score
        if self.published_from is not None:
            payload["published_from"] = self.published_from.isoformat()
        if self.published_to is not None:
            payload["published_to"] = self.published_to.isoformat()
        return payload


def build_online_evidence_filter(
    *,
    source_types: Iterable[str] | None = None,
    canonical_symbols: Iterable[str] | None = None,
    entity_ids: Iterable[str] | None = None,
    concept_ids: Iterable[str] | None = None,
    industry_ids: Iterable[str] | None = None,
    source_family: str | None = None,
    min_quality_score: float | None = None,
    published_from: datetime | None = None,
    published_to: datetime | None = None,
) -> EvidenceFilter:
    """Build the frozen default online filter with `is_active = true`."""
    return EvidenceFilter(
        source_types=_as_tuple(source_types),
        canonical_symbols=_as_tuple(canonical_symbols),
        entity_ids=_as_tuple(entity_ids),
        concept_ids=_as_tuple(concept_ids),
        industry_ids=_as_tuple(industry_ids),
        source_family=source_family,
        min_quality_score=min_quality_score,
        published_from=published_from,
        published_to=published_to,
    )
