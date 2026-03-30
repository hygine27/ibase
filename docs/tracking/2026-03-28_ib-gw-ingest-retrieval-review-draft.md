# IB-GW Ingest And Retrieval Review Draft

日期：2026-03-28  
状态：待 review  
模块：`IB-GW`  
目的：冻结 `IB-GW` 作为 `iBase` 在线入口的 ingest push contract、retrieval contract、PG 写入主链、Qdrant 查询入口，以及与 `IB-UP` / `IB-PG` / `IB-QD` / `IB-JR` 的边界

## 1. 文档定位

这份文档只回答：

- `IB-GW` 的在线职责到底是什么
- 上游 push 进来的 body 至少长什么样
- `IB-GW` 如何做幂等写入 PostgreSQL
- `IB-GW` 如何初始化 `qdrant_sync_state`
- 在线 retrieval 请求如何进来
- `IB-GW` 为什么必须走 `Qdrant-first + PG authority backfill`

这份文档不回答：

- 上游如何抽 extraction units 和 chunk
- PostgreSQL 表结构本身
- Qdrant collection 内部 schema 的更细实现
- Celery worker 的任务调度细节

一句话：

- `IB-GW` 是在线 contract 层
- 负责“接入、校验、落 truth、查 projection、组 bundle”
- 不负责“自己发明 chunk”或“自己发明 memory truth”

## 2. 角色边界

### 2.1 `IB-GW` 负责什么

- 接收上游标准化 push
- 做 application-layer 一致性校验
- 做 PG 单事务幂等写入
- 初始化或更新 `qdrant_sync_state`
- enqueue 异步 Qdrant 刷新任务
- 接收标准化 retrieval query
- 调 `IB-QD` 做在线 hybrid retrieval
- 回 `IB-PG` 取权威元数据
- 组装 `retrieval_bundle`

### 2.2 `IB-GW` 不负责什么

- 不负责 raw source 解析
- 不负责 chunk 边界生成
- 不负责直接写 Qdrant
- 不负责 memory 存储真相
- 不负责最终 writer 成文

### 2.3 与其他层的边界

- `IB-UP`
  - 生成稳定 `document/artifact/extraction/chunk/entity_relation` push body
- `IB-PG`
  - system of record
- `IB-QD`
  - evidence retrieval projection
- `IB-JR`
  - 异步刷 Qdrant
- `IB-MEM`
  - memory service，独立于 evidence truth

## 3. 冻结结论先行

`IB-GW` 当前冻结为两个在线面：

1. ingest push
2. retrieval / context query

并固定两条原则：

- 写入：
  - 先写 `IB-PG`
  - 再异步交给 `IB-JR`
- 查询：
  - 先查 `IB-QD`
  - 再回 `IB-PG`

也就是说：

- 不允许 `IB-GW` 直接把上游 push 绕过 PG 写入 Qdrant
- 不允许在线 retrieval 直接只信 Qdrant payload 组 bundle

## 4. Ingest Push Contract

### 4.1 push 单位

`IB-GW` 当前建议的最小 push 单位是：

- 以一个 `chunk_record` 为核心
- 同时携带其所属的：
  - `document_record`
  - `artifact_record`
  - `artifact_extraction_record`
  - `entity_record[]`
  - `entity_relation_record[]`

也就是说，`IB-GW` 接收的是规范化对象包，而不是原始文件路径或临时脚本内部状态。

### 4.2 push body 最小结构

建议最小 body 至少包含：

- `document`
- `artifact`
- `artifact_extraction`
- `chunk`
- `entities`
- `entity_relations`
- `request_metadata`

其中：

- `document`
  - 必须带稳定 `doc_id`
- `artifact`
  - 必须带稳定 `artifact_id`
- `artifact_extraction`
  - 必须带稳定 `extraction_id`
- `chunk`
  - 必须带稳定 `chunk_id`
  - 必须带权威结构列
- `entities`
  - 允许为空数组
  - 但只要 `entity_relations` 非空，相关 `entity_id` 必须能在本次 push 中解析到，或在 PG 中已存在
- `entity_relations`
  - 允许为空数组
