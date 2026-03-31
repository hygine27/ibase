from __future__ import annotations

from datetime import datetime, timezone
import json

from ibase.up import (
    MARKET_INTELLIGENCE_JSON_VERSION,
    build_market_intelligence_push_requests,
)


def test_build_market_intelligence_push_requests_uses_content_field(tmp_path):
    source_root = tmp_path / "library"
    file_path = source_root / "market-intelligence" / "2026-03-29" / "market-intel-demo__测试情报.json"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": "abc123",
        "createTime": "2026-03-29 20:16:01",
        "contentType": "plain",
        "userNickName": "猫投鹰情报员",
        "labelList": [{"name": "即时情报"}],
        "content": "【测试情报】这是第一段。\n\n第二段补充 2026 年行业变化。",
    }
    file_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    requests = build_market_intelligence_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 30, tzinfo=timezone.utc),
    )

    assert len(requests) == 1
    request = requests[0]
    assert request.document.source_type == "market_intelligence"
    assert request.document.source_family == "intelligence"
    assert request.document.external_id == "abc123"
    assert request.document.title == "【测试情报】这是第一段。"
    assert request.document.provider == "market-intelligence"
    assert request.document.created_at is not None
    assert request.document.created_at.tzinfo is not None
    assert request.chunk.text.startswith("【测试情报】这是第一段。")
    assert request.artifact.format == "json"
    assert request.artifact_extraction.extraction_version == MARKET_INTELLIGENCE_JSON_VERSION


def test_build_market_intelligence_push_requests_skips_empty_content(tmp_path):
    source_root = tmp_path / "library"
    file_path = source_root / "market-intelligence" / "2026-03-29" / "market-intel-demo__空内容.json"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps({"id": "abc123", "content": ""}, ensure_ascii=False), encoding="utf-8")

    requests = build_market_intelligence_push_requests(
        source_root=source_root,
        file_path=file_path,
        producer="ibase_upstream",
        observed_at=datetime(2026, 3, 30, tzinfo=timezone.utc),
    )

    assert requests == ()
