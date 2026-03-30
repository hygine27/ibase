from __future__ import annotations

from datetime import datetime, timezone

from ibase.contracts import ChunkRecord, DocumentRecord
from ibase.qd import (
    ChunkEntityProjection,
    ProjectionRecipe,
    build_chunk_projection,
    build_online_evidence_filter,
    build_sparse_text_projection,
)


def _build_document() -> DocumentRecord:
    return DocumentRecord(
        doc_id="doc-001",
        source_type="onepage_stock",
        source_family="onepage",
        source_path="library/onepage-stock/doc-001.md",
        observed_at=datetime(2026, 3, 29, tzinfo=timezone.utc),
        content_hash="doc-hash",
        ingest_status="chunk_ready",
    )


def _build_chunk() -> ChunkRecord:
    return ChunkRecord(
        chunk_id="chunk-001",
        doc_id="doc-001",
        artifact_id="artifact-001",
        extraction_id="extract-001",
        chunk_type="section",
        chunk_version="v1",
        extraction_version="ext-v1",
        source_type="onepage_stock",
        title="收入增长",
        section_path=("经营情况", "收入"),
        text="  2025 年收入同比增长 20% 。\n\n  毛利率改善。 ",
        content_hash="chunk-hash",
        order_index=1,
        unit_start_ordinal=10,
        unit_end_ordinal=12,
        published_at=datetime(2026, 3, 28, tzinfo=timezone.utc),
        quality_score=0.88,
    )


def test_sparse_text_projection_uses_frozen_block_order():
    projection = build_sparse_text_projection(
        " 标题 ",
        (" 一级 ", "二级"),
        " 正文\n\n内容 ",
    )

    assert projection == "标题\n\n一级 > 二级\n\n正文\n\n内容"


def test_projection_hash_changes_when_payload_or_models_change():
    document = _build_document()
    chunk = _build_chunk()
    entity_projection = ChunkEntityProjection(
        entity_ids=("ent-001",),
        canonical_symbols=("600000.SH",),
    )
    recipe = ProjectionRecipe(
        dense_model="dense-v1",
        sparse_model="sparse-v1",
    )

    first = build_chunk_projection(document, chunk, entity_projection, recipe)
    second = build_chunk_projection(document, chunk, entity_projection, recipe)
    changed_recipe = ProjectionRecipe(
        dense_model="dense-v2",
        sparse_model="sparse-v1",
    )
    changed_payload = build_chunk_projection(
        document,
        chunk,
        ChunkEntityProjection(entity_ids=("ent-001", "ent-002")),
        recipe,
    )

    assert first.projection_hash == second.projection_hash
    assert first.projection_hash != build_chunk_projection(
        document,
        chunk,
        entity_projection,
        changed_recipe,
    ).projection_hash
    assert first.projection_hash != changed_payload.projection_hash


def test_online_filter_always_forces_is_active():
    filter_spec = build_online_evidence_filter(
        source_types=("market_intelligence",),
        canonical_symbols=("600000.SH",),
    )

    payload = filter_spec.to_payload_filter()

    assert payload["is_active"] is True
    assert payload["source_type"] == ["market_intelligence"]
    assert payload["canonical_symbols"] == ["600000.SH"]
