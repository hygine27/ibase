# iBase Contracts

日期：2026-03-28  
状态：建议定版  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)

目标：定义 `iBase` 主链路中各层对象之间的数据 contract，明确输入、输出、必填项、失败语义、版本策略，以及哪些字段是后续 schema 和 API 设计必须稳定继承的

## 1. 文档定位

这份文档关心的不是“最终表结构长什么样”，而是更靠前的一层：

- 上一层向下一层到底交什么
- 下一层可以依赖什么，不可以假设什么
- 某些字段缺失时，系统是降级继续还是整条失败
- 未来升级 parser、chunker、retriever 时，哪些接口必须保持兼容

如果没有这份 contract 文档，后续实现通常会出现两类问题：

- 不同脚本对同一个对象理解不同
- 某一层偷偷依赖上一层的私有细节，导致整体无法演进

## 2. contract 设计原则

### 2.1 contract 先于 schema

在 `iBase` 里，真正应该先稳定下来的不是具体数据库表，而是对象交接 contract。

原因是：

- schema 是存储实现
- contract 是系统边界

只要 contract 稳，存储可以逐步演进。
如果 contract 不稳，哪怕 schema 设计得再漂亮，后面也会不断返工。

### 2.2 每一跳只回答本层该回答的问题

例如：

- `document` contract 回答“这份资料是什么”
- `artifact` contract 回答“这份资料有哪些可消费载体”
- `chunk` contract 回答“哪些信息单元可以被检索”
- `retrieval_bundle` contract 回答“针对某次查询应该返回哪些证据”

不要让一层 contract 偷偷替下一层做决定。

### 2.3 区分必填字段与可降级字段

对 `iBase` 来说，并不是所有字段缺失都应该导致失败。

例如：

- 没有页码，不一定不能产出 chunk
- 没有 `layout.json`，不一定不能处理 `paperless`
- 没有 embedding，不一定不能查询

但也有些字段一旦缺失，就不应该进入正式主链。

因此每个 contract 都应明确：

- required
- optional
- recommended
- derived

### 2.4 版本必须显式挂在产物上

会变化的东西包括：

- parser
- extractor
- chunker
- enricher
- embedder
- retriever

因此 contract 中的关键派生产物都应显式带版本，而不是靠代码外部隐式约定。

## 3. 主链 contract 总览

当前建议明确以下五条主链 contract：

1. raw source -> `document`
2. `document` -> `artifact`
3. `artifact` -> `extraction_unit`
4. `extraction_unit` -> `chunk`
5. `retrieval_query` -> `retrieval_bundle`

此外还有两条横向 contract：

6. `document/chunk` -> `entity_relation`
7. `chunk` -> index projection

## 4. raw source -> document

### 4.1 目标

把 raw source 层中的异构资料登记成统一 `document`。

### 4.2 输入 contract

输入对象可以抽象为 `raw_source_record`，至少应包含：

- `source_type`
- `source_path`
- `observed_at`

推荐包含：

- `external_id`
- `title`
- `created_at`
- `published_at`
- `provider`
- `author`
- `language`

### 4.3 输出 contract

输出对象为 `document_record`。

required：

- `doc_id`
- `source_type`
- `source_family`
- `source_path`
- `observed_at`
- `content_hash`
- `ingest_status`

recommended：

- `external_id`
- `title`
- `created_at`
- `published_at`
- `provider`
- `author`
- `language`

derived：

- `doc_id`
- `content_hash`
- `source_family`

### 4.4 成功语义

满足以下条件即可登记成功：

- 能唯一定位一份 raw 资料
- 能确定它属于哪个 `source_type`
- 能生成稳定 `doc_id`

### 4.5 失败语义

以下情况应视为 hard failure：

- `source_path` 不存在或不可读
- 无法判断 `source_type`
- 无法生成稳定 `doc_id`

以下情况应允许降级成功：

