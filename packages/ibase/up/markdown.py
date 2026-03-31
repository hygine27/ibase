"""Markdown-first source-side normalization, manifest generation, and chunking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Iterable

from ibase.contracts import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkPushRequest,
    ChunkRecord,
    DocumentRecord,
    RequestMetadata,
)


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
TOP_METADATA_RE = re.compile(r"^[A-Za-z\u4e00-\u9fff][^:\n]{0,30}[：:]\s+\S")
ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*")
CJK_BLOCK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")

MARKDOWN_CHUNK_VERSION = "markdown-struct-v1"
MARKDOWN_EXTRACTION_VERSION = MARKDOWN_CHUNK_VERSION
MARKDOWN_EXTRACTOR_NAME = "ibase.up.markdown"

TARGET_TOKEN_MAX = 768
SOFT_TOKEN_MIN = 120
SOFT_TOKEN_MAX = 900
HARD_TOKEN_MAX = 1200


@dataclass(frozen=True)
class MarkdownUnit:
    unit_ordinal: int
    unit_type: str
    section_path: tuple[str, ...]
    text: str
    line_start: int
    line_end: int
    char_count: int
    token_estimate: int
    content_hash: str
    page_start: int | None = None
    page_end: int | None = None

    def to_manifest_dict(self) -> dict[str, object]:
        return {
            "unit_ordinal": self.unit_ordinal,
            "unit_type": self.unit_type,
            "section_path": list(self.section_path),
            "text": self.text,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "char_count": self.char_count,
            "token_estimate": self.token_estimate,
            "content_hash": self.content_hash,
        }


@dataclass(frozen=True)
class MarkdownSection:
    title: str | None
    section_path: tuple[str, ...]
    text: str
    line_start: int
    line_end: int


@dataclass(frozen=True)
class _ChunkDraft:
    unit_start_ordinal: int
    unit_end_ordinal: int
    chunk_type: str
    title: str | None
    section_path: tuple[str, ...]
    text: str
    char_count: int
    token_estimate: int
    chunk_metadata: dict[str, object]


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _stable_hash(parts: Iterable[object]) -> str:
    material = json.dumps(list(parts), ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _infer_source_kind(relative_path: str) -> tuple[str, str]:
    normalized = relative_path.replace("\\", "/").lower()
    if "onepage-stock" in normalized or "onepage_stock" in normalized:
        return "onepage_stock", "onepage"
    if "onepage-industry" in normalized or "onepage_industry" in normalized:
        return "onepage_industry", "onepage"
    if "market-intelligence" in normalized or "market_intelligence" in normalized:
        return "market_intelligence", "intelligence"
    if "paperless" in normalized:
        return "paperless", "paperless"
    return "markdown_note", "markdown"


def _relative_path(source_root: str | Path, file_path: str | Path) -> str:
    root = Path(source_root).resolve()
    target = Path(file_path).resolve()
    try:
        return target.relative_to(root).as_posix()
    except ValueError:
        return target.as_posix()


def _normalize_block_text(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    normalized = "\n".join(lines).strip()
    return normalized


def _estimate_token_count(text: str) -> int:
    normalized = _normalize_block_text(text)
    if not normalized:
        return 0

    ascii_count = len(ASCII_TOKEN_RE.findall(normalized))
    cjk_count = sum(len(block) for block in CJK_BLOCK_RE.findall(normalized))
    punctuation_count = sum(1 for char in normalized if char in ",.;:!?%()[]{}+-=/")
    estimate = ascii_count + cjk_count + max(0, punctuation_count // 4)
    return max(1, estimate)


def _is_table_block(lines: tuple[str, ...]) -> bool:
    if len(lines) < 2:
        return False
    pipe_lines = [line for line in lines if "|" in line]
    if len(pipe_lines) < 2:
        return False
    separator_line = lines[1].replace(" ", "")
    return "|" in separator_line and set(separator_line) <= {"|", "-", ":"}


def _is_bullet_list_block(lines: tuple[str, ...]) -> bool:
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return False
    return all(LIST_ITEM_RE.match(line) for line in non_empty)


def _is_caption_block(text: str) -> bool:
    normalized = text.strip()
    if not normalized:
        return False
    lowered = normalized.lower()
    return (
        normalized.startswith(("图", "表"))
        or lowered.startswith("figure ")
        or lowered.startswith("figure:")
        or lowered.startswith("table ")
        or lowered.startswith("table:")
    )


def _is_metadata_block(text: str, *, before_first_heading: bool) -> bool:
    if not before_first_heading:
        return False
    lines = tuple(line for line in text.splitlines() if line.strip())
    return bool(lines) and all(TOP_METADATA_RE.match(line) for line in lines)


def _classify_unit_type(
    text: str,
    lines: tuple[str, ...],
    *,
    before_first_heading: bool,
) -> str:
    if _is_table_block(lines):
        return "table"
    if _is_caption_block(text):
        return "caption"
    if _is_bullet_list_block(lines):
        return "bullet_list"
    if _is_metadata_block(text, before_first_heading=before_first_heading):
        return "metadata_block"
    return "paragraph_group"


def _iter_markdown_blocks(markdown_text: str) -> tuple[tuple[int, int, str], ...]:
    blocks: list[tuple[int, int, str]] = []
    lines = markdown_text.splitlines()
    start_line: int | None = None
    buffer: list[str] = []

    def flush(end_line: int) -> None:
        nonlocal start_line, buffer
        if start_line is None:
            return
        text = _normalize_block_text("\n".join(buffer))
        if text:
            blocks.append((start_line, end_line, text))
        start_line = None
        buffer = []

    for line_number, line in enumerate(lines, start=1):
        if HEADING_RE.match(line):
            flush(line_number - 1)
            blocks.append((line_number, line_number, line))
            continue
        if not line.strip():
            flush(line_number - 1)
            continue
        if start_line is None:
            start_line = line_number
        buffer.append(line)

    flush(len(lines))
    return tuple(blocks)


def build_markdown_units(markdown_text: str) -> tuple[MarkdownUnit, ...]:
    """Build deterministic manifest units from markdown blocks."""

    heading_stack: list[str] = []
    units: list[MarkdownUnit] = []
    seen_heading = False
    for start_line, end_line, text in _iter_markdown_blocks(markdown_text):
        heading_match = HEADING_RE.match(text)
        if heading_match is not None:
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            heading_stack[:] = heading_stack[: level - 1]
            heading_stack.append(title)
            seen_heading = True
            continue

        normalized = _normalize_block_text(text)
        if not normalized:
            continue
        raw_lines = tuple(line for line in normalized.splitlines() if line.strip())
        unit_type = _classify_unit_type(
            normalized,
            raw_lines,
            before_first_heading=not seen_heading,
        )
        units.append(
            MarkdownUnit(
                unit_ordinal=len(units),
                unit_type=unit_type,
                section_path=tuple(heading_stack),
                text=normalized,
                line_start=start_line,
                line_end=end_line,
                char_count=len(normalized),
                token_estimate=_estimate_token_count(normalized),
                content_hash=_sha256_text(normalized),
            )
        )
    return tuple(units)


def split_markdown_sections(markdown_text: str) -> tuple[MarkdownSection, ...]:
    """Backward-compatible helper exposing section-like chunks for tests and tooling."""

    sections: list[MarkdownSection] = []
    for unit in build_markdown_units(markdown_text):
        if unit.unit_type == "metadata_block":
            continue
        sections.append(
            MarkdownSection(
                title=unit.section_path[-1] if unit.section_path else None,
                section_path=unit.section_path,
                text=unit.text,
                line_start=unit.line_start,
                line_end=unit.line_end,
            )
        )
    return tuple(sections)


def _caption_has_retrieval_value(unit: MarkdownUnit) -> bool:
    text = unit.text
    if not text:
        return False
    contains_digit = any(char.isdigit() for char in text)
    cjk_chars = sum(len(block) for block in CJK_BLOCK_RE.findall(text))
    if cjk_chars >= 30 and contains_digit:
        return True
    if unit.token_estimate >= 20 and contains_digit:
        return True
    return False


def _chunk_type_for_units(units: tuple[MarkdownUnit, ...]) -> str:
    if not units:
        raise ValueError("chunk units cannot be empty")
    if units[0].unit_type == "table":
        return "table"

    main_types: list[str] = []
    for unit in units:
        if unit.unit_type == "metadata_block":
            continue
        if unit.unit_type == "caption":
            main_types.append("caption")
        elif unit.unit_type == "bullet_list":
            main_types.append("bullet_list")
        else:
            main_types.append("paragraph_group")
    distinct = tuple(sorted(set(main_types)))
    if not distinct:
        return "paragraph_group"
    if len(distinct) > 1:
        return "mixed"
    if distinct[0] == "paragraph_group":
        return "section" if units[0].section_path else "paragraph_group"
    return distinct[0]


def _build_chunk_draft(units: tuple[MarkdownUnit, ...]) -> _ChunkDraft:
    substantive_units = tuple(unit for unit in units if unit.unit_type != "metadata_block")
    if not substantive_units:
        raise ValueError("cannot build a chunk from metadata-only units")

    chunk_type = _chunk_type_for_units(substantive_units)
    text = "\n\n".join(unit.text for unit in substantive_units)
    return _ChunkDraft(
        unit_start_ordinal=substantive_units[0].unit_ordinal,
        unit_end_ordinal=substantive_units[-1].unit_ordinal,
        chunk_type=chunk_type,
        title=substantive_units[0].section_path[-1] if substantive_units[0].section_path else None,
        section_path=substantive_units[0].section_path,
        text=text,
        char_count=sum(unit.char_count for unit in substantive_units),
        token_estimate=sum(unit.token_estimate for unit in substantive_units),
        chunk_metadata={
            "unit_types": [unit.unit_type for unit in substantive_units],
        },
    )


def _draft_from_single_unit(unit: MarkdownUnit) -> _ChunkDraft:
    return _build_chunk_draft((unit,))


def build_markdown_chunk_drafts(
    *,
    source_type: str,
    units: tuple[MarkdownUnit, ...],
) -> tuple[_ChunkDraft, ...]:
    """Apply deterministic chunking to markdown manifest units."""

    drafts: list[_ChunkDraft] = []
    current: list[MarkdownUnit] = []
    current_tokens = 0
    current_section_path: tuple[str, ...] | None = None
    index = 0

    def flush_current() -> None:
        nonlocal current, current_tokens, current_section_path
        if not current:
            return
        drafts.append(_build_chunk_draft(tuple(current)))
        current = []
        current_tokens = 0
        current_section_path = None

    if source_type == "market_intelligence":
        substantive_units = tuple(
            unit for unit in units if unit.unit_type != "metadata_block"
        )
        if substantive_units and all(unit.unit_type != "table" for unit in substantive_units):
            total_tokens = sum(unit.token_estimate for unit in substantive_units)
            if total_tokens <= HARD_TOKEN_MAX:
                return (_build_chunk_draft(substantive_units),)

    while index < len(units):
        unit = units[index]
        index += 1

        if unit.unit_type == "metadata_block":
            continue
        if unit.token_estimate > HARD_TOKEN_MAX:
            flush_current()
            drafts.append(_draft_from_single_unit(unit))
            continue
        if unit.unit_type == "table":
            flush_current()
            table_units = [unit]
            if index < len(units):
                next_unit = units[index]
                if (
                    next_unit.unit_type == "caption"
                    and next_unit.section_path == unit.section_path
                ):
                    table_units.append(next_unit)
                    index += 1
            drafts.append(_build_chunk_draft(tuple(table_units)))
            continue
        if unit.unit_type == "caption" and not _caption_has_retrieval_value(unit):
            continue
        if current_section_path is not None and unit.section_path != current_section_path:
            flush_current()
        if not current:
            current = [unit]
            current_tokens = unit.token_estimate
            current_section_path = unit.section_path
            continue

        next_tokens = current_tokens + unit.token_estimate
        current_types = {item.unit_type for item in current if item.unit_type != "metadata_block"}
        current_primary_types = {
            "paragraph_group" if item == "caption" else item for item in current_types
        }
        current_primary_types.discard("caption")
        incoming_primary = (
            "paragraph_group"
            if unit.unit_type == "caption"
            else unit.unit_type
        )
        mixed_transition = bool(current_primary_types and incoming_primary not in current_primary_types)

        if next_tokens <= TARGET_TOKEN_MAX:
            current.append(unit)
            current_tokens = next_tokens
            continue
        if next_tokens <= SOFT_TOKEN_MAX and current_tokens < SOFT_TOKEN_MIN and not mixed_transition:
            current.append(unit)
            current_tokens = next_tokens
            continue

        flush_current()
        current = [unit]
        current_tokens = unit.token_estimate
        current_section_path = unit.section_path

    flush_current()
    return tuple(drafts)


def _manifest_root_path(
    source_root: str | Path,
    manifest_root: str | Path | None,
) -> Path:
    if manifest_root is not None:
        return Path(manifest_root)
    return Path(source_root) / ".ibase" / "manifests"


def write_markdown_manifest(
    *,
    source_root: str | Path,
    relative_path: str,
    chunking_version: str,
    units: tuple[MarkdownUnit, ...],
    manifest_root: str | Path | None = None,
) -> tuple[str, str]:
    """Write a deterministic jsonl manifest and return its relative path and hash."""

    manifest_base = _manifest_root_path(source_root, manifest_root)
    manifest_relative = Path(relative_path).with_suffix(f".{chunking_version}.jsonl")
    manifest_path = manifest_base / manifest_relative
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        json.dumps(unit.to_manifest_dict(), ensure_ascii=False, separators=(",", ":"))
        for unit in units
    ]
    manifest_body = "\n".join(lines) + ("\n" if lines else "")
    manifest_path.write_text(manifest_body, encoding="utf-8")
    try:
        stored_relative = manifest_path.resolve().relative_to(Path(source_root).resolve()).as_posix()
    except ValueError:
        stored_relative = manifest_path.resolve().as_posix()
    return stored_relative, _sha256_text(manifest_body)


def _draft_to_chunk_record(
    *,
    draft: _ChunkDraft,
    source_type: str,
    doc_id: str,
    artifact_id: str,
    extraction_id: str,
    extraction_version: str,
    published_at: datetime | None,
    order_index: int,
) -> ChunkRecord:
    chunk_id = "chunk-" + _stable_hash(
        (
            source_type,
            doc_id,
            artifact_id,
            extraction_id,
            MARKDOWN_CHUNK_VERSION,
            draft.unit_start_ordinal,
            draft.unit_end_ordinal,
            draft.chunk_type,
        )
    )[:20]
    return ChunkRecord(
        chunk_id=chunk_id,
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_id=extraction_id,
        chunk_type=draft.chunk_type,
        chunk_version=MARKDOWN_CHUNK_VERSION,
        extraction_version=extraction_version,
        source_type=source_type,
        title=draft.title,
        section_path=draft.section_path,
        text=draft.text,
        text_short=draft.text[:280],
        content_hash=_sha256_text(draft.text),
        order_index=order_index,
        unit_start_ordinal=draft.unit_start_ordinal,
        unit_end_ordinal=draft.unit_end_ordinal,
        char_count=draft.char_count,
        token_estimate=draft.token_estimate,
        published_at=published_at,
        chunk_metadata=draft.chunk_metadata,
    )


def build_markdown_push_requests(
    *,
    source_root: str | Path,
    file_path: str | Path,
    producer: str,
    chunking_version: str = MARKDOWN_EXTRACTION_VERSION,
    observed_at: datetime | None = None,
    manifest_root: str | Path | None = None,
) -> tuple[ChunkPushRequest, ...]:
    """Build deterministic chunk push requests for one markdown file."""

    path = Path(file_path)
    markdown_text = path.read_text(encoding="utf-8")
    relative_path = _relative_path(source_root, path)
    observed_at = observed_at or datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    content_hash = _sha256_text(markdown_text)
    source_type, source_family = _infer_source_kind(relative_path)
    doc_id = f"doc-{_sha256_text(relative_path)[:16]}"
    artifact_id = f"artifact-{doc_id}"
    extraction_id = f"extract-{doc_id}-{chunking_version}"

    document = DocumentRecord(
        doc_id=doc_id,
        source_type=source_type,
        source_family=source_family,
        source_path=relative_path,
        observed_at=observed_at,
        content_hash=content_hash,
        ingest_status="chunk_ready",
        title=path.stem,
        language="zh",
    )
    artifact = ArtifactRecord(
        artifact_id=artifact_id,
        doc_id=doc_id,
        artifact_type="markdown",
        artifact_role="primary_text",
        format="md",
        path=relative_path,
        content_hash=content_hash,
        status="available",
        byte_size=len(markdown_text.encode("utf-8")),
        parser_name="markdown",
        parser_version="v1",
        generated_at=observed_at,
        is_primary=True,
    )

    units = build_markdown_units(markdown_text)
    manifest_path, manifest_hash = write_markdown_manifest(
        source_root=source_root,
        relative_path=relative_path,
        chunking_version=chunking_version,
        units=units,
        manifest_root=manifest_root,
    )
    extraction = ArtifactExtractionRecord(
        extraction_id=extraction_id,
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_version=chunking_version,
        extractor_name=MARKDOWN_EXTRACTOR_NAME,
        extractor_config_hash=_sha256_text(chunking_version),
        manifest_path=manifest_path,
        manifest_format="jsonl",
        manifest_hash=manifest_hash,
        unit_count=len(units),
        status="available",
    )

    drafts = build_markdown_chunk_drafts(source_type=source_type, units=units)
    requests: list[ChunkPushRequest] = []
    for index, draft in enumerate(drafts):
        chunk = _draft_to_chunk_record(
            draft=draft,
            source_type=source_type,
            doc_id=doc_id,
            artifact_id=artifact_id,
            extraction_id=extraction_id,
            extraction_version=chunking_version,
            published_at=document.published_at,
            order_index=index,
        )
        requests.append(
            ChunkPushRequest(
                document=document,
                artifact=artifact,
                artifact_extraction=extraction,
                chunk=chunk,
                request_metadata=RequestMetadata(
                    producer=producer,
                    request_ts=observed_at,
                    chunking_version=chunking_version,
                    producer_request_id=f"{doc_id}:{chunk.chunk_id}",
                ),
            )
        )
    return tuple(requests)
