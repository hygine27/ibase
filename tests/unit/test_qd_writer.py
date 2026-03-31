from __future__ import annotations

import pytest

import ibase.qd.writer as qd_writer
from ibase.contracts import ChunkRecord, DocumentRecord
from ibase.qd import (
    ChunkEntityProjection,
    MissingQdrantDependencyError,
    ProjectionRecipe,
    SparseEmbedding,
    build_chunk_projection,
    build_qdrant_projection_writer,
)


class FakeVectorParams:
    def __init__(self, *, size: int, distance: str):
        self.size = size
        self.distance = distance


class FakeSparseVectorParams:
    pass


class FakeSparseVector:
    def __init__(self, *, indices: list[int], values: list[float]):
        self.indices = indices
        self.values = values


class FakePointStruct:
    def __init__(self, *, id: str, payload: dict[str, object], vector: dict[str, object]):
        self.id = id
        self.payload = payload
        self.vector = vector


class FakeModels:
    class Distance:
        COSINE = "cosine"

    VectorParams = FakeVectorParams
    SparseVectorParams = FakeSparseVectorParams
    SparseVector = FakeSparseVector
    PointStruct = FakePointStruct


class FakeQdrantClient:
    def __init__(self):
        self.collection_exists_calls: list[str] = []
        self.create_collection_calls: list[dict[str, object]] = []
        self.upsert_calls: list[dict[str, object]] = []
        self.existing_collections: set[str] = set()

    def collection_exists(self, *, collection_name: str) -> bool:
        self.collection_exists_calls.append(collection_name)
        return collection_name in self.existing_collections

    def create_collection(self, **kwargs):
        self.create_collection_calls.append(kwargs)
        self.existing_collections.add(kwargs["collection_name"])

    def upsert(self, **kwargs):
        self.upsert_calls.append(kwargs)


class FakeDenseEmbedder:
    vector_size = 3

    def __init__(self):
        self.seen: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.seen.append(text)
        return [0.1, 0.2, 0.3]


class FakeSparseEmbedder:
    def __init__(self):
        self.seen: list[str] = []

    def embed(self, text: str) -> SparseEmbedding:
        self.seen.append(text)
        return SparseEmbedding(indices=(1, 9), values=(0.5, 0.8))


def _build_projection():
    document = DocumentRecord(
        doc_id="doc-001",
        source_type="onepage_stock",
        source_family="onepage",
        source_path="library/onepage-stock/doc-001.md",
        observed_at=None,
        content_hash="doc-hash",
        ingest_status="chunk_ready",
    )
    chunk = ChunkRecord(
        chunk_id="chunk-001",
        doc_id=document.doc_id,
        artifact_id="artifact-001",
        extraction_id="extract-001",
        chunk_type="section",
        chunk_version="v1",
        extraction_version="ext-v1",
        source_type=document.source_type,
        title="收入增长",
        section_path=("经营情况", "收入"),
        text="正文",
        content_hash="chunk-hash",
        order_index=0,
        unit_start_ordinal=0,
        unit_end_ordinal=1,
    )
    return build_chunk_projection(
        document,
        chunk,
        entity_projection=ChunkEntityProjection(),
        recipe=ProjectionRecipe(
            dense_model="dense-v1",
            sparse_model="sparse-v1",
        ),
    )


def test_ensure_evidence_collection_creates_named_dense_and_sparse_vectors(monkeypatch):
    monkeypatch.setattr(qd_writer, "_import_qdrant", lambda: (object, FakeModels))
    client = FakeQdrantClient()

    qd_writer.ensure_evidence_collection(
        client,
        collection_name="ibase_evidence_chunks",
        dense_vector_size=768,
    )

    call = client.create_collection_calls[0]
    assert client.collection_exists_calls == ["ibase_evidence_chunks"]
    assert call["collection_name"] == "ibase_evidence_chunks"
    assert call["vectors_config"]["dense"].size == 768
    assert call["vectors_config"]["dense"].distance == FakeModels.Distance.COSINE
    assert isinstance(call["sparse_vectors_config"]["sparse"], FakeSparseVectorParams)


def test_qdrant_projection_writer_bootstraps_collection_once_and_upserts_named_vectors(
    monkeypatch,
):
    monkeypatch.setattr(qd_writer, "_import_qdrant", lambda: (object, FakeModels))
    client = FakeQdrantClient()
    dense_embedder = FakeDenseEmbedder()
    sparse_embedder = FakeSparseEmbedder()
    writer = build_qdrant_projection_writer(
        "http://qdrant.service:6333",
        client=client,
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )
    projection = _build_projection()

    writer.upsert_chunk_projection(projection)
    writer.upsert_chunk_projection(projection)

    assert len(client.create_collection_calls) == 1
    assert len(client.upsert_calls) == 2
    first_call = client.upsert_calls[0]
    assert first_call["collection_name"] == projection.collection_name
    assert first_call["wait"] is True
    point = first_call["points"][0]
    assert point.id == projection.point_id
    assert point.payload == projection.payload.to_dict()
    assert point.vector["dense"] == [0.1, 0.2, 0.3]
    assert point.vector["sparse"].indices == [1, 9]
    assert point.vector["sparse"].values == [0.5, 0.8]
    assert dense_embedder.seen == [
        projection.dense_text_projection,
        projection.dense_text_projection,
    ]
    assert sparse_embedder.seen == [
        projection.sparse_text_projection,
        projection.sparse_text_projection,
    ]


def test_qdrant_projection_writer_rejects_wrong_dense_vector_size(monkeypatch):
    monkeypatch.setattr(qd_writer, "_import_qdrant", lambda: (object, FakeModels))
    client = FakeQdrantClient()

    class BadDenseEmbedder(FakeDenseEmbedder):
        def embed(self, text: str) -> list[float]:
            return [0.1]

    writer = build_qdrant_projection_writer(
        "http://qdrant.service:6333",
        client=client,
        dense_embedder=BadDenseEmbedder(),
        sparse_embedder=FakeSparseEmbedder(),
    )

    with pytest.raises(ValueError, match="unexpected size"):
        writer.upsert_chunk_projection(_build_projection())


def test_build_qdrant_projection_writer_raises_clear_error_when_dependency_missing(monkeypatch):
    def _raise_missing():
        raise MissingQdrantDependencyError("missing qdrant")

    monkeypatch.setattr(qd_writer, "_import_qdrant", _raise_missing)

    with pytest.raises(MissingQdrantDependencyError, match="missing qdrant"):
        build_qdrant_projection_writer(
            "http://qdrant.service:6333",
            dense_embedder=FakeDenseEmbedder(),
            sparse_embedder=FakeSparseEmbedder(),
        )


def test_build_qdrant_projection_writer_passes_api_key_to_client(monkeypatch):
    captured: dict[str, object] = {}

    class CapturingClient:
        def __init__(self, *, url: str, api_key: str | None = None):
            captured["url"] = url
            captured["api_key"] = api_key

    monkeypatch.setattr(qd_writer, "_import_qdrant", lambda: (CapturingClient, FakeModels))

    writer = build_qdrant_projection_writer(
        "http://qdrant.service:6333",
        qdrant_api_key="secret-key",
        dense_embedder=FakeDenseEmbedder(),
        sparse_embedder=FakeSparseEmbedder(),
    )

    assert captured == {
        "url": "http://qdrant.service:6333",
        "api_key": "secret-key",
    }
    assert isinstance(writer, qd_writer.QdrantProjectionWriter)