- 缺失 `published_at`
- 缺失 `author`
- 缺失标准化标题

### 4.6 设计备注

`document` contract 不要求此时就知道：

- 用哪个 artifact 切块
- 是否有 MinerU sidecar
- 是否能被高质量解析

它只要求先把“这份资料被系统看见了”这件事定住。

## 5. document -> artifact

### 5.1 目标

识别一份 `document` 对应的全部实际可消费载体，并标明角色。

### 5.2 输入 contract

输入对象为 `document_record`，以及与之相关的文件系统上下文。

required：

- `doc_id`
- `source_type`
- `source_path`

### 5.3 输出 contract

输出是一个 `artifact_record[]` 集合。

每个 `artifact_record` required：

- `artifact_id`
- `doc_id`
- `artifact_type`
- `artifact_role`
- `path`
- `format`
- `content_hash`
- `status`

recommended：

- `mime_type`
- `byte_size`
- `parser_name`
- `parser_version`
- `generated_at`
- `is_primary`

### 5.4 artifact_role 最小集合

初始建议至少有：

- `primary_text`
- `structural`
- `auxiliary`
- `preview`

### 5.5 成功语义

一个 `document` 只要能识别出至少一个可读 artifact，就应视为 artifact discovery 成功。

### 5.6 失败语义

以下情况应视为 hard failure：

- `document` 已登记，但其所有关联文件都不可读
- artifact 路径存在但无法计算稳定 hash

以下情况应允许降级成功：

- `paperless` 缺失 `layout.json`
- `paperless` 缺失 `content_list.json`
- 某些 preview artifact 不存在
- 某些 auxiliary artifact 缺失

### 5.7 设计备注

关键点不是“artifact 是否完美”，而是：

- 是否识别出了主文本载体
- 是否识别出了结构载体
- 是否明确哪些 artifact 不进入事实主链

## 6. artifact -> extraction_unit

### 6.1 目标

从可切块 artifact 中抽出结构化内容单元。

### 6.2 输入 contract

输入对象为：

- `artifact_record`
- 可选的关联 structural artifacts

required：

- `artifact_id`
- `doc_id`
- `artifact_role`
- `format`
- `path`

optional：

- 关联 `layout.json`
- 关联 `content_list.json`
- 关联页码映射信息

### 6.3 输出 contract

输出是 `extraction_unit_record[]`。

每个 `extraction_unit_record` required：

- `unit_id`
- `doc_id`
- `artifact_id`
- `unit_type`
- `text`
- `order_index`
- `content_hash`
- `extraction_version`

recommended：

- `section_path`
- `page_start`
- `page_end`
- `char_count`
- `token_estimate`

### 6.4 unit_type 最小集合

初始建议至少有：

- `heading`
- `paragraph_group`
- `bullet_list`
- `table`
- `caption`
- `metadata_block`

### 6.5 成功语义

只要某个 artifact 中能抽出至少一个非空正文 unit，就应视为 extraction 成功。

### 6.6 失败语义

以下情况应视为 hard failure：

- artifact 可读，但提取后全部为空
- artifact 解析过程崩溃，且没有 fallback parser

以下情况应允许降级成功：

- 无法恢复 section path
- 无法恢复页码
- 无法区分 caption 与 paragraph_group

### 6.7 针对不同 source type 的约束

#### onepage-stock / onepage-industry

最低要求：

- 能按标题和段落组抽出 unit

#### market-intelligence

最低要求：

- 能抽出 metadata block 和正文 block

#### paperless

最低要求：

- 有主文本 artifact 时，必须至少能抽出 paragraph_group

增强要求：

- 若有 `content_list.json` / `layout.json`，应尽量恢复页码和 section path

## 7. extraction_unit -> chunk

### 7.1 目标

把结构单元组合成正式检索资产 `chunk`。

这里的 `chunk` 不是临时 LLM context，而是正式 evidence object，因此本节冻结的重点不是“切得多灵活”，而是：

