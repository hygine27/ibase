"""Stable text projection helpers for Qdrant indexing."""

from __future__ import annotations

import re
from typing import Iterable


_INLINE_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def normalize_projection_text(value: str | None) -> str:
    """Normalize text without introducing model-dependent rewrites."""
    if not value:
        return ""

    normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ""

    lines = [
        _INLINE_WHITESPACE_RE.sub(" ", line).strip()
        for line in normalized.split("\n")
    ]
    normalized = "\n".join(lines).strip()
    return _BLANK_LINES_RE.sub("\n\n", normalized)


def build_dense_text_projection(title: str | None, text: str) -> str:
    """Build the stable dense-text input used for hashing and embedding."""
    parts = [normalize_projection_text(title), normalize_projection_text(text)]
    return "\n\n".join(part for part in parts if part)


def build_sparse_text_projection(
    title: str | None,
    section_path: Iterable[str],
    text: str,
) -> str:
    """Build the frozen sparse projection text for a chunk."""
    section = normalize_projection_text(" > ".join(section_path))
    parts = [
        normalize_projection_text(title),
        section,
        normalize_projection_text(text),
    ]
    return "\n\n".join(part for part in parts if part)
