"""Qdrant read-side inspection helpers used by reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .writer import MissingQdrantDependencyError


def _import_qdrant() -> Any:
    try:
        from qdrant_client import QdrantClient
    except ImportError as exc:
        raise MissingQdrantDependencyError(
            "qdrant-client is required for iBase reconciliation; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return QdrantClient


@dataclass
class QdrantPointInspector:
    """Thin adapter for checking whether one point currently exists."""

    client: Any

    def point_exists(self, *, collection_name: str, point_id: str) -> bool:
        hits = self.client.retrieve(
            collection_name=collection_name,
            ids=[point_id],
            with_payload=False,
            with_vectors=False,
        )
        return bool(hits)


def build_qdrant_point_inspector(
    qdrant_url: str,
    *,
    qdrant_api_key: str | None = None,
    client: Any | None = None,
) -> QdrantPointInspector:
    """Build the remote Qdrant inspector with injectable client."""

    if client is None:
        QdrantClient = _import_qdrant()
        client = QdrantClient(url=qdrant_url, api_key=qdrant_api_key)
    return QdrantPointInspector(client=client)