- 边界稳定
- 引用稳定
- 重跑稳定
- 可通过 `unit range` 回溯

### 7.2 输入 contract

输入对象为：

- `extraction_unit_record[]`
- `chunking_policy`

required：

- 同一 `artifact_id` 下的有序 units
- `chunking_version`
- 单次输入只对应一个 `extraction_id`

recommended：

- source type
- section path
- 页码信息
- unit 质量特征

### 7.3 输出 contract

输出是 `chunk_record[]`。

每个 `chunk_record` required：

- `chunk_id`
- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_type`
- `chunk_version`
- `extraction_version`
- `source_type`
- `text`
- `text_short`
- `order_index`
- `unit_start`
- `unit_end`
- `content_hash`
- `char_count`
- `token_estimate`

recommended：

- `title`
- `section_path`
- `page_start`
- `page_end`
- `published_at`
- `chunk_metadata`

### 7.4 成功语义

只要能从一组 units 中形成至少一个可引用、非空的 chunk，即视为 chunking 成功。

### 7.5 失败语义

以下情况应视为 hard failure：

- unit 集为空
- 无法生成稳定 `chunk_id`
- 同一次输入中混入多个 `extraction_id`

以下情况应允许降级成功：

- 缺失 `title`
- 缺失 `page_start/page_end`
- chunk 粒度只能做到粗粒度 section 级，暂时无法细化

### 7.6 citation_anchor 最低要求

`IB-UP` 不直接产出权威 `citation_anchor`；权威结构字段由 `IB-UP` 输出，`IB-GW` 在落库事务中重生成 `citation_anchor`。

正式进入主链的 chunk，其 `citation_anchor` 至少应能表达：

- `doc_id`
- `artifact_id`
- `extraction_id`
- `unit_start`
- `unit_end`

若页码可得，建议追加：

- `page_start`
- `page_end`

### 7.7 设计备注

#### 7.7.1 五条冻结原则

1. `chunk` 只能由连续 `unit_ordinal range` 构成
2. `chunk` 不允许切 `unit` 内部
3. `table` 默认单独成块
4. 不跨 `section_path` 合并
5. 长度规则只做兜底，不能凌驾于结构边界之上

#### 7.7.2 长度控制

当前长度控制采用 token-aware 方案，字符数只用于观测。

- 单个 chunk 常态长度：`512 ~ 768 tokens`
- 软下限：`~120 tokens`
- 软上限：`~900 tokens`
- 硬上限：`~1200 tokens`

实现要求：

- token 计算必须与当前选定的 embedding / rerank tokenizer 对齐
- token-aware 只参与长度控制，不参与正式 identity 的语义边界判定
- 更换 embedding 模型、rerank 模型或 tokenizer 时，必须重新评估这组阈值

#### 7.7.3 边界规则

硬边界：

- `section_path` 变化
- 当前 unit 为 `table`
- 当前 unit 为明确的新标题 / 新 section 起点
- 页码明显跳跃

软边界：

- 当前块已达到目标长度
- 当前块已经形成完整局部主题
- 下一 unit 虽仍在同 section，但明显进入新子话题

#### 7.7.4 `chunk_type` 规则

冻结的 `chunk_type` 为：

- `section`
- `paragraph_group`
- `bullet_list`
- `table`
- `caption`
- `mixed`

多 unit 合并时：

- 若 chunk 只包含单一主类型，则保持该主类型
- 若 chunk 合并了两种及以上不同主类型，则一律标记为 `mixed`
- 唯一例外是 `table + caption`，整体仍记为 `table`
- 进入 metadata 的 `metadata_block` 不参与 `chunk_type` 判定

#### 7.7.5 caption 规则

- 紧邻 `table` 的 caption 优先并入 `table` chunk
- 独立 caption 若具备检索意义，可单独成 `caption` chunk
- 中文 / CJK caption：
  - `>= 30` 字
  - 且满足以下之一：
    - 包含数字
    - 命中实体 mention
    - 包含结论性提示词
- 英文或英文混排 caption：
  - `token_estimate >= 20`
  - 且满足以下之一：
    - 包含数字
    - 命中实体 mention
- 不满足上述条件时，默认并入相邻结构块或进入 metadata

#### 7.7.6 source-aware 策略

`onepage-stock / onepage-industry`：

- 以 markdown heading 为主边界
- section 适中则整段输出 `section`
- 过长再拆成 `paragraph_group`
- 列表保留为 `bullet_list`
- 表格独立为 `table`

`market-intelligence`：

- 允许整条成块突破一般软下限与软上限
- 但仍受硬上限约束
- 若单条已超过硬上限，则改按段落组或显式结构边界切开

`paperless`：

- 严格依赖恢复出的 `section_path`
- 不跨 section 合并
- prose 在 subsection 内累计成 `section` 或 `paragraph_group`
- table 独立
- caption 优先并入 table

#### 7.7.7 `chunk_id` 生成

`chunk_id` 必须绑定结构身份，而不是只绑定正文 hash。

推荐输入：

- `source_type`
- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_version`
- `unit_start_ordinal`
- `unit_end_ordinal`
- `chunk_type`

