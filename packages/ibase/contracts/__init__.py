"""Shared contract package."""

from .ingest import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkPushRequest,
    ChunkRecord,
    DocumentRecord,
    EntityRecord,
    EntityRelationRecord,
    RequestMetadata,
)

__all__ = [
    "ArtifactExtractionRecord",
    "ArtifactRecord",
    "ChunkPushRequest",
    "ChunkRecord",
    "DocumentRecord",
    "EntityRecord",
    "EntityRelationRecord",
    "RequestMetadata",
]
