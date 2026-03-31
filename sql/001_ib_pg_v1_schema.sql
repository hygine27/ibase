-- iBase PostgreSQL v1 schema
-- Module: IB-PG
-- Notes:
-- 1. Database name is expected to be `ibase`; schema stays `public`.
-- 2. This file intentionally covers only PG facts / state / audit. No vectors, no raw blobs.
-- 3. `extraction_units` remain in file-based manifests and do not get a PG table in v1.
-- 4. Cross-table semantic check `chunks.extraction_id -> artifact_extractions.artifact_id = chunks.artifact_id`
--    is explicitly enforced by IB-GW at application layer, not by a PG CHECK constraint.
-- 5. Fields not yet frozen as hard enums in the design remain plain `text` on purpose:
--    `source_family`, `artifact_type`, `entity_type`, `trigger_source`, `rerank_policy`.

-- ---------------------------------------------------------------------------
-- 1. Core facts: documents
-- ---------------------------------------------------------------------------

create table public.documents (
    doc_id text primary key,
    source_type text not null,
    source_family text not null,
    external_id text null,
    title text null,
    language text null,
    source_path text not null,
    created_at timestamptz null,
    observed_at timestamptz not null,
    published_at timestamptz null,
    author text null,
    provider text null,
    content_hash text not null,
    ingest_status text not null,
    lifecycle_status text not null,
    raw_metadata jsonb not null default '{}'::jsonb,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint documents_source_type_chk check (
        source_type in (
            'onepage_stock',
            'onepage_industry',
            'paperless',
            'market_intelligence',
            'reference'
        )
    ),
    constraint documents_ingest_status_chk check (
        ingest_status in ('discovered', 'artifact_ready', 'chunk_ready', 'failed')
    ),
    constraint documents_lifecycle_status_chk check (
        lifecycle_status in ('active', 'superseded', 'hidden')
    ),
    constraint documents_raw_metadata_type_chk check (
        jsonb_typeof(raw_metadata) = 'object'
    )
);

create unique index documents_source_type_source_path_uidx
    on public.documents (source_type, source_path);

create unique index documents_source_type_external_id_uidx
    on public.documents (source_type, external_id)
    where external_id is not null;

create index documents_source_type_published_at_idx
    on public.documents (source_type, published_at desc);

create index documents_lifecycle_status_published_at_idx
    on public.documents (lifecycle_status, published_at desc);

create index documents_content_hash_idx
    on public.documents (content_hash);

-- ---------------------------------------------------------------------------
-- 2. Core facts: artifacts
-- ---------------------------------------------------------------------------

create table public.artifacts (
    artifact_id text primary key,
    doc_id text not null references public.documents(doc_id),
    artifact_type text not null,
    artifact_role text not null,
    format text not null,
    path text not null,
    mime_type text null,
    content_hash text not null,
    byte_size bigint null,
    parser_name text null,
    parser_version text null,
    generated_at timestamptz null,
    is_primary boolean not null default false,
    status text not null,
    artifact_metadata jsonb not null default '{}'::jsonb,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint artifacts_artifact_role_chk check (
        artifact_role in ('primary_text', 'structural', 'auxiliary', 'preview')
    ),
    constraint artifacts_status_chk check (
        status in ('available', 'missing', 'failed', 'inactive')
    ),
    constraint artifacts_byte_size_chk check (
        byte_size is null or byte_size >= 0
    ),
    constraint artifacts_metadata_type_chk check (
        jsonb_typeof(artifact_metadata) = 'object'
    )
);

create unique index artifacts_doc_id_path_uidx
    on public.artifacts (doc_id, path);

create index artifacts_doc_id_artifact_role_idx
    on public.artifacts (doc_id, artifact_role);

create index artifacts_doc_id_is_primary_idx
    on public.artifacts (doc_id, is_primary);

create index artifacts_content_hash_idx
    on public.artifacts (content_hash);

-- ---------------------------------------------------------------------------
-- 3. Core facts: artifact_extractions
-- ---------------------------------------------------------------------------

create table public.artifact_extractions (
    extraction_id text primary key,
    doc_id text not null references public.documents(doc_id),
    artifact_id text not null references public.artifacts(artifact_id),
    extraction_version text not null,
    extractor_name text not null,
    extractor_config_hash text not null,
    manifest_path text not null,
    manifest_format text not null,
    manifest_hash text not null,
    unit_count integer not null,
    status text not null,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint artifact_extractions_status_chk check (
        status in ('available', 'failed', 'superseded')
    ),
    constraint artifact_extractions_manifest_format_chk check (
        manifest_format in ('jsonl', 'parquet')
    ),
    constraint artifact_extractions_unit_count_chk check (
        unit_count >= 0
    )
);