建议规则：

```text
chunk_id = stable_hash(
  source_type,
  doc_id,
  artifact_id,
  extraction_id,
  chunk_version,
  unit_start_ordinal,
  unit_end_ordinal,
  chunk_type
)
```

#### 7.7.8 最小状态机

推荐流程：

1. 校验输入 `unit[]` 的 `extraction_id` 一致
2. 按 `unit_ordinal asc` 遍历 units
3. 若当前 unit 自身已超过硬上限：
   - 若当前块非空，先收束当前块
   - 将该 unit 作为单个超长 chunk 输出并打质量标记
   - continue
4. 跳过空白、纯装饰或弱语义占位 unit
5. `table` 先收束当前块，再独立输出
6. `section_path` 变化时收束当前块
7. 当前块为空时直接纳入当前 unit
8. 若加入后仍在目标长度内，则继续累计
9. 若加入后超过目标长度但未超过软上限：
   - 若已触发软边界，则优先收束
   - 否则继续累计
10. 若加入后超过软上限，则收束当前块，当前 unit 作为新块起点
11. 遍历结束后收束最后一个 chunk

## 8. document/chunk -> entity_relation

### 8.1 目标

把 document 或 chunk 与归一化 entity 的关系表达成独立 relation 对象。

### 8.2 输入 contract

输入对象为：

- `document_record` 或 `chunk_record`
- mention 提取结果
- entity 归一化结果

required：

- `subject_kind`
- `subject_id`
- `entity_id`
- `relation_type`

recommended：

- `confidence`
- `evidence_span`
- `source`
- `is_primary`
- `as_of_date`

### 8.3 输出 contract

输出为 `entity_relation_record[]`。

每个 relation required：

- `relation_id`
- `subject_kind`
- `subject_id`
- `entity_id`
- `relation_type`

recommended：

- `confidence`
- `source`
- `evidence_span`
- `is_primary`
- `as_of_date`

### 8.4 成功语义

只要能够识别出至少一个有效实体关系，就应写入 relation。

如果未识别出任何 relation，不一定是失败。

### 8.5 失败语义

以下情况应视为 hard failure：

- 已声明匹配到 entity，但无法解析出有效 `entity_id`
- relation_type 不在允许枚举内

以下情况应允许空结果成功：

- 文档无明确实体
- 文档仅作背景信息，暂未识别稳定 entity

## 9. chunk -> index projection

### 9.1 目标

把同一个 `chunk` 投影到不同索引，而不改变 chunk 身份。

### 9.2 输入 contract