- `request_metadata`
  - 至少应包含：
    - `producer`
    - `request_ts`
    - `chunking_version`
    - `producer_request_id`

补充冻结边界：

- 上游不传 `projection_hash`
  - `projection_hash` 必须由 `IB-GW` 基于权威 `chunk` 字段和当前冻结的 projection recipe 自行计算
- 上游不传 `citation_anchor`
  - `citation_anchor` 必须由 `IB-GW` 在 PG 事务内重生成
- 上游若传与正式 schema 冲突的派生字段：
  - `IB-GW` 一律忽略

### 4.3 `chunk` push 的权威字段

`IB-GW` 不自己决定 chunk 长什么样，但它必须知道哪些字段是上游 push 的权威输入：

- `chunk_id`
- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_type`
- `chunk_version`
- `extraction_version`
- `source_type`
- `title`
- `section_path`
- `text`
- `text_short`
- `page_start`
- `page_end`
- `order_index`
- `unit_start_ordinal`
- `unit_end_ordinal`
- `content_hash`
- `char_count`
- `token_estimate`
- `published_at`
- `chunk_metadata`

`citation_anchor` 不作为上游权威字段；它由 `IB-GW` 根据上述结构列在 PG 事务内重生成。

## 5. Ingest 校验职责

`IB-GW` 必须承担数据库不能直接表达的应用层约束。

### 5.1 必须校验的约束

- `chunk_id` 是否稳定存在
  - 判定是 no-op replay 还是有效更新
- `artifact_extraction.artifact_id = chunk.artifact_id`
  - 若不一致，hard fail
- `chunk.unit_start_ordinal <= chunk.unit_end_ordinal`
- `chunk.page_end >= chunk.page_start` if both not null
- `entity_relations` 是否满足 subject 约束
  - `document` relation 只能挂 `doc_id`
  - `chunk` relation 只能挂 `chunk_id`
- `entity_relations.entity_id`
  - 必须能在本次 `entities[]` 中解析到
  - 或在 `IB-PG.entities` 中已存在

### 5.2 为什么这些不能留给下游

- 一旦不一致对象已经落入 PG，再修复代价更高
- Qdrant projection 和 retrieval hit audit 都会被污染
- 对账表无法修复“根本不该写入”的坏对象

因此 `IB-GW` 必须在事务前完成这些硬校验。

## 6. PG 写入主链

### 6.1 固定顺序

`IB-GW` 在线写入固定遵守：

1. 幂等检查 `chunk_id`
2. 写 `documents`
3. 写 `artifacts`
4. 写 `artifact_extractions`
5. 写 `chunks`
6. 写 `entities`
7. 写 `entity_relations`
8. 初始化或更新 `qdrant_sync_state`
9. 提交 PostgreSQL 事务
10. enqueue 到 Redis / Celery

### 6.2 为什么必须 write truth first

- 只要 PostgreSQL 事务没成功，就不能认为 ingest 成功
- Qdrant 写入不是这个事务的一部分
- Qdrant 永远是 projection，不是 truth

### 6.3 `chunk_id` 幂等语义

`chunk_id` 已存在时，写入语义固定为幂等 upsert，不允许实现者自行选择 skip / error。

- 若 `chunk_id` 已存在，且权威字段未变化：
  - 视为 replay，同意 no-op
- 若 `chunk_id` 已存在，且权威字段有变化：
  - 允许 update in place
  - 必须同步重生成 `citation_anchor`
  - 必须把对应 `qdrant_sync_state` 置为 `pending` 或 `stale`

因此“幂等检查”不是“存在就跳过”，而是：

- 判断是 no-op replay
- 还是有效更新

### 6.4 `entities` / `entity_relations` 幂等语义

`IB-GW` 写 `entities` 时，至少要满足：

- `entity_id` 已存在：
  - 只允许按 frozen entity contract 做保守更新
- `entity_id` 不存在：
  - insert

当前冻结的 entity upsert 语义如下：

- 不允许由 chunk push 覆盖的字段：
  - `entity_type`
  - `canonical_name`
  - `status`
- 允许保守合并的字段：
  - `aliases`
    - 只做并集合并，不做覆盖删除
  - `external_keys`
    - 只允许补充缺失 key
    - 已存在 key 的 value 不允许被 chunk push 覆盖
  - `entity_metadata`
    - 只允许补充非冲突键值
- 若上游 push 试图修改上述不可覆盖字段，按 hard failure 处理

补充 identity 冻结规则：

- `entities` 的正式写键是 `entity_id`
- `IB-GW` 不负责按 `canonical_name` 猜测、合并、重映射实体
- 若本次 push 试图插入：
  - 新的 `entity_id`
  - 但命中既有 `unique (entity_type, canonical_name)`
  - 说明上游实体归一化不稳定
  - 按 hard failure 处理

这样做的目的很直接：

- `entities` 是归一化主数据，不是 chunk 的附属对象
- `IB-GW` 可以补齐缺失实体，但不能让每次 chunk push 随意改写全局 entity truth

`IB-GW` 写 `entity_relations` 时，必须遵守 `IB-PG` 中已经冻结的 upsert 语义：

- 命中同一 semantic relation，且权威字段未变化：
  - 允许 no-op
  - 但 `sources` 应做并集合并
- 命中同一 semantic relation，且权威字段变化：
  - 允许 update in place
  - `sources` 只做并集合并
- 未命中：
  - insert

明确禁止：

- 先删后插
- 覆盖式重写 `sources`

## 7. `qdrant_sync_state` 初始化边界

### 7.1 在线路径只负责初始化，不负责刷库

`IB-GW` 在 ingest 事务内只做：

- 初始化或更新 `qdrant_sync_state`

不做：

- 直接写 Qdrant
- 直接生成向量

### 7.2 初始化语义

当前冻结规则：

- `IB-GW` 必须使用与 `IB-QD` 文档一致的 deterministic helper 计算当前目标 `projection_hash`
  - 输入来自：
    - 权威 `chunk` 结构字段
    - 当前冻结的 searchable payload 聚合结果
    - 当前激活的 dense / sparse projection recipe 与模型标识
  - 不信任 producer 传入的任何 projection 派生字段
- “投影输入是否变化”的判定标准固定为：
  - 比较本次新算出的 `projection_hash`
  - 与 `qdrant_sync_state.projection_hash`
  - 是否一致

- 新 chunk：
  - `sync_status = 'pending'`
- 已有 chunk 且投影输入未变化：
  - 保持原状态，不改写 `sync_status`
- 已有 chunk 且投影输入变化：
  - 若原状态为 `synced`：
    - 置为 `stale`
  - 若原状态为 `pending` / `failed` / `stale` / `enqueued` / `syncing`：
    - 置为 `pending`

这里不再留实现自由度，原因是：

- `stale` 用于表达“曾同步成功，但当前投影已过期”
- `pending` 用于表达“存在待处理刷新任务，尚未同步成功”
- 只比较 `chunk_version` 或 `content_hash` 都不够，因为它们感知不到 searchable payload、dense model、sparse model 的变化

### 7.3 enqueue 时机

只有在 PG 事务成功提交后，才允许 enqueue 异步任务。

不允许：

- 先 enqueue 再提交事务
- 事务失败但任务已发出

## 8. Retrieval Contract

### 8.1 输入对象

`IB-GW` 接收的是标准化 `retrieval_query`，而不是任意自然语言字符串。

最少应支持：

- `query_id`
- `caller_id`
- `bundle_type`
- `query_type`
- `top_k`
- 至少一种查询约束：
  - `target_entity_ids`
  - `canonical_symbols`
  - `keywords`
  - `time_range`
  - `source_types`
  - `filters`

补充冻结边界：

- `session_id`
  - 可选
- `bundle_type`
  - 第一阶段不得省略
  - 即使当前枚举通常与 `query_type` 相同，也必须保留独立字段
- `top_k`
  - 由 `IB-GW` 作为正式查询预算字段持有并落审计
- `query_snapshot`
  - 由 `IB-GW` 归一化后生成，不直接信任调用方原始 JSON
- `query_id`
  - 必须是一次 retrieval invocation 的唯一审计 ID
  - 同一业务问题的重试或重查，必须生成新的 `query_id`
  - 不允许把 `query_id` 当“同类查询共享主键”反复复用

### 8.2 输出对象

`IB-GW` 输出标准化 `retrieval_bundle`，而不是裸命中列表。

至少应包含：

- `query_id`
- `bundle_type`
- `query_snapshot`
- `hits`
- `generated_at`
- `generator_version`
- `coverage_summary`
- `warnings`

### 8.3 为什么 bundle 必须由 Gateway 组装

如果只返回 chunk id / hit list，上层应用就会重新长出一套 retrieval 逻辑，包括：

- 去重
- 代表证据挑选
- facts 汇总
- coverage 解释

这会把 retrieval contract 再次打散。

## 9. 在线查询主链

### 9.1 默认路径

当前冻结的默认在线路径是：

1. `IB-GW` 接收标准化 `retrieval_query`
2. `IB-GW` 调 `IB-QD` 做 payload filtering + hybrid retrieval
3. `IB-QD` 返回候选 `chunk_id` 和检索分数信号
4. `IB-GW` 回 `IB-PG` 按 `chunk_id` 补权威元数据
5. `IB-GW` 按需要查询 `IB-MEM`
6. `IB-GW` 组装 `retrieval_bundle`

补充边界：

- 第 5 步 `IB-MEM` 查询是可选 sidecar enrichment，不是 evidence 主链
- `IB-MEM` 不可用时：
  - 不得覆盖 evidence hit 排序
  - 不得回退成“只信 memory”
  - 不得把一次成功的 evidence retrieval 改写为失败
- `retrieval_bundle` 的 evidence 主体始终以 `IB-QD -> IB-PG` 主链结果为准

### 9.2 默认 filter

在线 evidence 查询默认必须带：

- `is_active = true`

不允许省略。

### 9.3 为什么必须 Qdrant-first

默认在线路径选择 `Qdrant-first with payload filtering`，而不是 `PG-first`，因为：

- hybrid retrieval 是默认主检索能力
- payload filtering 已能表达高频结构化约束
- 命中后再回 PG，能同时保留性能和 authority 边界

### 9.4 PG-first 何时允许

允许，但不作为默认路径。

适用场景：

- 极复杂结构化预筛
- 某些必须先在 truth layer 过滤的业务规则
- 候选集必须显著缩小后再查向量引擎

## 10. Retrieval 与 Audit

### 10.1 `retrieval_queries`

`IB-GW` 必须为每次标准 retrieval 写审计入口：

- `retrieval_queries`

至少写入：

- `query_id`
- `caller_id`
- `session_id`
- `query_type`
- `bundle_type`
- `query_snapshot`
- `top_k`
- `target_entity_ids`
- `keywords`
- `source_types`
- `time_range`
- `rerank_policy`
- `generator_version`
- `requested_at`
- `status`

补充冻结边界：

- `query_snapshot`
  - 必须完整保留归一化后的查询约束
  - 包括未提升为独立列的过滤维度，例如：
    - `canonical_symbols`
    - 其他落在 `filters` 中的结构化条件
- `generator_version`
  - 由 `IB-GW` 生成并持有
  - 不信任调用方直传值

当前冻结的 audit 写入时机如下：

- `retrieval_queries`
  - 在查询开始时先插入一条审计入口
  - 初始写入使用保守失败占位：
    - `status = 'failed'`
    - `hit_count = 0`
    - `completed_at = null`
- 查询成功完成后：
  - 在单独一个 audit transaction 内同时完成：
    - 更新同一条 `retrieval_queries`
    - upsert 对应 `retrieval_hits`
  - 终态更新时必须同时写入：
    - `status = 'succeeded'` 或 `status = 'empty'`
    - `hit_count`
    - `coverage_summary`
    - `warnings`
    - `completed_at`
- 如果查询过程在应用层被明确捕获为失败：
  - 更新同一条 `retrieval_queries`
  - 终态必须写入：
    - `status = 'failed'`
    - `warnings`
    - `completed_at`
  - 不写 `retrieval_hits`

这套写法的目的不是优雅，而是保证：

- 即使查询在中途失败，至少也有一条 audit 入口留下
- 不依赖当前 schema 之外的新状态枚举
- 成功态下不会出现“`retrieval_queries` 已写成 `succeeded`，但 `retrieval_hits` 缺失一半”的审计撕裂
- `completed_at` 只表示正式终态时间
  - 初始占位写入时必须为 `null`
  - 只允许在 `succeeded` / `empty` / `failed` 终态更新时写入实际时间

### 10.2 `retrieval_hits`

`IB-GW` 必须把 post-dedupe 的最终命中集写入：

- `retrieval_hits`

当前冻结规则：

- 只落最终命中集
- 不落 pre-dedupe 候选集
- `rank` 必须按最终 `score desc` 生成
- `rank` 必须从 `1` 开始连续编号，不允许稀疏
- 幂等写入使用：
  - `insert ... on conflict (query_id, chunk_id) do update`
- `retrieval_hits` 只在 bundle 已成功组装后写入
- 写入 `retrieval_hits` 前，必须先确保对应 `retrieval_queries` 已存在
- `retrieval_hits` 的 upsert 与 `retrieval_queries` 的成功态更新必须在同一 audit transaction 内提交

### 10.3 `coverage_summary`

`coverage_summary` 由 `IB-GW` 在 bundle assembly 阶段生成，基于 post-dedupe 最终命中集，而不是基于原始候选集。

第一阶段最小结构至少包括：

- `source_type_counts`
- `time_range_covered`
- `result_count`

其中：

- `source_type_counts`
  - 各 `source_type` 的最终命中数量
- `time_range_covered`
  - 最终命中集中 `published_at` 的最小值 / 最大值
- `result_count`
  - post-dedupe 最终命中数

表示冻结为：

- `source_type_counts`
  - `{"onepage_stock": 3, "paperless": 2}` 这类对象
  - 空结果时为 `{}`
- `time_range_covered`
  - `{"min_published_at": "...", "max_published_at": "..."}` 这类对象
  - 空结果时两个值都为 `null`
- `result_count`
  - 空结果时固定为 `0`

### 10.4 `warnings`

`warnings` 也由 `IB-GW` 在 bundle assembly 阶段生成。

第一阶段冻结的标准 warning 类型至少包括：

- `qdrant_unavailable`
  - Qdrant 不可用或在线 retrieval 降级
- `no_active_chunks`
  - 过滤后无有效 active chunk
- `low_quality_results`
  - 最终命中结果整体质量低于阈值
- `single_source_dominance`
  - 最终命中结果明显集中于单一 `source_type`

第一阶段触发规则冻结为：

- `qdrant_unavailable`
  - `IB-QD` 请求超时、报错，或明确进入降级路径时触发
- `no_active_chunks`
  - 强制 `is_active = true` 过滤后，最终命中集为空时触发
- `low_quality_results`
  - 最终命中集非空
  - 且参与计算的命中里，所有 `quality_score < 0.40`
  - `quality_score = null` 视为“未知质量”
  - 未知质量不纳入该 warning 的阈值计算
- `single_source_dominance`
  - 最终命中集数量 `>= 5`
  - 且同一 `source_type` 占比 `>= 0.80`

要求：

- warning 类型必须标准化，不能由每个调用方自定义字符串
- 上层消费方应基于这些 warning 做展示和降级，而不是自己重新判断 retrieval 健康度

## 11. 第一阶段不做什么

第一阶段明确不做：

- 不让 `IB-GW` 接受 raw source 路径作为事实层 ingest body
- 不让 `IB-GW` 自己决定 chunk 边界
- 不让 `IB-GW` 直接写 Qdrant
- 不让 `IB-GW` 直接把 Qdrant payload 当 authority
- 不让上层应用自己拼 retrieval bundle

## 12. Review 重点

这份设计提交 review 时，建议重点审以下问题：

1. ingest push body 的最小结构是否过厚或过薄
2. PG 写入主链的幂等 upsert 边界是否足够稳
3. `qdrant_sync_state` 的初始化语义是否还需要更细化
4. retrieval contract 是否已经足够把上层 bundle 逻辑锁在 Gateway
5. `Qdrant-first + PG authority backfill` 的默认主路径是否表达得足够清楚