create unique index artifact_extractions_artifact_ver_cfg_uidx
    on public.artifact_extractions (artifact_id, extraction_version, extractor_config_hash);

create unique index artifact_extractions_manifest_path_uidx
    on public.artifact_extractions (manifest_path);

create index artifact_extractions_doc_artifact_created_idx
    on public.artifact_extractions (doc_id, artifact_id, created_ts desc);

create index artifact_extractions_artifact_ver_created_idx
    on public.artifact_extractions (artifact_id, extraction_version, created_ts desc);

create index artifact_extractions_status_created_idx
    on public.artifact_extractions (status, created_ts desc);

-- ---------------------------------------------------------------------------
-- 4. Core facts: chunks
-- ---------------------------------------------------------------------------
-- `citation_anchor` is a derived snapshot. The authority columns are:
-- page_start, page_end, section_path, extraction_id, unit_start_ordinal, unit_end_ordinal.
-- Any update to those authority columns must regenerate `citation_anchor` in the same transaction.

create table public.chunks (
    chunk_id text primary key,
    doc_id text not null references public.documents(doc_id),
    artifact_id text not null references public.artifacts(artifact_id),
    extraction_id text not null references public.artifact_extractions(extraction_id),
    chunk_type text not null,
    chunk_version text not null,
    extraction_version text not null,
    -- Redundant copy of documents.source_type for retrieval-time filtering / backfill efficiency.
    -- IB-GW must keep this field consistent with documents.source_type.
    -- If the source_type enum expands, both documents_source_type_chk and chunks_source_type_chk
    -- must be updated together.
    source_type text not null,
    title text null,
    section_path text[] not null default '{}'::text[],
    text text not null,
    text_short text null,
    page_start integer null,
    page_end integer null,
    order_index integer not null,
    unit_start_ordinal integer not null,
    unit_end_ordinal integer not null,
    citation_anchor jsonb not null,
    content_hash text not null,
    char_count integer null,
    token_estimate integer null,
    quality_score numeric(6,4) null,
    ocr_noise_score numeric(6,4) null,
    entity_density numeric(6,4) null,
    numeric_density numeric(6,4) null,
    published_at timestamptz null,
    is_active boolean not null default true,
    chunk_metadata jsonb not null default '{}'::jsonb,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint chunks_chunk_type_chk check (
        chunk_type in (
            'section',
            'paragraph_group',
            'bullet_list',
            'table',
            'caption',
            'mixed'
        )
    ),
    constraint chunks_source_type_chk check (
        source_type in (
            'onepage_stock',
            'onepage_industry',
            'paperless',
            'market_intelligence',
            'reference'
        )
    ),
    constraint chunks_order_index_chk check (
        order_index >= 0
    ),
    constraint chunks_page_start_chk check (
        page_start is null or page_start >= 1
    ),
    constraint chunks_page_end_chk check (
        page_end is null or page_end >= 1
    ),
    constraint chunks_page_range_chk check (
        page_start is null or page_end is null or page_end >= page_start
    ),
    constraint chunks_unit_start_ordinal_chk check (
        unit_start_ordinal >= 0
    ),
    constraint chunks_unit_end_ordinal_chk check (
        unit_end_ordinal >= unit_start_ordinal
    ),
    constraint chunks_char_count_chk check (
        char_count is null or char_count >= 0
    ),
    constraint chunks_token_estimate_chk check (
        token_estimate is null or token_estimate >= 0
    ),
    constraint chunks_quality_score_chk check (
        quality_score is null or (quality_score >= 0 and quality_score <= 1)
    ),
    constraint chunks_ocr_noise_score_chk check (
        ocr_noise_score is null or (ocr_noise_score >= 0 and ocr_noise_score <= 1)
    ),
    constraint chunks_entity_density_chk check (
        entity_density is null or (entity_density >= 0 and entity_density <= 1)
    ),
    constraint chunks_numeric_density_chk check (
        numeric_density is null or (numeric_density >= 0 and numeric_density <= 1)
    ),
    constraint chunks_citation_anchor_type_chk check (
        jsonb_typeof(citation_anchor) = 'object'
    ),
    constraint chunks_citation_anchor_keys_chk check (
        citation_anchor ?& array[
            'doc_id',
            'artifact_id',
            'extraction_id',
            'unit_start_ordinal',
            'unit_end_ordinal'
        ]
    ),
    constraint chunks_metadata_type_chk check (
        jsonb_typeof(chunk_metadata) = 'object'
    )
);

