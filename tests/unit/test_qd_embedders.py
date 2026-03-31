from __future__ import annotations
import json

import pytest

from ibase.qd import (
    DenseEmbeddingConfigurationError,
    DenseEmbeddingRequestError,
    HashingSparseEmbedder,
    OpenAICompatibleDenseEmbedder,
    resolve_dense_vector_size,
)


class FakeResponse:
    def __init__(self, payload: dict[str, object]):
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload, ensure_ascii=True).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None


def test_resolve_dense_vector_size_uses_known_openai_defaults():
    assert resolve_dense_vector_size("text-embedding-3-large") == 3072
    assert resolve_dense_vector_size("text-embedding-3-small") == 1536
    assert resolve_dense_vector_size("openai/text-embedding-3-large") == 3072
    assert resolve_dense_vector_size("openai/text-embedding-3-small") == 1536
    assert resolve_dense_vector_size("baai/bge-m3") == 1024
    assert resolve_dense_vector_size("BAAI/bge-m3") == 1024


def test_resolve_dense_vector_size_requires_override_for_unknown_model():
    with pytest.raises(DenseEmbeddingConfigurationError):
        resolve_dense_vector_size("custom-model")


def test_openai_compatible_dense_embedder_posts_to_embeddings_endpoint():
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout: int):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["authorization"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"data": [{"embedding": [0.1, 0.2, 0.3]}]})

    embedder = OpenAICompatibleDenseEmbedder(
        model="text-embedding-3-small",
        api_key="secret",
        vector_size=3,
        base_url="https://embeddings.example/v1",
        urlopen_impl=fake_urlopen,
    )

    vector = embedder.embed("hello world")

    assert vector == [0.1, 0.2, 0.3]
    assert captured["url"] == "https://embeddings.example/v1/embeddings"
    assert captured["timeout"] == 60
    assert captured["authorization"] == "Bearer secret"
    assert captured["body"] == {
        "model": "text-embedding-3-small",
        "input": "hello world",
        "encoding_format": "float",
    }


def test_openai_compatible_dense_embedder_rejects_unexpected_vector_size():
    embedder = OpenAICompatibleDenseEmbedder(
        model="text-embedding-3-small",
        api_key="secret",
        vector_size=4,
        urlopen_impl=lambda request, timeout: FakeResponse(
            {"data": [{"embedding": [0.1, 0.2, 0.3]}]}
        ),
    )

    with pytest.raises(DenseEmbeddingRequestError, match="vector_size"):
        embedder.embed("hello world")


def test_openai_compatible_dense_embedder_surfaces_provider_error_payload():
    embedder = OpenAICompatibleDenseEmbedder(
        model="openai/text-embedding-3-large",
        api_key="secret",
        vector_size=3,
        urlopen_impl=lambda request, timeout: FakeResponse(
            {"error": {"message": "No successful provider responses.", "code": 404}}
        ),
    )

    with pytest.raises(DenseEmbeddingRequestError, match="No successful provider responses"):
        embedder.embed("hello world")


def test_hashing_sparse_embedder_is_deterministic_and_non_empty_for_mixed_text():
    embedder = HashingSparseEmbedder(max_features=16)

    first = embedder.embed("Revenue growth 2025\n\n收入增长")
    second = embedder.embed("Revenue growth 2025\n\n收入增长")

    assert first == second
    assert len(first.indices) > 0
    assert len(first.indices) == len(first.values)
    assert tuple(sorted(first.indices)) == first.indices
    assert max(first.indices) < 16


def test_hashing_sparse_embedder_rejects_non_positive_feature_space():
    with pytest.raises(ValueError, match="max_features"):
        HashingSparseEmbedder(max_features=0)
