"""Production embedders used by the service-side job runner."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .sparse_text import normalize_projection_text
from .writer import DenseEmbedder, SparseEmbedder, SparseEmbedding


_ASCII_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*")
_CJK_BLOCK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")

_KNOWN_DENSE_VECTOR_SIZES = {
    "text-embedding-3-large": 3072,
    "text-embedding-3-small": 1536,
    "text-embedding-ada-002": 1536,
    "openai/text-embedding-3-large": 3072,
    "openai/text-embedding-3-small": 1536,
    "openai/text-embedding-ada-002": 1536,
    "baai/bge-m3": 1024,
    "BAAI/bge-m3": 1024,
}


class DenseEmbeddingConfigurationError(ValueError):
    """Raised when the dense embedder cannot be configured safely."""


class DenseEmbeddingRequestError(RuntimeError):
    """Raised when the remote dense embedding API returns an error."""


class SparseEmbeddingConfigurationError(ValueError):
    """Raised when the sparse embedder cannot be configured safely."""


def resolve_dense_vector_size(model: str, *, configured_size: int | None = None) -> int:
    """Resolve the expected dense vector size for the configured model."""

    if configured_size is not None:
        return configured_size
    known_size = _KNOWN_DENSE_VECTOR_SIZES.get(model)
    if known_size is not None:
        return known_size
    raise DenseEmbeddingConfigurationError(
        "dense vector size is unknown for model "
        f"{model!r}; set IBASE_DENSE_VECTOR_SIZE explicitly"
    )


@dataclass
class OpenAICompatibleDenseEmbedder(DenseEmbedder):
    """Dense embedder backed by an OpenAI-compatible embeddings HTTP API."""

    model: str
    api_key: str
    vector_size: int
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: int = 60
    dimensions: int | None = None
    user_agent: str = "ibase-job-runner/0.1.0"
    urlopen_impl: Callable[..., Any] = urlopen

    def embed(self, text: str) -> list[float]:
        payload: dict[str, Any] = {
            "model": self.model,
            "input": text,
            "encoding_format": "float",
        }
        if self.dimensions is not None:
            payload["dimensions"] = self.dimensions
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        request = Request(
            url=f"{self.base_url.rstrip('/')}/embeddings",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": self.user_agent,
            },
            method="POST",
        )
        try:
            with self.urlopen_impl(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise DenseEmbeddingRequestError(
                f"dense embedding request returned HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except URLError as exc:
            raise DenseEmbeddingRequestError(
                f"dense embedding request failed: {exc.reason}"
            ) from exc

        error = data.get("error") if isinstance(data, dict) else None
        if error is not None:
            if isinstance(error, dict):
                message = error.get("message") or json.dumps(error, ensure_ascii=True)
            else:
                message = str(error)
            raise DenseEmbeddingRequestError(
                f"dense embedding provider returned an error: {message}"
            )
        try:
            vector = data["data"][0]["embedding"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DenseEmbeddingRequestError(
                "dense embedding response is missing data[0].embedding"
            ) from exc
        if not isinstance(vector, list) or any(not isinstance(item, (int, float)) for item in vector):
            raise DenseEmbeddingRequestError(
                "dense embedding response contains a malformed embedding vector"
            )
        if len(vector) != self.vector_size:
            raise DenseEmbeddingRequestError(
                "dense embedding response size does not match configured vector_size"
            )
        return [float(item) for item in vector]


def _iter_sparse_tokens(text: str) -> tuple[str, ...]:
    normalized = normalize_projection_text(text).lower()
    if not normalized:
        return ()

    tokens: list[str] = []
    for token in _ASCII_TOKEN_RE.findall(normalized):
        if len(token) >= 2:
            tokens.append(token)

    for block in _CJK_BLOCK_RE.findall(normalized):
        compact = block.strip()
        if not compact:
            continue
        if len(compact) <= 2:
            tokens.append(compact)
            continue
        tokens.extend(
            compact[index : index + 2]
            for index in range(len(compact) - 1)
        )
    return tuple(tokens)


def _stable_sparse_index(token: str, *, max_features: int) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False) % max_features


@dataclass(frozen=True)
class HashingSparseEmbedder(SparseEmbedder):
    """Deterministic lexical sparse embedder for service-side indexing."""

    max_features: int = 256

    def __post_init__(self) -> None:
        if self.max_features <= 0:
            raise ValueError("max_features must be a positive integer")

    def embed(self, text: str) -> SparseEmbedding:
        counts = Counter(_iter_sparse_tokens(text))
        if not counts:
            return SparseEmbedding(indices=(), values=())

        ranked_tokens = sorted(
            counts.items(),
            key=lambda item: (-item[1], item[0]),
        )[: self.max_features]
        merged: dict[int, float] = {}
        for token, frequency in ranked_tokens:
            index = _stable_sparse_index(token, max_features=self.max_features)
            merged[index] = merged.get(index, 0.0) + (1.0 + math.log(float(frequency)))

        ordered = sorted(merged.items())
        return SparseEmbedding(
            indices=tuple(index for index, _weight in ordered),
            values=tuple(weight for _index, weight in ordered),
        )