create unique index chunks_artifact_version_order_uidx
    on public.chunks (artifact_id, chunk_version, order_index);

create index chunks_doc_active_order_idx
    on public.chunks (doc_id, is_active, order_index);

create index chunks_artifact_order_idx
    on public.chunks (artifact_id, order_index);

create index chunks_extraction_order_idx
    on public.chunks (extraction_id, order_index);

create index chunks_source_type_published_at_idx
    on public.chunks (source_type, published_at desc);

create index chunks_is_active_published_at_idx
    on public.chunks (is_active, published_at desc);

create index chunks_section_path_gin_idx
    on public.chunks using gin (section_path);

-- ---------------------------------------------------------------------------
-- 5. Core facts: entities
-- ---------------------------------------------------------------------------

create table public.entities (
    entity_id text primary key,
    entity_type text not null,
    canonical_name text not null,
    aliases text[] not null default '{}'::text[],
    external_keys jsonb not null default '{}'::jsonb,
    status text not null,
    entity_metadata jsonb not null default '{}'::jsonb,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint entities_status_chk check (
        status in ('active', 'merged', 'inactive')
    ),
    constraint entities_external_keys_type_chk check (
        jsonb_typeof(external_keys) = 'object'
    ),
    constraint entities_metadata_type_chk check (
        jsonb_typeof(entity_metadata) = 'object'
    )
);

create unique index entities_entity_type_canonical_name_uidx
    on public.entities (entity_type, canonical_name);

create index entities_aliases_gin_idx
    on public.entities using gin (aliases);

-- ---------------------------------------------------------------------------
-- 6. Core facts: entity_relations
-- ---------------------------------------------------------------------------
-- One semantic relation should occupy one row. Provenance is aggregated in `sources`.

create table public.entity_relations (
    relation_id text primary key,
    entity_id text not null references public.entities(entity_id),
    doc_id text null references public.documents(doc_id),
    chunk_id text null references public.chunks(chunk_id),
    subject_kind text not null,
    relation_type text not null,
    confidence numeric(6,4) null,
    sources text[] not null default '{system}'::text[],
    evidence_span jsonb not null default '{}'::jsonb,
    as_of_date date null,
    is_primary boolean not null default false,
    relation_metadata jsonb not null default '{}'::jsonb,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint entity_relations_subject_kind_chk check (
        subject_kind in ('document', 'chunk')
    ),
    constraint entity_relations_relation_type_chk check (
        relation_type in (
            'about',
            'mentions',
            'compares',
            'belongs_to_industry',
            'belongs_to_concept',
            'discusses_event',
            'references_product'
        )
    ),
    constraint entity_relations_subject_fk_chk check (
        (subject_kind = 'document' and doc_id is not null and chunk_id is null)
        or
        (subject_kind = 'chunk' and chunk_id is not null and doc_id is null)
    ),
    constraint entity_relations_confidence_chk check (
        confidence is null or (confidence >= 0 and confidence <= 1)
    ),
    constraint entity_relations_sources_chk check (
        cardinality(sources) >= 1
    ),
    constraint entity_relations_evidence_span_type_chk check (
        jsonb_typeof(evidence_span) = 'object'
    ),
    constraint entity_relations_metadata_type_chk check (
        jsonb_typeof(relation_metadata) = 'object'
    )
);

create unique index entity_relations_doc_null_date_uidx
    on public.entity_relations (doc_id, entity_id, relation_type)
    where doc_id is not null and as_of_date is null;

create unique index entity_relations_doc_with_date_uidx
    on public.entity_relations (doc_id, entity_id, relation_type, as_of_date)
    where doc_id is not null and as_of_date is not null;

create unique index entity_relations_chunk_null_date_uidx
    on public.entity_relations (chunk_id, entity_id, relation_type)
    where chunk_id is not null and as_of_date is null;

create unique index entity_relations_chunk_with_date_uidx
    on public.entity_relations (chunk_id, entity_id, relation_type, as_of_date)
    where chunk_id is not null and as_of_date is not null;

create index entity_relations_entity_relation_type_idx
    on public.entity_relations (entity_id, relation_type);

create index entity_relations_doc_relation_type_idx
    on public.entity_relations (doc_id, relation_type);

create index entity_relations_chunk_relation_type_idx
    on public.entity_relations (chunk_id, relation_type);

create index entity_relations_as_of_date_idx
    on public.entity_relations (as_of_date);

