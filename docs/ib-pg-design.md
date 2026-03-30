# IB-PG Detailed Design

日期：2026-03-28  
状态：待 review  
模块：`IB-PG`  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)
- [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
- [storage.md](/home/yh/.openclaw/workspace/projects/ibase/docs/storage.md)

目标：冻结 `IB-PG` 作为 `iBase` system of record 的详细设计，明确 PostgreSQL 中哪些表必须存在、每张表的职责是什么、主外键与唯一约束如何定义、哪些字段是查询和审计的关键字段，以及哪些对象暂时不进入 PostgreSQL

## 1. 文档定位

这份文档只回答 `IB-PG` 的设计问题，不回答：

- Qdrant collection 怎么建
- Gateway API 如何具体实现
- Celery task 如何编码
- 上游脚本如何解析 PDF

这里要定死的是：

- `IB-PG` 到底存什么
- 为什么存这些，不存那些
- 表之间怎么串起来
- 哪些字段后面不能轻易改

如果这一层不先冻结，后面的 `IB-QD`、`IB-GW`、`IB-JR` 都会失去稳定边界。

## 2. 冻结结论先行

`IB-PG` 的角色不是全文检索引擎，也不是原文文件仓库。

`IB-PG` 只做三件事：

1. 维护 system of record
   - `document`
   - `artifact`
   - `artifact_extraction`
   - `chunk`
   - `entity`
   - `entity_relation`
2. 维护投影与异步同步状态
   - `qdrant_sync_state`
   - `pipeline_runs`
3. 维护检索审计日志
   - `retrieval_queries`
   - `retrieval_hits`

一句话：

- 原文 truth 在文件系统
- 检索 projection 在 Qdrant
- 对象身份、关系、状态、审计 truth 在 `IB-PG`

## 3. 数据库边界

### 3.1 数据库与 schema

当前建议：

- 数据库：`ibase`
- schema：`public`

当前不新建 `ibase` 同名 schema，避免无意义重复。

### 3.2 主键策略

对正式领域对象，v1 直接使用稳定业务 ID 作为主键：

- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_id`
- `entity_id`
- `relation_id`
- `query_id`
- `run_id`

原因：

- 这些 ID 本身就是跨模块 contract 的锚点
- `chunk_id` 还要直接作为 Qdrant `point.id`
- 不需要再维护一层“内部自增 ID -> 外部稳定 ID”的双重映射

例外：

- `retrieval_hits` 不单独引入 `hit_id`
- 直接使用复合主键 `(query_id, chunk_id)`

### 3.3 类型策略

当前统一约定：

- 时间戳统一使用 `timestamptz`
- 日期统一使用 `date`
- 文本主字段使用 `text`
- 弹性结构字段使用 `jsonb`
- 有序层级字段优先使用 `text[]`
- 分数统一用 `numeric`

### 3.4 PostgreSQL 不做什么

`IB-PG` 在 v1 不负责：

- 保存 raw artifact 全文
- 保存 row-per-unit 的 extraction 明细
- 保存 dense / sparse embedding
- 作为主 FTS 引擎
- 保存长期唯一真相形式的 `retrieval_bundle`

因此：

- 不在 `IB-PG` 中建立向量字段
- 不在 `IB-PG` 中建立 chunk 正文的主全文检索索引
- 不把 bundle 当事实层持久化

### 3.5 枚举字段策略

本版文档中的枚举字段先统一写成 `text`，这是为了先冻结领域边界，再冻结最终枚举集合。

但这不代表最终 schema 也保持“裸 `text` 无约束”。

当前明确约定：

- v1 不使用 PostgreSQL `enum type`
- v1 schema freeze 时，这些字段必须统一落为 `text + check constraint`

原因：

- `enum type` 迁移成本更高，不适合当前仍在收敛阶段的对象模型
- `text + check constraint` 更容易演进，也足够强制合法值边界

因此，本文件里的以下字段虽然当前先写 `text`，但在落 migration 时必须补数据库级约束：

- `documents.source_type`
- `documents.ingest_status`
- `documents.lifecycle_status`
- `artifacts.artifact_role`
- `artifacts.status`
- `artifact_extractions.status`
- `chunks.chunk_type`
- `entity_relations.relation_type`
- `qdrant_sync_state.sync_status`
- `pipeline_runs.stage`
- `pipeline_runs.status`
- `retrieval_queries.status`

## 4. v1 表清单

### 4.1 必须存在的表

| 表名 | 模块职责 | 是否 source of truth |
| --- | --- | --- |
| `documents` | 原始资料逻辑身份 | 是 |
| `artifacts` | 文档可消费载体登记 | 是 |
| `artifact_extractions` | artifact extraction 运行与 manifest 登记 | 是 |
| `chunks` | 正式检索资产与引用锚点 | 是 |
| `entities` | 归一化实体 | 是 |
| `entity_relations` | 文档或 chunk 到实体的关系 | 是 |
| `qdrant_sync_state` | chunk 到 Qdrant 的投影状态 | 是，限同步状态真相 |
| `pipeline_runs` | ingest / extract / chunk / sync 运行审计 | 是，限流程审计真相 |
| `retrieval_queries` | 查询日志与 bundle 元数据快照 | 是，限查询审计真相 |
| `retrieval_hits` | 查询命中明细 | 是，限查询审计真相 |

### 4.2 v1 明确不建的表

以下对象当前不单独建表：

- `retrieval_bundles`
  - bundle 是查询时视图，不是持久事实层。
- `chunk_embeddings`
  - embedding projection 由 `IB-QD` 承担。
- `artifact_blobs`
  - artifact 原文继续留在文件系统。
- `extraction_units`
  - row-per-unit 明细保留在 extraction manifest 中，不进入 PG 核心事实层。
- `document_versions`
  - v1 先通过状态字段与 run 审计控制，不引入重版本表。
- `chunk_unit_maps`
  - v1 先用 `extraction_id + unit ordinal range` 表达连续 unit 范围。

这六个点是有意克制，不是遗漏。

## 5. 表分组与关系

### 5.1 核心事实链

```text
documents
  └─< artifacts
       └─< artifact_extractions
            └─< chunks
```

### 5.2 语义关系链

```text
entities
  └─< entity_relations >─ documents
  └─< entity_relations >─ chunks
```

### 5.3 异步投影与审计链

```text
chunks
  └─1 qdrant_sync_state

documents / artifacts / artifact_extractions / chunks
  └─< pipeline_runs

retrieval_queries
  └─< retrieval_hits >─ chunks
```

## 6. 表级详细设计

### 6.1 `documents`

职责：

- 表示“这份资料被系统登记了”
- 作为所有下游对象的逻辑根

主键：

- `doc_id text primary key`

关键字段：

- `source_type text not null`
- `source_family text not null`
- `external_id text null`
- `title text null`
- `language text null`
- `source_path text not null`
- `created_at timestamptz null`
- `observed_at timestamptz not null`
- `published_at timestamptz null`
- `author text null`
- `provider text null`
- `content_hash text not null`
- `ingest_status text not null`
- `lifecycle_status text not null`
- `raw_metadata jsonb not null default '{}'::jsonb`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (source_type, source_path)`
- `unique (source_type, external_id)` where `external_id is not null`

建议索引：

- `(source_type, published_at desc)`
- `(lifecycle_status, published_at desc)`
- `(content_hash)`

状态字段初始枚举：

- `ingest_status`
  - `discovered`
  - `artifact_ready`
  - `chunk_ready`
  - `failed`
- `lifecycle_status`
  - `active`
  - `superseded`
  - `hidden`

设计说明：

- `documents` 不保存全文正文。
- `source_path` 必须可回到 raw source。
- `content_hash` 用于去重和重入库判断，不直接替代 `doc_id`。

### 6.2 `artifacts`

职责：

- 记录 `document` 的全部实际可消费载体
- 区分主文本、结构文件、辅助文件、预览文件

主键：

- `artifact_id text primary key`

外键：

- `doc_id text not null references documents(doc_id)`

关键字段：

- `artifact_type text not null`
- `artifact_role text not null`
- `format text not null`
- `path text not null`
- `mime_type text null`
- `content_hash text not null`
- `byte_size bigint null`
- `parser_name text null`
- `parser_version text null`
- `generated_at timestamptz null`
- `is_primary boolean not null default false`
- `status text not null`
- `artifact_metadata jsonb not null default '{}'::jsonb`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (doc_id, path)`

建议索引：

- `(doc_id, artifact_role)`
- `(doc_id, is_primary)`
- `(content_hash)`

状态字段初始枚举：

- `artifact_role`
  - `primary_text`
  - `structural`
  - `auxiliary`
  - `preview`
- `status`
  - `available`
  - `missing`
  - `failed`
  - `inactive`

设计说明：

- 同一 `document` 可以有多个 artifact。
- `preview` 类 artifact 明确不进入事实主链。
- `path` 指向文件系统，不搬运大文件正文进 PG。

### 6.3 `artifact_extractions`

职责：

- 记录某个 `artifact` 的一次 extraction 运行
- 为 chunking 提供稳定的 `extraction_id`
- 通过 manifest 把 row-per-unit 明细留在文件系统而不是塞进 PG

主键：

- `extraction_id text primary key`

外键：

- `doc_id text not null references documents(doc_id)`
- `artifact_id text not null references artifacts(artifact_id)`

关键字段：

- `extraction_version text not null`
- `extractor_name text not null`
- `extractor_config_hash text not null`
- `manifest_path text not null`
- `manifest_format text not null`
- `manifest_hash text not null`
- `unit_count integer not null`
- `status text not null`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (artifact_id, extraction_version, extractor_config_hash)`
- `unique (manifest_path)`

建议索引：

- `(doc_id, artifact_id, created_ts desc)`
- `(artifact_id, extraction_version, created_ts desc)`
- `(status, created_ts desc)`

状态字段初始枚举：

- `available`
- `failed`
- `superseded`

设计说明：

- `artifact_extractions` 是 PG 中对 extraction 运行的正式登记对象。
- unit 明细不逐条进 PG，而是存放在 `manifest_path` 指向的 extraction manifest 中。
- manifest 建议使用 `jsonl` 或 `parquet`，但这属于文件 contract，不属于 PG schema。
- 新版本 extraction 通过新增一条 `artifact_extractions` 记录表达，不覆盖旧记录。
- `manifest_hash` 用于完整性校验，不参与唯一性定义。
- `manifest_path` 必须全局唯一；同一路径出现两条记录，说明 manifest 被重复登记或被原位改写，这两种情况都应视为错误。
- v1 在这里直接冻结最小 manifest contract：
  - manifest 必须可按 `unit_ordinal` 稳定顺序读取
  - `unit_ordinal` 必须从 `0` 开始连续编号
  - 每个 unit 至少包含：
    - `unit_ordinal`
    - `unit_type`
    - `section_path`
    - `text`
    - `page_start`
    - `page_end`
    - `char_count`
    - `token_estimate`
    - `content_hash`
  - 同一个 `extraction_id` 对应的 manifest 一旦发布，不允许原位改写
- `chunks` 对 `extraction_id + unit ordinal range` 的依赖，建立在这个已冻结的 manifest contract 之上。

### 6.4 `chunks`

职责：

- 保存正式进入主链的检索资产
- 持有稳定 `chunk_id` 和 `citation_anchor`
- 作为 `IB-QD` 的唯一投影源

主键：

- `chunk_id text primary key`

外键：

- `doc_id text not null references documents(doc_id)`
- `artifact_id text not null references artifacts(artifact_id)`
- `extraction_id text not null references artifact_extractions(extraction_id)`

关键字段：

- `chunk_type text not null`
- `chunk_version text not null`
- `extraction_version text not null`
- `source_type text not null`
- `title text null`
- `section_path text[] not null default '{}'::text[]`
- `text text not null`
- `text_short text null`
- `page_start integer null`
- `page_end integer null`
- `order_index integer not null`
- `unit_start_ordinal integer not null`
- `unit_end_ordinal integer not null`
- `citation_anchor jsonb not null`
- `content_hash text not null`
- `char_count integer null`
- `token_estimate integer null`
- `quality_score numeric(6,4) null`
- `ocr_noise_score numeric(6,4) null`
- `entity_density numeric(6,4) null`
- `numeric_density numeric(6,4) null`
- `published_at timestamptz null`
- `is_active boolean not null default true`
- `chunk_metadata jsonb not null default '{}'::jsonb`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (artifact_id, chunk_version, order_index)`

建议索引：

- `(doc_id, is_active, order_index)`
- `(artifact_id, order_index)`
- `(extraction_id, order_index)`
- `(source_type, published_at desc)`
- `(is_active, published_at desc)`
- `gin (section_path)`

必须校验：

- `page_end >= page_start` if both not null
- `unit_start_ordinal >= 0`
- `unit_end_ordinal >= unit_start_ordinal`
- `extraction_id` 所属的 `artifact_extractions.artifact_id` 必须等于 `chunks.artifact_id`
- `citation_anchor` 至少包含：
  - `doc_id`
  - `artifact_id`
  - `extraction_id`
  - `unit_start_ordinal`
  - `unit_end_ordinal`

设计说明：

- `chunks.text` 必须入 PG，因为它是正式审计对象。
- `chunks` 不直接引用 unit 行主键，而是引用 `artifact_extraction` 加 unit ordinal range。
- `chunks.artifact_id` 与 `artifact_extractions.artifact_id` 的一致性属于跨表语义约束，不能依赖普通 `check constraint`。
- v1 明确要求由 `IB-GW` 在写入 `chunks` 之前做 application-layer 强校验：
  - `select artifact_id from artifact_extractions where extraction_id = ?`
  - 返回值必须等于待写入的 `chunks.artifact_id`
- 如果不一致，整条写入按 hard failure 处理，不允许落库后再修。
- 结构列是权威来源：
  - `page_start`
  - `page_end`
  - `section_path`
  - `extraction_id`
  - `unit_start_ordinal`
  - `unit_end_ordinal`
- `citation_anchor` 是由上述结构列派生出来的快照，不是独立真相字段。
- 每次写入或更新这些结构列时，必须在同一事务内同步重生成 `citation_anchor`。
- `source_type`、`published_at` 在 `chunks` 中做有意冗余，目的是减少检索回填时的大量跨表 join。

### 6.5 `entities`

职责：

- 保存归一化后的实体主数据

主键：

- `entity_id text primary key`

关键字段：

- `entity_type text not null`
- `canonical_name text not null`
- `aliases text[] not null default '{}'::text[]`
- `external_keys jsonb not null default '{}'::jsonb`
- `status text not null`
- `entity_metadata jsonb not null default '{}'::jsonb`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (entity_type, canonical_name)`

建议索引：

- `(entity_type, canonical_name)`
- `gin (aliases)`

状态字段初始枚举：

- `status`
  - `active`
  - `merged`
  - `inactive`

设计说明：

- `entities` 是归一化层，不保存“原文出现过什么词”这类 mention 粒度事实。
- `external_keys` 先保存在 `jsonb`，后续对高频 key 再补表达式索引。

### 6.6 `entity_relations`

职责：

- 保存 `document` 或 `chunk` 到 `entity` 的显式关系

主键：

- `relation_id text primary key`

外键：

- `entity_id text not null references entities(entity_id)`
- `doc_id text null references documents(doc_id)`
- `chunk_id text null references chunks(chunk_id)`

关键字段：

- `subject_kind text not null`
- `relation_type text not null`
- `confidence numeric(6,4) null`
- `sources text[] not null default '{system}'::text[]`
- `evidence_span jsonb not null default '{}'::jsonb`
- `as_of_date date null`
- `is_primary boolean not null default false`
- `relation_metadata jsonb not null default '{}'::jsonb`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

必须校验：

- `subject_kind = 'document'` 时：
  - `doc_id is not null`
  - `chunk_id is null`
- `subject_kind = 'chunk'` 时：
  - `chunk_id is not null`
  - `doc_id is null`

建议唯一索引：

- 对 document relation，`as_of_date is null`：
  - `unique index on (doc_id, entity_id, relation_type) where doc_id is not null and as_of_date is null`
- 对 document relation，`as_of_date is not null`：
  - `unique index on (doc_id, entity_id, relation_type, as_of_date) where doc_id is not null and as_of_date is not null`
- 对 chunk relation，`as_of_date is null`：
  - `unique index on (chunk_id, entity_id, relation_type) where chunk_id is not null and as_of_date is null`
- 对 chunk relation，`as_of_date is not null`：
  - `unique index on (chunk_id, entity_id, relation_type, as_of_date) where chunk_id is not null and as_of_date is not null`

建议索引：

- `(entity_id, relation_type)`
- `(doc_id, relation_type)`
- `(chunk_id, relation_type)`
- `(as_of_date)`

设计说明：

- 这里不使用单列 `subject_id` 做多态外键。
- 改用 `doc_id` / `chunk_id` 二选一的物理设计，是为了保留数据库级 referential integrity。
- `subject_kind` 仍保留，是为了对齐 contract 和查询语义。
- 一条 semantic relation 只保留一行，检测来源不通过多行表达，而是聚合在 `sources` 中。
- relation 的唯一性不依赖 provenance；`sources` 是普通 provenance 字段，不参与 identity。
- 上游重推时，`entity_relations` 的写入语义固定为幂等 upsert，不允许实现者自行选择 skip / replace：
  - 若命中同一条 semantic relation，且 `confidence`、`is_primary`、`evidence_span` 等权威字段未变化：
    - 允许 no-op
    - 但 `sources` 应做并集合并
  - 若命中同一条 semantic relation，且权威字段有变化：
    - 允许 update in place
    - `confidence`、`is_primary`、`evidence_span`、`relation_metadata` 以新值为准
    - `sources` 只做并集合并，不做覆盖删除
  - 若未命中现有 relation：
    - insert

### 6.7 `qdrant_sync_state`

职责：

- 表示每个正式 `chunk` 当前在 `IB-QD` 中的投影状态
- 作为 `IB-GW` 与 `IB-JR` 的对账表

主键：

- `chunk_id text primary key references chunks(chunk_id)`

关键字段：

- `collection_name text not null`
- `point_id text not null`
- `projection_hash text not null`
- `synced_projection_hash text null`
- `synced_chunk_version text null`
- `synced_dense_model text null`
- `synced_sparse_model text null`
- `sync_status text not null`
- `lock_version integer not null default 0`
- `retry_count integer not null default 0`
- `syncing_started_at timestamptz null`
- `last_enqueued_at timestamptz null`
- `last_attempted_at timestamptz null`
- `last_synced_at timestamptz null`
- `last_error_code text null`
- `last_error_message text null`
- `created_ts timestamptz not null`
- `updated_ts timestamptz not null`

唯一约束：

- `unique (collection_name, point_id)`

建议索引：

- `(sync_status, last_attempted_at)`
- `(collection_name, sync_status)`
- `(updated_ts desc)`

状态字段初始枚举：

- `pending`
- `enqueued`
- `syncing`
- `synced`
- `failed`
- `stale`

设计说明：

- v1 固定一条 `chunk -> evidence collection` 的同步状态记录。
- `point_id` 默认等于 `chunk_id`。
- `projection_hash` 表示“当前期望写入 Qdrant 的投影指纹”，它应覆盖 payload、`chunk_version`、dense model、sparse model 等影响投影结果的输入。
- `synced_projection_hash` 与 `synced_chunk_version` 记录“上一次成功同步到 Qdrant 的版本”。
- 当 `projection_hash != synced_projection_hash`，或当前 `chunks.chunk_version != synced_chunk_version` 时，状态置为 `stale`，而不是直接物理删除旧记录。
- `lock_version` 用于 worker 认领时的乐观并发控制，避免多个 `IB-JR` worker 同时处理同一个 `chunk_id`。
- `syncing_started_at` 用于检测卡死的 `syncing` 状态。
- 定期对账任务必须扫描超时记录：
  - `sync_status = 'syncing'`
  - 且 `syncing_started_at < now() - interval '10 minutes'`
  - 满足条件时强制置回 `failed`，并写入 `last_error_code = 'sync_timeout'`

### 6.8 `pipeline_runs`

职责：

- 记录关键处理阶段的执行审计
- 支撑失败重试、补刷、重建和问题追踪

主键：

- `run_id text primary key`

外键：

- `doc_id text null references documents(doc_id)`
- `artifact_id text null references artifacts(artifact_id)`
- `extraction_id text null references artifact_extractions(extraction_id)`
- `chunk_id text null references chunks(chunk_id)`

关键字段：

- `stage text not null`
- `trigger_source text not null`
- `status text not null`
- `input_version text null`
- `output_version text null`
- `job_payload jsonb not null default '{}'::jsonb`
- `error_code text null`
- `error_message text null`
- `queued_at timestamptz null`
- `started_at timestamptz null`
- `finished_at timestamptz null`
- `created_ts timestamptz not null`

必须校验：

- `num_nonnulls(doc_id, artifact_id, extraction_id, chunk_id) >= 1`

建议索引：

- `(stage, status, queued_at)`
- `(doc_id, stage, created_ts desc)`
- `(artifact_id, stage, created_ts desc)`
- `(extraction_id, stage, created_ts desc)`
- `(chunk_id, stage, created_ts desc)`

状态字段初始枚举：

- `queued`
- `running`
- `succeeded`
- `failed`
- `cancelled`

`stage` 初始枚举：

- `ingest`
- `artifact_discovery`
- `extract`
- `chunk`
- `enrich`
- `embed`
- `sync_qdrant`
- `reembed`
- `rebuild`

设计说明：

- `pipeline_runs` 是运行审计表，不是事实对象表。
- 它解决的是“什么时候、用什么版本、对谁、做了什么、结果如何”。
- 不允许出现完全不挂任何对象的孤立 run 记录。

### 6.9 `retrieval_queries`

职责：

- 记录标准化查询请求
- 保存一次查询的 bundle 元信息快照

主键：

- `query_id text primary key`

关键字段：

- `caller_id text not null`
- `session_id text null`
- `query_type text not null`
- `bundle_type text not null`
- `query_snapshot jsonb not null`
- `top_k integer not null`
- `target_entity_ids text[] not null default '{}'::text[]`
- `keywords text[] not null default '{}'::text[]`
- `source_types text[] not null default '{}'::text[]`
- `time_range jsonb not null default '{}'::jsonb`
- `rerank_policy text null`
- `generator_version text not null`
- `status text not null`
- `hit_count integer not null default 0`
- `coverage_summary jsonb not null default '{}'::jsonb`
- `warnings jsonb not null default '[]'::jsonb`
- `requested_at timestamptz not null`
- `completed_at timestamptz null`

建议索引：

- `(caller_id, requested_at desc)`
- `(caller_id, session_id, requested_at desc)`
- `(requested_at desc)`
- `(query_type, requested_at desc)`
- `gin (target_entity_ids)`

状态字段初始枚举：

- `succeeded`
- `empty`
- `failed`

设计说明：

- v1 不单独持久化 `retrieval_bundles` 表。
- `retrieval_queries` 承担的是 bundle 元数据快照和审计入口。
- `caller_id` 是必填审计字段，用于区分 `openclaw`、`company-profile`、主题卡、事件卡等不同调用方。
- `session_id` 是可选会话字段，用于把同一轮交互中的多次检索串起来；没有稳定会话概念的调用方可以留空。

### 6.10 `retrieval_hits`

职责：

- 保存某次查询命中的 chunk 明细

主键：

- `primary key (query_id, chunk_id)`

外键：

- `query_id text not null references retrieval_queries(query_id)`
- `chunk_id text not null references chunks(chunk_id)`

关键字段：

- `rank integer not null`
- `score numeric(10,6) not null`
- `dense_score numeric(10,6) null`
- `sparse_score numeric(10,6) null`
- `rerank_score numeric(10,6) null`
- `score_breakdown jsonb not null default '{}'::jsonb`
- `match_reasons jsonb not null default '[]'::jsonb`
- `dedupe_group text null`
- `selected_as_representative boolean not null default false`
- `created_ts timestamptz not null`

建议索引：

- `(query_id, rank)`
- `(chunk_id, created_ts desc)`

设计说明：

- `retrieval_hits` 只做审计，不反向决定 `chunk` 真相。
- 一次 query 在 dedupe 后，同一 `chunk_id` 只保留一条命中记录。
- `retrieval_hits` 只落 post-dedupe 的最终命中集，不落 pre-dedupe 候选集。
- `score` 的定义固定为：
  - dedupe 之后用于最终排序的可比较分数
- `rank` 必须严格按 `score desc` 的最终结果生成。
- `dense_score`、`sparse_score`、`rerank_score` 保留的是代表 chunk 在进入 dedupe 之前的原始信号。
- 如果最终排序分数来自 group 聚合或代表选择逻辑，这个聚合结果写入 `score`，细节写入 `score_breakdown`。
- 写入语义必须是幂等 upsert：
  - `insert ... on conflict (query_id, chunk_id) do update`
- 因此这里保留复合主键 `(query_id, chunk_id)`，不再额外引入没有业务语义的 `hit_id`。

## 7. 写入顺序与事务边界

### 7.1 `IB-GW` 在线写入顺序

在线写入固定遵守：

1. 幂等检查 `chunk_id`
2. 写 `documents`
3. 写 `artifacts`
4. 写 `artifact_extractions`
5. 写 `chunks`
6. 写 `entity_relations`
7. 初始化或更新 `qdrant_sync_state = pending`
8. 提交 PostgreSQL 事务
9. enqueue 到 Redis / Celery

关键点：

- 只要 PostgreSQL 事务没成功，就不允许认为 ingest 成功。
- Qdrant 写入不是这个事务的一部分。
- `chunk_id` 已存在时，写入语义固定为幂等 upsert，不允许实现者自行选择 skip / error：
  - 若 `chunk_id` 已存在，且权威字段未变化：
    - 视为重放同一条记录，允许 no-op
  - 若 `chunk_id` 已存在，且权威字段有变化：
    - 允许 update in place
    - 必须在同一事务内同步更新结构列、重生成 `citation_anchor`
    - 必须把对应 `qdrant_sync_state` 置为 `pending` 或 `stale`
- 因此第 1 步“幂等检查”不是“存在就跳过”，而是“判定是 no-op 重放还是有效更新”。
- 第 5 步写 `chunks` 之前，必须先校验 `extraction_id.artifact_id = chunks.artifact_id`，这个一致性约束由 `IB-GW` 显式强制。
- 第 6 步写 `entity_relations` 时，必须使用上面定义的幂等 upsert 语义，而不是先删后插。

### 7.2 `IB-JR` 异步写入顺序

`IB-JR` 固定遵守：

1. 读取 `qdrant_sync_state in ('pending', 'failed', 'stale')`
2. 以乐观并发控制认领单条记录
   - `update ... set sync_status = 'syncing', lock_version = lock_version + 1, syncing_started_at = now(), last_attempted_at = now()`
   - `where chunk_id = ? and lock_version = ? and sync_status in (...)`
   - 若更新行数为 `0`，说明已被其他 worker 抢占，当前 worker 直接跳过
3. 读取权威 `chunks`
4. 生成 payload 与 embedding projection
5. 写 `IB-QD`
6. 更新 `qdrant_sync_state`
   - 成功则 `synced`
   - 失败则 `failed`

关键点：

- `IB-JR` 只更新 PG 的同步状态，不改写 `chunks` 主事实字段。
- Qdrant 永远是 projection，不反向覆盖 `IB-PG`。
- 并发安全不能只依赖 Celery 调度；同一 `chunk_id` 的处理权必须由 `qdrant_sync_state.lock_version` 显式认领。
- `syncing` 不是终态；超时未完成的 `syncing` 记录必须被定期回收为 `failed`。

## 8. 查询路径中的 PG 角色

`IB-PG` 在 retrieval 路径中只承担两个角色：

1. 过滤前约束的权威来源
   - 文档状态
   - source type
   - published_at
   - entity relation
2. 命中后的权威元数据回填
   - `chunk` 正文
   - `citation_anchor`
   - `doc_id`
   - `artifact_id`
   - 质量分
   - 关系补全

因此：

- 先由 `IB-QD` 召回 `chunk_id`
- 再由 `IB-PG` 按 `chunk_id` 回填权威元数据

`IB-PG` 不是主召回引擎，但它是 retrieval bundle 的权威组装来源。

## 9. v1 需要先冻结的约束

在正式进入 schema / migration 之前，建议先冻结以下内容：

1. `documents.source_type` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`
2. `artifacts.artifact_role` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`
3. `artifact_extraction` manifest 的最小 contract
4. `chunks.chunk_type` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`
5. `chunks.citation_anchor` 最低 JSON 结构
6. `entity_relations.relation_type` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`
7. `qdrant_sync_state.sync_status` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`
8. `pipeline_runs.stage` 初始枚举
   - 并在 schema freeze 中落成 `check constraint`

这八项一旦摇摆，后面的 migration、API contract、Qdrant payload 都会一起漂移。

## 10. 一句话结论

`IB-PG` 的 v1 设计应保持克制但完整：只保存 `iBase` 必须稳定持有的对象身份、关系、状态和审计，不保存原文大文件、不保存向量、不把 bundle 当真相；其中真正的核心表只有 `documents -> artifacts -> artifact_extractions -> chunks` 这条主链，加上 `entity_relations` 和 `qdrant_sync_state` 两条支撑链。
