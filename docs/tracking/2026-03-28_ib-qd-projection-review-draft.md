# IB-QD Projection Review Draft

日期：2026-03-28  
状态：待 review  
模块：`IB-QD`  
目的：冻结 `IB-QD` 作为 `iBase` evidence retrieval projection 的 collection、payload、named vectors、filter 字段、以及与 `IB-PG` / `IB-GW` / `IB-JR` 的边界

## 1. 文档定位

这份文档只回答：

- `IB-QD` 里建什么 collection
- point id 与 `chunk_id` 如何映射
- evidence payload 至少包含哪些字段
- dense / sparse vectors 如何命名
- 哪些字段用于 Qdrant payload filtering
- `IB-JR` 应如何把 `IB-PG.chunks` 投影到 `IB-QD`

这份文档不回答：

- PostgreSQL 表结构
- Gateway API 细节
- Job Runner 任务调度细节
- 上游如何抽 extraction units 和 chunk

一句话：

- `IB-QD` 是检索投影层，不是真相层
- `IB-PG` 永远是 system of record

## 2. 角色边界

### 2.1 `IB-QD` 负责什么

- 承载 evidence chunk 的 hybrid retrieval projection
- 支持 payload filtering
- 支持 dense + sparse named vectors
- 返回候选 `chunk_id` 与检索得分信号

### 2.2 `IB-QD` 不负责什么

- 不负责事实真相
- 不负责 citation 权威生成
- 不负责最终 bundle 组装
- 不负责 memory retrieval

### 2.3 与其他层的边界

- `IB-UP`
  - 生成稳定 `chunk_record`
- `IB-GW`
  - 在线查询时先查 `IB-QD`，再回 `IB-PG`
- `IB-JR`
  - 异步将 `IB-PG.chunks` 投影写入 `IB-QD`
- `IB-PG`
  - 持有权威 chunk 文本、citation、状态、质量分、关系信息

## 3. 当前冻结结论先行

`IB-QD` 第一阶段只冻结一个 evidence collection：

- `ibase_evidence_chunks`

不按资料类型拆多套 evidence collection，不提前引入：

- `ibase_research_chunks`
- `ibase_market_intel_chunks`

原因：

- 当前 evidence schema 是统一的
- 当前 retrieval 主链是统一的 hybrid retrieval
- 通过 payload filtering 已足够表达大部分 source-aware 检索
- 过早按 source type 拆 collection，会把写入、查询、对账、重建都变复杂

因此当前结论是：

- memory 必须独立 collection
- evidence 当前只保留统一 collection

## 4. Collection 设计

### 4.1 第一阶段 collection 清单

同一 Qdrant 实例中，第一阶段建议至少存在：

- `ibase_evidence_chunks`
- `mem0_user_memory`
- `mem0_agent_memory`

其中：

- `IB-JR` 只写 `ibase_evidence_chunks`
- `mem0_*` collections 由 `IB-MEM` / Mem0 管理
- `IB-GW` 检索 evidence 时只读 `ibase_evidence_chunks`

### 4.2 为什么 evidence 和 memory 不能混 collection

因为两者不是同一种语义对象：

- evidence 要求：
  - citation
  - source traceability
  - auditability
  - rebuildability
- memory 要求：
  - personalization
  - continuity
  - recency
  - preference shaping

混 collection 的直接问题是：

- payload schema 变形
- retrieval target 不清楚
- 审计边界污染

## 5. Point Identity

### 5.1 point id 规则

当前冻结规则：

- `point_id = chunk_id`

不额外引入内部 point surrogate key。

原因：

- `chunk_id` 本身已经是正式稳定身份
- `IB-PG`、`IB-QD`、`retrieval_hits`、`qdrant_sync_state` 都围绕 `chunk_id` 工作
- 减少一层 point id 和业务 id 的映射维护

### 5.2 collection 唯一性

当前系统语义是：

- 一个 `chunk_id` 在 `ibase_evidence_chunks` 中最多对应一个 point
- 若 chunk 更新，不创建第二个 point
- 由 `IB-JR` 对同一 `point_id` 做 upsert / overwrite projection

## 6. Payload 设计

### 6.1 设计原则

Qdrant payload 只存在线检索需要的过滤字段和检索增强字段，不存“所有权威信息”。

必须保持两条边界：

1. payload 要足够支持在线过滤与 hybrid retrieval
2. payload 不能膨胀成第二份事实库

因此 payload 分三类字段：

- identity / join-back fields
- filter fields
- retrieval features

### 6.2 payload 最小字段集合

当前建议 `ibase_evidence_chunks` 至少包含：

- `chunk_id`
- `doc_id`
- `artifact_id`
- `source_type`
- `source_family`
- `chunk_type`
- `chunk_version`
- `published_at`
- `page_start`
- `page_end`
- `order_index`
- `is_active`
- `quality_score`
- `ocr_noise_score`
- `entity_density`
- `numeric_density`
- `entity_ids`
- `canonical_symbols`
- `concept_ids`
- `industry_ids`