-- ---------------------------------------------------------------------------
-- 7. Async projection state: qdrant_sync_state
-- ---------------------------------------------------------------------------
-- `syncing_started_at` is meaningful only while `sync_status = 'syncing'`.
-- IB-JR should set it when claiming work, and clear it when transitioning to
-- `synced` or `failed`, so finished rows do not retain stale in-flight timestamps.
-- `point_id` is the Qdrant-facing point identity, not the business `chunk_id`.
-- It is stored as PostgreSQL `uuid` to match Qdrant's accepted point-id types.
-- IB-GW / IB-JR derive it deterministically from `chunk_id` via a frozen UUID5 namespace.

create table public.qdrant_sync_state (
    chunk_id text primary key references public.chunks(chunk_id),
    collection_name text not null,
    point_id uuid not null,
    projection_hash text not null,
    synced_projection_hash text null,
    synced_chunk_version text null,
    synced_dense_model text null,
    synced_sparse_model text null,
    sync_status text not null,
    lock_version integer not null default 0,
    retry_count integer not null default 0,
    syncing_started_at timestamptz null,
    last_enqueued_at timestamptz null,
    last_attempted_at timestamptz null,
    last_synced_at timestamptz null,
    last_error_code text null,
    last_error_message text null,
    created_ts timestamptz not null,
    updated_ts timestamptz not null,
    constraint qdrant_sync_state_sync_status_chk check (
        sync_status in ('pending', 'enqueued', 'syncing', 'synced', 'failed', 'stale')
    ),
    constraint qdrant_sync_state_lock_version_chk check (
        lock_version >= 0
    ),
    constraint qdrant_sync_state_retry_count_chk check (
        retry_count >= 0
    ),
    constraint qdrant_sync_state_syncing_started_at_chk check (
        sync_status <> 'syncing' or syncing_started_at is not null
    )
);

create unique index qdrant_sync_state_collection_point_uidx
    on public.qdrant_sync_state (collection_name, point_id);

create index qdrant_sync_state_status_attempted_idx
    on public.qdrant_sync_state (sync_status, last_attempted_at);

create index qdrant_sync_state_collection_status_idx
    on public.qdrant_sync_state (collection_name, sync_status);

create index qdrant_sync_state_updated_ts_idx
    on public.qdrant_sync_state (updated_ts desc);

-- ---------------------------------------------------------------------------
-- 8. Pipeline audit: pipeline_runs
-- ---------------------------------------------------------------------------

create table public.pipeline_runs (
    run_id text primary key,
    doc_id text null references public.documents(doc_id),
    artifact_id text null references public.artifacts(artifact_id),
    extraction_id text null references public.artifact_extractions(extraction_id),
    chunk_id text null references public.chunks(chunk_id),
    stage text not null,
    trigger_source text not null,
    status text not null,
    input_version text null,
    output_version text null,
    job_payload jsonb not null default '{}'::jsonb,
    error_code text null,
    error_message text null,
    queued_at timestamptz null,
    started_at timestamptz null,
    finished_at timestamptz null,
    created_ts timestamptz not null,
    constraint pipeline_runs_stage_chk check (
        stage in (
            'ingest',
            'artifact_discovery',
            'extract',
            'chunk',
            'enrich',
            'embed',
            'sync_qdrant',
            'reembed',
            'rebuild'
        )
    ),
    constraint pipeline_runs_status_chk check (
        status in ('queued', 'running', 'succeeded', 'failed', 'cancelled')
    ),
    constraint pipeline_runs_job_payload_type_chk check (
        jsonb_typeof(job_payload) = 'object'
    ),
    constraint pipeline_runs_has_subject_chk check (
        num_nonnulls(doc_id, artifact_id, extraction_id, chunk_id) >= 1
    ),
    constraint pipeline_runs_started_after_queued_chk check (
        queued_at is null or started_at is null or started_at >= queued_at
    ),
    constraint pipeline_runs_finished_after_started_chk check (
        started_at is null or finished_at is null or finished_at >= started_at
    )
);

create index pipeline_runs_stage_status_queued_idx
    on public.pipeline_runs (stage, status, queued_at);

create index pipeline_runs_doc_stage_created_idx
    on public.pipeline_runs (doc_id, stage, created_ts desc);

create index pipeline_runs_artifact_stage_created_idx
    on public.pipeline_runs (artifact_id, stage, created_ts desc);

create index pipeline_runs_extraction_stage_created_idx
    on public.pipeline_runs (extraction_id, stage, created_ts desc);

create index pipeline_runs_chunk_stage_created_idx
    on public.pipeline_runs (chunk_id, stage, created_ts desc);

