"""Transaction boundaries for gateway ingest."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Protocol

from .repositories import InMemoryIngestRepository, IngestRepository


class IngestUnitOfWork(Protocol):
    """Unit-of-work boundary for one gateway ingest transaction."""

    repository: IngestRepository

    def __enter__(self) -> "IngestUnitOfWork": ...

    def __exit__(self, exc_type, exc, tb) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


@dataclass
class InMemoryIngestUnitOfWork:
    """Copy-on-write unit of work used by local tests."""

    committed_repository: InMemoryIngestRepository
    repository: InMemoryIngestRepository | None = None
    _committed: bool = False

    def __enter__(self) -> "InMemoryIngestUnitOfWork":
        self.repository = deepcopy(self.committed_repository)
        self._committed = False
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None or not self._committed:
            self.rollback()

    def commit(self) -> None:
        if self.repository is None:
            raise RuntimeError("unit of work has not been entered")
        self.committed_repository.documents = self.repository.documents
        self.committed_repository.artifacts = self.repository.artifacts
        self.committed_repository.artifact_extractions = self.repository.artifact_extractions
        self.committed_repository.chunks = self.repository.chunks
        self.committed_repository.chunk_updated_at = self.repository.chunk_updated_at
        self.committed_repository.entities = self.repository.entities
        self.committed_repository.entity_relations = self.repository.entity_relations
        self.committed_repository.sync_states = self.repository.sync_states
        self.committed_repository.sync_state_updated_at = self.repository.sync_state_updated_at
        self.committed_repository.pipeline_runs = self.repository.pipeline_runs
        self._committed = True

    def rollback(self) -> None:
        self.repository = None
        self._committed = False
