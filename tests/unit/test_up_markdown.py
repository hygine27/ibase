from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from ibase.up import (
    MARKDOWN_CHUNK_VERSION,
    MARKDOWN_EXTRACTION_VERSION,
    build_markdown_push_requests,
    build_markdown_units,
    split_markdown_sections,
)


def test_build_markdown_units_preserves_heading_hierarchy_and_block_types():
    markdown = (
        "作者: 研究员\n"
        "# 总览\n"
        "第一段。\n\n"
        "- 要点一\n"
        "- 要点二\n\n"
        "| 项目 | 数值 |\n"
        "| --- | --- |\n"
        "| 收入 | 20 |\n\n"
        "表1：收入情况 2025\n"
    )

    units = build_markdown_units(markdown)

    assert [unit.unit_type for unit in units] == [
        "metadata_block",
        "paragraph_group",
        "bullet_list",
        "table",
        "caption",
    ]
    assert units[1].section_path == ("总览",)
    assert units[2].section_path == ("总览",)
    assert units[3].unit_ordinal == 3


def test_split_markdown_sections_skips_metadata_blocks():
    sections = split_markdown_sections(
        "作者: 研究员\n# 总览\n第一段\n## 风险\n第二段\n"
    )

    assert len(sections) == 2
    assert sections[0].section_path == ("总览",)
    assert sections[0].text == "第一段"
    assert sections[1].section_path == ("总览", "风险")
    assert sections[1].text == "第二段"


def test_build_markdown_push_requests_writes_manifest_and_merges_table_caption(tmp_path):
    source_root = tmp_path / "library"
    source_root.mkdir()
    file_path = source_root / "onepage-stock-demo.md"
    file_path.write_text(
        "# 总览\n"
        "第一段。\n\n"
        "| 项目 | 数值 |\n"
        "| --- | --- |\n"
        "| 收入 | 20 |\n\n"
        "表1：收入情况 2025\n",
        encoding="utf-8",
    )

    requests = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    assert len(requests) == 2
    prose_chunk = requests[0].chunk
    table_chunk = requests[1].chunk
    extraction = requests[0].artifact_extraction

    assert prose_chunk.chunk_type == "section"
    assert prose_chunk.section_path == ("总览",)
    assert table_chunk.chunk_type == "table"
    assert "表1：收入情况 2025" in table_chunk.text
    assert table_chunk.unit_start_ordinal == 1
    assert table_chunk.unit_end_ordinal == 2
    assert requests[0].chunk.chunk_version == MARKDOWN_CHUNK_VERSION
    assert extraction.extraction_version == MARKDOWN_EXTRACTION_VERSION
    assert extraction.manifest_format == "jsonl"

    manifest_path = source_root / extraction.manifest_path
    assert manifest_path.exists()
    manifest_lines = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines()]
    assert manifest_lines[0]["unit_ordinal"] == 0
    assert manifest_lines[-1]["unit_type"] == "caption"


def test_chunk_id_is_stable_when_text_changes_but_structure_identity_does_not(tmp_path):
    source_root = tmp_path / "library"
    source_root.mkdir()
    file_path = source_root / "note.md"
    file_path.write_text("# 总览\n原始正文\n", encoding="utf-8")

    first = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )
    file_path.write_text("# 总览\n更新后的正文\n", encoding="utf-8")
    second = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    assert first[0].chunk.chunk_id == second[0].chunk.chunk_id
    assert first[0].chunk.content_hash != second[0].chunk.content_hash
    assert first[0].artifact_extraction.manifest_hash != second[0].artifact_extraction.manifest_hash


def test_market_intelligence_prefers_whole_entry_chunk_when_short(tmp_path):
    source_root = tmp_path / "library"
    source_root.mkdir(parents=True, exist_ok=True)
    file_path = source_root / "market-intelligence-demo.md"
    file_path.write_text(
        "快讯：公司发布新品。\n\n"
        "销量增长 20%，渠道反馈积极。\n",
        encoding="utf-8",
    )

    requests = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    assert len(requests) == 1
    assert requests[0].document.source_type == "market_intelligence"
    assert "销量增长 20%" in requests[0].chunk.text


def test_build_markdown_push_requests_infers_paperless_source_type_from_path(tmp_path):
    source_root = tmp_path / "library"
    file_path = source_root / "paperless" / "2025-09-01" / "demo" / "full.md"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("# 导读\n正文\n", encoding="utf-8")

    requests = build_markdown_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
    )

    assert requests[0].document.source_type == "paperless"
    assert requests[0].document.source_family == "paperless"