输入对象为 `chunk_record`，可选携带 enrichment 结果。

required：

- `chunk_id`
- `text`
- `doc_id`
- `artifact_id`
- `content_hash`

recommended：

- `title`
- `section_path`
- entity relation
- 时间信号
- 质量特征

### 9.3 输出 contract

至少有三类 projection：

- `structured_projection`
- `sparse_text_projection`
- `vector_projection`

### 9.4 成功语义

推荐按索引类型独立判定成功，不要求三种 projection 同时成功。

也就是说：

- 结构化索引成功，向量失败
  - 可以继续提供过滤和关键词查询。
- 结构化和稀疏索引成功
  - 可以继续提供大部分 retrieval。
- 向量成功但结构化失败
  - 不应视为完整成功，因为失去审计和过滤主链。

### 9.5 失败语义

以下情况应视为 hard failure：

- 连结构化 projection 都无法建立

以下情况应允许降级成功：

- embedding 生成失败
- 稀疏索引延迟构建

### 9.6 `IB-UP -> IB-GW` ingest push package

`IB-GW` 的正式 ingest 输入不是原始文件路径，也不是上游脚本内部状态，而是一次标准化对象包。

输入对象可抽象为 `ingest_push_package`。

required：

- `document`
- `artifact`
- `artifact_extraction`
- `chunk`
- `entities`
- `entity_relations`
- `request_metadata`

其中：

- `document`
  - 必须满足上文 `document_record.required`
- `artifact`
  - 必须满足上文 `artifact_record.required`
- `artifact_extraction`
  - 必须满足上文 `artifact_extraction_record.required`
- `chunk`
  - 必须满足上文 `chunk_record.required`
- `entities`
  - 允许为空数组
- `entity_relations`
  - 允许为空数组
- `request_metadata`
  - 至少应包含：
    - `producer`
    - `request_ts`
    - `chunking_version`
    - `producer_request_id`

冻结边界：

- 上游不传正式 `projection_hash`
  - `projection_hash` 必须由 `IB-GW` 基于权威 `chunk` 字段和冻结的 projection recipe 自行计算
- 上游不传权威 `citation_anchor`
  - `citation_anchor` 由 `IB-GW` 在 PG 事务内重生成
- 若 `entity_relations` 非空：
  - 其中涉及的 `entity_id` 必须能在本次 `entities[]` 中解析到
  - 或在 `IB-PG.entities` 中已存在
- 上游若传与正式 schema 冲突的派生字段：
  - `IB-GW` 一律忽略

## 10. retrieval_query -> retrieval_bundle

### 10.1 目标

把上层应用的查询请求变成标准 bundle 输出。

### 10.2 输入 contract

输入对象为 `retrieval_query_record`。

required：

- `query_id`
- `caller_id`
- `bundle_type`
- `query_type`
- `top_k`
- 至少一种查询约束

合法约束至少包括其一：

- `target_entity_ids`
- `canonical_symbols`
- `keywords`
- `time_range`
- `source_types`
- `filters`

recommended：

- `session_id`
- `rerank_policy`

derived：

- `query_snapshot`

冻结边界：

- `query_id`
  - 必须是一轮 retrieval invocation 的唯一审计 ID
  - 同一业务问题的重试或重查，必须生成新的 `query_id`
- `bundle_type`
  - 第一阶段不得省略
  - 即使当前通常与 `query_type` 枚举相同，也保留独立字段
- `query_snapshot`
  - 由 `IB-GW` 在归一化后生成
  - 必须完整保留未提升为独立列的过滤条件

### 10.3 输出 contract

输出对象为 `retrieval_bundle_record`。

required：

- `query_id`
- `bundle_type`
- `query_snapshot`
- `hits`
- `generated_at`
- `generator_version`
- `coverage_summary`
- `warnings`

recommended：

- `representative_chunks`
- `linked_facts`

### 10.4 retrieval_hit 最低要求

