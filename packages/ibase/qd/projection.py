"""Deterministic projection builders for evidence chunks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any

from ibase.contracts.ingest import ChunkRecord, DocumentRecord
from ibase.domain.sync_state import EVIDENCE_COLLECTION_NAME, build_evidence_identity

from .payloads import ChunkEntityProjection, EvidencePayload, build_evidence_payload
from .sparse_text import build_dense_text_projection, build_sparse_text_projection


DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"


@dataclass(frozen=True)
class ProjectionRecipe:
    dense_model: str
    sparse_model: str
    collection_name: str = EVIDENCE_COLLECTION_NAME


@dataclass(frozen=True)
class ChunkProjection:
    collection_name: str
    point_id: str
    payload: EvidencePayload
    dense_text_projection: str
    sparse_text_projection: str
    projection_hash: str


def _canonicalize(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_canonicalize(item) for item in value]
    if isinstance(value, list):
        return [_canonicalize(item) for item in value]
    if isinstance(value, dict):
        return {key: _canonicalize(val) for key, val in sorted(value.items())}
    return value


def compute_projection_hash(
    collection_name: str,
    point_id: str,
    payload: EvidencePayload,
    chunk_version: str,
    dense_model: str,
    sparse_model: str,
    dense_text_projection: str,
    sparse_text_projection: str,
) -> str:
    """Hash every frozen input that can affect retrieval semantics."""
    material = {
        "collection_name": collection_name,
        "point_id": point_id,
        "payload": payload.to_dict(),
        "chunk_version": chunk_version,
        "dense_model": dense_model,
        "sparse_model": sparse_model,
        "dense_text_projection": dense_text_projection,
        "sparse_text_projection": sparse_text_projection,
    }
    encoded = json.dumps(
        _canonicalize(material),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_chunk_projection(
    document: DocumentRecord,
    chunk: ChunkRecord,
    entity_projection: ChunkEntityProjection,
    recipe: ProjectionRecipe,
) -> ChunkProjection:
    """Build the deterministic projection input for one chunk."""
    identity = build_evidence_identity(chunk.chunk_id)
    payload = build_evidence_payload(document, chunk, entity_projection)
    dense_text_projection = build_dense_text_projection(chunk.title, chunk.text)
    sparse_text_projection = build_sparse_text_projection(
        chunk.title,
        chunk.section_path,
        chunk.text,
    )
    projection_hash = compute_projection_hash(
        collection_name=recipe.collection_name,
        point_id=identity.point_id,
        payload=payload,
        chunk_version=chunk.chunk_version,
        dense_model=recipe.dense_model,
        sparse_model=recipe.sparse_model,
        dense_text_projection=dense_text_projection,
        sparse_text_projection=sparse_text_projection,
    )
    return ChunkProjection(
        collection_name=recipe.collection_name,
        point_id=identity.point_id,
        payload=payload,
        dense_text_projection=dense_text_projection,
        sparse_text_projection=sparse_text_projection,
        projection_hash=projection_hash,
    )