-- ---------------------------------------------------------------------------
-- 9. Retrieval audit: retrieval_queries
-- ---------------------------------------------------------------------------
-- `query_type` and `bundle_type` intentionally start with the same enum set in v1,
-- but they are separate fields with separate semantics:
-- - `query_type` describes the caller intent / retrieval path
-- - `bundle_type` describes the returned packaging strategy
-- Keep them independent so they can diverge in later versions without a column split.

create table public.retrieval_queries (
    query_id text primary key,
    caller_id text not null,
    session_id text null,
    query_type text not null,
    bundle_type text not null,
    query_snapshot jsonb not null,
    top_k integer not null,
    target_entity_ids text[] not null default '{}'::text[],
    keywords text[] not null default '{}'::text[],
    source_types text[] not null default '{}'::text[],
    time_range jsonb not null default '{}'::jsonb,
    rerank_policy text null,
    generator_version text not null,
    status text not null,
    hit_count integer not null default 0,
    coverage_summary jsonb not null default '{}'::jsonb,
    warnings jsonb not null default '[]'::jsonb,
    requested_at timestamptz not null,
    completed_at timestamptz null,
    constraint retrieval_queries_query_type_chk check (
        query_type in (
            'company_profile',
            'theme_research',
            'event_review',
            'document_lookup',
            'ad_hoc_search'
        )
    ),
    constraint retrieval_queries_bundle_type_chk check (
        bundle_type in (
            'company_profile',
            'theme_research',
            'event_review',
            'document_lookup',
            'ad_hoc_search'
        )
    ),
    constraint retrieval_queries_status_chk check (
        status in ('succeeded', 'empty', 'failed')
    ),
    constraint retrieval_queries_top_k_chk check (
        top_k > 0
    ),
    constraint retrieval_queries_hit_count_chk check (
        hit_count >= 0
    ),
    constraint retrieval_queries_snapshot_type_chk check (
        jsonb_typeof(query_snapshot) = 'object'
    ),
    constraint retrieval_queries_time_range_type_chk check (
        jsonb_typeof(time_range) = 'object'
    ),
    constraint retrieval_queries_coverage_summary_type_chk check (
        jsonb_typeof(coverage_summary) = 'object'
    ),
    constraint retrieval_queries_warnings_type_chk check (
        jsonb_typeof(warnings) = 'array'
    ),
    constraint retrieval_queries_completed_after_requested_chk check (
        completed_at is null or completed_at >= requested_at
    )
);

create index retrieval_queries_caller_requested_idx
    on public.retrieval_queries (caller_id, requested_at desc);

create index retrieval_queries_caller_session_requested_idx
    on public.retrieval_queries (caller_id, session_id, requested_at desc);

create index retrieval_queries_requested_idx
    on public.retrieval_queries (requested_at desc);

create index retrieval_queries_query_type_requested_idx
    on public.retrieval_queries (query_type, requested_at desc);

create index retrieval_queries_target_entity_ids_gin_idx
    on public.retrieval_queries using gin (target_entity_ids);

-- ---------------------------------------------------------------------------
-- 10. Retrieval audit: retrieval_hits
-- ---------------------------------------------------------------------------
-- `score` is the final post-dedupe comparable ranking score.
-- Raw component scores remain in dense_score / sparse_score / rerank_score.
-- `rank` is application-layer generated by IB-GW before insert/upsert:
-- it must be assigned from 1 in continuous order after final score sorting.
-- PG enforces uniqueness of (query_id, rank), but continuity itself is enforced by IB-GW.

create table public.retrieval_hits (
    query_id text not null references public.retrieval_queries(query_id),
    chunk_id text not null references public.chunks(chunk_id),
    rank integer not null,
    score numeric(10,6) not null,
    dense_score numeric(10,6) null,
    sparse_score numeric(10,6) null,
    rerank_score numeric(10,6) null,
    score_breakdown jsonb not null default '{}'::jsonb,
    match_reasons jsonb not null default '[]'::jsonb,
    dedupe_group text null,
    selected_as_representative boolean not null default false,
    created_ts timestamptz not null,
    constraint retrieval_hits_pkey primary key (query_id, chunk_id),
    constraint retrieval_hits_rank_chk check (
        rank > 0
    ),
    constraint retrieval_hits_score_breakdown_type_chk check (
        jsonb_typeof(score_breakdown) = 'object'
    ),
    constraint retrieval_hits_match_reasons_type_chk check (
        jsonb_typeof(match_reasons) = 'array'
    )
);

create unique index retrieval_hits_query_rank_uidx
    on public.retrieval_hits (query_id, rank);

create index retrieval_hits_chunk_created_idx
    on public.retrieval_hits (chunk_id, created_ts desc);