说明：

- `chunk_id` / `doc_id` / `artifact_id`
  - join-back 和审计锚点
- `source_type` / `chunk_type`
  - 高频过滤维度
- `source_family`
  - 比 `source_type` 更稳定的中层过滤维度
- `chunk_version`
  - projection 治理与诊断
- `published_at`
  - 时间窗过滤
- `page_start` / `page_end` / `order_index`
  - 长文定位、结果整理
- `is_active`
  - 在线过滤必须依赖
- `quality_score` / `ocr_noise_score` / `entity_density` / `numeric_density`
  - 过滤、重排和质量治理
- `entity_ids` / `canonical_symbols` / `concept_ids` / `industry_ids`
  - 结构化约束和高精度召回

这些实体相关数组字段的来源需要明确：

- 不直接来自上游原始 payload
- 由 `IB-JR` 从 `IB-PG.entity_relations` 做聚合投影生成
- 因此它们属于 retrieval projection，不是第二份权威 relation store

当前冻结的聚合口径如下：

- 只聚合 `subject_kind = 'chunk'` 且 `chunk_id = 当前 chunk_id` 的关系
- 不聚合 document-level relations
- `entity_ids`
  - 为上述 chunk-level relations 的全部去重 `entity_id` 集合
  - 允许包含强关系和弱关系
  - 因此它是宽泛过滤维度，不应被当作“强相关命中”的唯一依据
- `canonical_symbols`
  - 仅聚合强关系公司的子集
  - 强关系定义为：
    - `relation_type = 'about'`
    - 或 `relation_type = 'mentions' and is_primary = true`
  - 且 `entity_type = 'company'`
  - 且可映射出稳定 symbol
- `concept_ids`
  - 仅聚合强关系概念的子集
  - 强关系定义为：
    - `relation_type = 'belongs_to_concept'`
    - 或 `(relation_type = 'mentions' and is_primary = true)`
  - 且 `entity_type = 'concept'`
- `industry_ids`
  - 仅聚合强关系行业的子集
  - 强关系定义为：
    - `relation_type = 'belongs_to_industry'`
    - 或 `(relation_type = 'mentions' and is_primary = true)`
  - 且 `entity_type = 'industry'`
- 所有数组字段在写入 payload 前必须：
  - 去重
  - 稳定排序

这样做的目的不是把 relation 明细搬进 Qdrant，而是为 payload filtering 提供稳定、可重建的聚合键。

### 6.3 当前明确不放进 payload 的字段

以下字段当前不作为 Qdrant payload 的正式最小集合：

- 权威全文字段之外的大量 PG 审计字段
- `entity_relations` 全量明细
- `raw_metadata`
- `chunk_metadata` 全量原样镜像
- `citation_anchor`
- 上层 bundle 临时字段
- `retrieval_hits` / query audit 信息

原则：

- payload 可以有“检索增强字段”
- 但不能变成“事实层镜像”

这里明确一条边界：

- `citation_anchor` 不进入 payload 最小字段集合
- 在线查询命中后，必须由 `IB-GW` 回 `IB-PG` 获取权威 citation 信息
- 如果后续为了调试或日志引入轻量 citation snapshot，也不能作为 bundle 组装时的 authority 来源

## 7. Vectors 设计

### 7.1 named vectors

当前冻结规则：

- dense vector 名称：`dense`
- sparse vector 名称：`sparse`

不使用：

- 按模型名命名 vector 字段
- 为 dense / sparse 拆成两个 collection

原因：

- `IB-GW` 的在线检索主链已经固定为 hybrid retrieval
- 同一个 chunk 应该在同一个 point 上同时持有 dense / sparse projection
- 用稳定名字更利于 query pipeline 固化

### 7.2 dense / sparse 的投影来源

dense / sparse vectors 都来自同一个正式 `chunk`，但输入投影不完全相同：

- dense vector 输入：
  - 以权威 `chunk.text` 为主
  - 可选拼接 `title`
- sparse vector 输入：
  - 以 `sparse_text_projection` 为主
  - 当前冻结规则由以下字段按固定顺序拼接生成：
    - `title`
    - `section_path`
    - `chunk.text`
  - 第一阶段不引入别名展开文本
  - 第一阶段固定分隔符为：
    - 双换行 `\n\n`

这里要注意：

- `sparse_text_projection` 是索引投影，不是新的事实字段
- 第一阶段不要求把它原样写回 payload
- 但 `IB-JR` 必须有稳定的生成规则，否则 sparse retrieval 结果会漂

更具体地说，第一阶段冻结规则是：

```text
sparse_text_projection =
  normalize(title)
  + "\n\n" +
  normalize(join(section_path, " > "))
  + "\n\n" +
  normalize(chunk.text)
```

其中：