每个 `retrieval_hit` required：

- `chunk_id`
- `rank`
- `score`

recommended：

- `score_breakdown`
- `match_reasons`
- `dedupe_group`
- `selected_as_representative`

冻结边界：

- `rank`
  - 必须按最终 `score desc` 生成
  - 必须从 `1` 开始连续编号，不允许稀疏
- `citation_anchor`
  - 不从 `Qdrant payload` 直接信任
  - 必须来自 `IB-GW` 对 `IB-PG` 的权威回填

### 10.5 成功语义

以下两种都应视为成功：

- 命中了若干 chunk，返回非空 bundle
- 没命中任何 chunk，但返回一个结构正确的空 bundle

### 10.6 失败语义

以下情况应视为 hard failure：

- 查询对象不合法
- 查询执行中缺失必要索引
- 无法生成 bundle 元数据

### 10.7 空结果 contract

空结果时不应返回 `null` 或无结构结果，而应返回：

- 合法 `query_snapshot`
- 空 `hits`
- 空或弱化的 `coverage_summary`
- 必要时附带 `warnings`

这样上层应用才不需要区分“没命中”和“系统异常”。

## 11. 版本策略

### 11.1 哪些对象必须带版本

建议以下对象或产物必须显式带版本：

- `artifact.parser_version`
- `extraction_unit.extraction_version`
- `chunk.chunk_version`
- index projection version
- `retrieval_bundle.generator_version`

### 11.2 版本变化意味着什么

- parser 版本变化
  - 允许产生不同 artifact 内容。
- extraction 版本变化
  - 允许产生不同 unit 集。
- chunk 版本变化
  - 允许 chunk 边界和 `citation_anchor` 结构升级。
- retrieval 版本变化
  - 允许 score 和 hit 排序变化。

### 11.3 兼容性原则

短期内建议遵守：

- 旧版本产物可继续读取
- 新版本产物可并行重建
- 不要求一次性全量迁移

但需要明确：

- 任何版本切换都不应改变原始 `document` 身份
- 任何版本切换都不应让 `artifact` 身份失去可追踪性

## 12. 缺失与降级原则

这是 `iBase` 非常关键的一节。

### 12.1 可降级但不应阻断主链的缺失

- 缺失 `published_at`
- 缺失 `author`
- 缺失 `layout.json`
- 缺失 `content_list.json`
- 缺失页码
- 缺失 embedding
- 缺失 preview artifact

### 12.2 应阻断主链的缺失

- 无法唯一识别 `document`
- 无法找到任何可读 artifact
- 无法从主文本 artifact 抽出非空 units
- 无法为正式 chunk 生成稳定 `chunk_id`
- 无法为正式 chunk 生成 `citation_anchor`
- 无法建立结构化 projection

### 12.3 原则总结

`iBase` 允许信息不完整，但不允许身份不明确、来源不可追踪、引用不可回溯。

## 13. 当前阶段最值得优先冻结的 contract 片段

如果接下来要进入 schema 和实现阶段，建议先冻结以下片段：

1. `document_record.required`
2. `artifact_role` 枚举
3. `unit_type` 枚举
4. `chunk_record.required`
5. `citation_anchor` 最低格式
6. `retrieval_bundle_record.required`
7. “空结果 bundle 也是成功”的查询语义

这些片段一旦稳定，后续实现会顺很多，因为：

- parser 可以独立迭代
- chunker 可以独立迭代
- retrieval 可以独立迭代
- 上层应用可以尽早开始接入 bundle

## 14. 一句话结论

`iBase` 的 contract 设计重点不是把所有字段一次性定满，而是先把每一层“必须交付什么、允许缺什么、失败算什么、版本怎么挂”这四件事定住；只有这样，非结构化文档到 chunk 再到 retrieval bundle 的主链才能稳定演进，而不会重新退化成一堆彼此耦合的脚本约定。
