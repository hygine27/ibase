from __future__ import annotations

import pytest

import ibase.qd.inspector as qd_inspector
from ibase.domain import build_evidence_identity
from ibase.qd import MissingQdrantDependencyError, build_qdrant_point_inspector


class FakeQdrantClient:
    def __init__(self):
        self.calls: list[dict[str, object]] = []
        self.next_hits: list[object] = []

    def retrieve(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.next_hits)


def test_qdrant_point_inspector_returns_true_when_retrieve_finds_point():
    client = FakeQdrantClient()
    point_id = build_evidence_identity("chunk-001").point_id
    client.next_hits = [{"id": point_id}]
    inspector = build_qdrant_point_inspector(
        "http://qdrant.service:6333",
        client=client,
    )

    exists = inspector.point_exists(
        collection_name="ibase_evidence_chunks",
        point_id=point_id,
    )

    assert exists is True
    assert client.calls[0]["collection_name"] == "ibase_evidence_chunks"
    assert client.calls[0]["ids"] == [point_id]
    assert client.calls[0]["with_payload"] is False
    assert client.calls[0]["with_vectors"] is False


def test_qdrant_point_inspector_raises_clear_error_when_dependency_missing(monkeypatch):
    def _raise_missing():
        raise MissingQdrantDependencyError("missing qdrant")

    monkeypatch.setattr(qd_inspector, "_import_qdrant", _raise_missing)

    with pytest.raises(MissingQdrantDependencyError, match="missing qdrant"):
        build_qdrant_point_inspector("http://qdrant.service:6333")


def test_build_qdrant_point_inspector_passes_api_key_to_client(monkeypatch):
    captured: dict[str, object] = {}

    class CapturingClient:
        def __init__(self, *, url: str, api_key: str | None = None):
            captured["url"] = url
            captured["api_key"] = api_key

    monkeypatch.setattr(qd_inspector, "_import_qdrant", lambda: CapturingClient)

    inspector = build_qdrant_point_inspector(
        "http://qdrant.service:6333",
        qdrant_api_key="secret-key",
    )

    assert captured == {
        "url": "http://qdrant.service:6333",
        "api_key": "secret-key",
    }
    assert isinstance(inspector, qd_inspector.QdrantPointInspector)