- `title` 为空时跳过该段，不保留空分隔块
- `section_path` 为空数组时跳过该段
- `normalize(...)` 仅包含稳定、无模型依赖的文本规范化
  - trim
  - 合并重复空白
  - 统一换行
- 第一阶段明确不做：
  - alias expansion
  - synonym expansion
  - entity-driven rewrite

### 7.3 模型版本如何治理

vector 名称稳定，但模型版本不写进 vector 名称。

模型版本治理通过以下字段完成：

- `qdrant_sync_state.projection_hash`
- `qdrant_sync_state.synced_projection_hash`
- `qdrant_sync_state.synced_dense_model`
- `qdrant_sync_state.synced_sparse_model`

也就是说：

- vector name 固定
- model version 由 PG 同步状态表治理

这样不会因为换模型就强迫 collection schema 漂移。

## 8. Filter Schema

### 8.1 高频 filter 字段

当前建议在线 payload filtering 的核心字段为：

- `is_active`
- `source_type`
- `source_family`
- `published_at`
- `entity_ids`
- `canonical_symbols`
- `concept_ids`
- `industry_ids`
- `quality_score`

### 8.2 可选 filter 字段

以下字段建议进入 payload，但是否作为高频 filter 取决于真实查询分布：

- `chunk_type`
- `page_start`
- `page_end`
- `ocr_noise_score`
- `entity_density`
- `numeric_density`

### 8.3 不建议依赖 Qdrant 独自承担的过滤

以下约束不应只信 Qdrant payload，不回 PG 复核：

- citation 权威性
- chunk 最终可见状态之外的复杂业务规则
- entity relation 细粒度逻辑
- retrieval bundle 组装所需的全量权威元数据

也就是说：

- `IB-QD` 负责 first-pass filtering + retrieval
- `IB-PG` 负责 authority backfill

## 9. 投影来源与 Projection Hash

### 9.1 投影来源

`IB-QD` 的唯一权威投影来源是：

- `IB-PG.chunks`

必要时再辅以：

- `IB-PG.entity_relations` 聚合结果

但 `IB-QD` 不允许脱离 `IB-PG` 自己长出第二套事实字段。

### 9.2 projection_hash 应覆盖什么

`projection_hash` 至少应覆盖：

- collection name
- `point_id`
- searchable payload 内容
- `chunk_version`
- dense model 标识
- sparse model 标识

目的：

- 让 `IB-JR` 能区分：
  - searchable payload 变化
  - chunk 版本变化
  - dense model 变化
  - sparse model 变化

这里把边界说死，避免实现者各自理解：

- `projection_hash` 覆盖的是“会影响在线检索结果”的投影输入
- 因此：
  - `entity_ids`
  - `canonical_symbols`
  - `concept_ids`
  - `industry_ids`
  这些 payload 字段必须纳入 `projection_hash`
- 原因是这些字段直接参与 payload filtering
- 只要这些字段变化，就应该触发 point 重刷；这不是“多余重刷”，而是检索语义变化后的必要刷新
- 相反：
  - 未进入 searchable payload 的冗余调试字段
  - 不影响 dense / sparse 输入的日志字段
  不应纳入 `projection_hash`

### 9.3 为什么不把全文真相交给 Qdrant

因为在线命中后仍然必须回 PG：

- 补权威 chunk 文本
- 补 citation 权威字段
- 补状态与质量信息
- 补关系明细
- 组装最终 `retrieval_bundle`

Qdrant 命中不是事实真相，只是 retrieval result。

## 10. 在线查询主链

当前冻结的默认在线路径是：

1. `IB-GW` 接收标准化 `retrieval_query`
2. `IB-GW` 调 `IB-QD` 做 payload filtering + hybrid retrieval
   - `is_active = true` 是所有在线 evidence 查询的强制 payload filter 条件
   - 不允许省略
3. `IB-QD` 返回候选 `chunk_id` 和检索分数信号
4. `IB-GW` 回 `IB-PG` 按 `chunk_id` 补权威元数据
5. `IB-GW` 组装 `retrieval_bundle`

当前明确结论：

- 默认主路径是 `Qdrant-first with payload filtering`
- `PG-first` 允许存在，但不是默认在线路径

## 11. 第一阶段不做什么

第一阶段明确不做：

- 不按 source type 机械拆多套 evidence collection
- 不为不同 embedding 模型改 vector name
- 不把 memory 和 evidence 混 collection
- 不把 Qdrant payload 扩成 PG 镜像
- 不让 `IB-GW` 直接依赖 payload 作为最终 authority

## 12. Review 重点

这份设计提交 review 时，建议重点审以下问题：

1. `ibase_evidence_chunks` 作为统一 evidence collection 是否足够稳
2. payload 最小字段集合是否过厚或过薄
3. `dense` / `sparse` 作为稳定 named vectors 是否合适
4. 高频 filter 字段是否覆盖了在线查询主链
5. `projection_hash` 覆盖范围是否足够支持重刷、重建和模型变更
