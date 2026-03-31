"""Source-side builder for market-intelligence JSON records."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from ibase.contracts import (
    ArtifactExtractionRecord,
    ArtifactRecord,
    ChunkPushRequest,
    DocumentRecord,
    RequestMetadata,
)

from .markdown import (
    MARKDOWN_CHUNK_VERSION,
    MARKDOWN_EXTRACTOR_NAME,
    _draft_to_chunk_record,
    _relative_path,
    _sha256_text,
    _stable_hash,
    build_markdown_chunk_drafts,
    build_markdown_units,
    write_markdown_manifest,
)


MARKET_INTELLIGENCE_JSON_VERSION = "market-intelligence-json-v1"
_ASIA_SHANGHAI = ZoneInfo("Asia/Shanghai")


def _parse_optional_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=_ASIA_SHANGHAI)
        except ValueError:
            continue
    return None


def _title_from_content(content: str, *, fallback: str) -> str:
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        return line.lstrip("#*- ").strip()[:200] or fallback
    return fallback


def _fallback_title_from_path(path: Path) -> str:
    stem = path.stem
    if "__" in stem:
        return stem.split("__", 1)[1].replace("_", " ").strip() or stem
    return stem.replace("_", " ").strip() or stem


def build_market_intelligence_push_requests(
    *,
    source_root: str | Path,
    file_path: str | Path,
    producer: str,
    observed_at: datetime,
    manifest_root: str | Path | None = None,
) -> tuple[ChunkPushRequest, ...]:
    """Build deterministic chunk push requests from a market-intelligence JSON record."""

    path = Path(file_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    content = str(payload.get("content") or "").strip()
    if not content:
        return ()

    relative_path = _relative_path(source_root, path)
    file_hash = _sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    external_id = str(payload.get("id") or "").strip() or None
    title = _title_from_content(content, fallback=_fallback_title_from_path(path))
    created_at = _parse_optional_timestamp(payload.get("createTime"))
    published_at = created_at

    doc_id = f"doc-{_sha256_text(relative_path)[:16]}"
    artifact_id = f"artifact-{doc_id}"
    extraction_id = f"extract-{doc_id}-{MARKET_INTELLIGENCE_JSON_VERSION}"

    label_names = [
        item.get("name")
        for item in (payload.get("labelList") or [])
        if isinstance(item, dict) and item.get("name")
    ]
    raw_metadata = {
        "source_id": external_id,
        "post_type": payload.get("postType"),
        "content_type": payload.get("contentType"),
        "creator": payload.get("creator"),
        "user_nickname": payload.get("userNickName"),
        "label_names": label_names,
        "stock_list": payload.get("stockList") or [],
        "subject_list": payload.get("subjectList") or [],
        "attachment_counts": {
            "pictures": len(payload.get("pictureAttachmentList") or []),
            "files": len(payload.get("fileAttachmentList") or []),
            "videos": len(payload.get("videoAttachmentList") or []),
            "audio": len(payload.get("audioAttachmentList") or []),
        },
    }
    artifact_metadata = {
        "content_field_hash": _sha256_text(content),
        "post_type": payload.get("postType"),
        "content_type": payload.get("contentType"),
    }

    document = DocumentRecord(
        doc_id=doc_id,
        source_type="market_intelligence",
        source_family="intelligence",
        source_path=relative_path,
        observed_at=observed_at,
        content_hash=file_hash,
        ingest_status="chunk_ready",
        external_id=external_id,
        title=title,
        language="zh",
        created_at=created_at,
        published_at=published_at,
        author=str(payload.get("userNickName") or "").strip() or None,
        provider="market-intelligence",
        raw_metadata=raw_metadata,
    )
    artifact = ArtifactRecord(
        artifact_id=artifact_id,
        doc_id=doc_id,
        artifact_type="json_record",
        artifact_role="primary_text",
        format="json",
        path=relative_path,
        content_hash=file_hash,
        status="available",
        mime_type="application/json",
        byte_size=len(path.read_bytes()),
        parser_name="market_intelligence_json",
        parser_version="v1",
        generated_at=observed_at,
        is_primary=True,
        artifact_metadata=artifact_metadata,
    )

    units = build_markdown_units(content)
    manifest_path, manifest_hash = write_markdown_manifest(
        source_root=source_root,
        relative_path=relative_path,
        chunking_version=MARKET_INTELLIGENCE_JSON_VERSION,
        units=units,
        manifest_root=manifest_root,
    )
    extraction = ArtifactExtractionRecord(
        extraction_id=extraction_id,
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_version=MARKET_INTELLIGENCE_JSON_VERSION,
        extractor_name=f"{MARKDOWN_EXTRACTOR_NAME}.market_intelligence_json",
        extractor_config_hash=_sha256_text(MARKET_INTELLIGENCE_JSON_VERSION),
        manifest_path=manifest_path,
        manifest_format="jsonl",
        manifest_hash=manifest_hash,
        unit_count=len(units),
        status="available",
    )

    drafts = build_markdown_chunk_drafts(
        source_type="market_intelligence",
        units=units,
    )
    requests: list[ChunkPushRequest] = []
    for index, draft in enumerate(drafts):
        chunk = _draft_to_chunk_record(
            draft=draft,
            source_type="market_intelligence",
            doc_id=doc_id,
            artifact_id=artifact_id,
            extraction_id=extraction_id,
            extraction_version=MARKET_INTELLIGENCE_JSON_VERSION,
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
                    chunking_version=MARKET_INTELLIGENCE_JSON_VERSION,
                    producer_request_id=(
                        f"{doc_id}:{chunk.chunk_id}:"
                        f"{_stable_hash((relative_path, external_id, index))[:12]}"
                    ),
                ),
            )
        )
    return tuple(requests)
