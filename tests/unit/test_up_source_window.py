from __future__ import annotations

import json
from datetime import datetime

from ibase.up.source_window import build_source_window, iter_windowed_source_files


def test_build_source_window_supports_date_and_second_precision():
    window = build_source_window(start="20260301", end="20260301T120000")

    assert window.start == datetime(2026, 3, 1, 0, 0, 0, tzinfo=window.start.tzinfo)
    assert window.end == datetime(2026, 3, 1, 12, 0, 0, tzinfo=window.end.tzinfo)


def test_iter_windowed_source_files_filters_onepage_stock_by_filename_timestamp(tmp_path):
    source_root = tmp_path / "library"
    stock_dir = source_root / "onepage-stock" / "000001.SZ"
    stock_dir.mkdir(parents=True)
    early = stock_dir / "20260301_070000_平安银行.md"
    late = stock_dir / "20260302_070000_平安银行.md"
    early.write_text("a", encoding="utf-8")
    late.write_text("b", encoding="utf-8")

    matched = iter_windowed_source_files(
        source_root=source_root,
        source_type="onepage_stock",
        window=build_source_window(start="20260302", end="20260302"),
    )

    assert [item.file_path for item in matched] == [late]


def test_iter_windowed_source_files_filters_market_intelligence_by_directory_then_create_time(
    tmp_path,
):
    source_root = tmp_path / "library"
    outside_dir = source_root / "market-intelligence" / "2025-01-01"
    inside_dir = source_root / "market-intelligence" / "2025-01-02"
    outside_dir.mkdir(parents=True)
    inside_dir.mkdir(parents=True)

    outside_file = outside_dir / "market-intel-a.json"
    inside_early = inside_dir / "market-intel-b.json"
    inside_late = inside_dir / "market-intel-c.json"
    derived_file = inside_dir / "market-intel-b.market-intelligence-json-v1.jsonl"

    outside_file.write_text(
        json.dumps({"id": "a", "content": "x", "createTime": "2025-01-01 23:59:59"}, ensure_ascii=False),
        encoding="utf-8",
    )
    inside_early.write_text(
        json.dumps({"id": "b", "content": "x", "createTime": "2025-01-02 08:59:59"}, ensure_ascii=False),
        encoding="utf-8",
    )
    inside_late.write_text(
        json.dumps({"id": "c", "content": "x", "createTime": "2025-01-02 09:00:00"}, ensure_ascii=False),
        encoding="utf-8",
    )
    derived_file.write_text("{}", encoding="utf-8")

    matched = iter_windowed_source_files(
        source_root=source_root,
        source_type="market_intelligence",
        window=build_source_window(start="20250102T090000", end="20250102T235959"),
    )

    assert [item.file_path for item in matched] == [inside_late]


def test_iter_windowed_source_files_filters_paperless_by_date_directory(tmp_path):
    source_root = tmp_path / "library"
    old_dir = source_root / "paperless" / "2025-09-01" / "paperless-old"
    new_dir = source_root / "paperless" / "2025-09-02" / "paperless-new"
    old_dir.mkdir(parents=True)
    new_dir.mkdir(parents=True)
    old_file = old_dir / "full.md"
    new_file = new_dir / "full.md"
    old_file.write_text("old", encoding="utf-8")
    new_file.write_text("new", encoding="utf-8")

    matched = iter_windowed_source_files(
        source_root=source_root,
        source_type="paperless",
        window=build_source_window(start="20250902", end="20250902"),
    )

    assert [item.file_path for item in matched] == [new_file]
