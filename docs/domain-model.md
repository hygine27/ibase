# iBase Domain Model

日期：2026-03-28  
状态：初稿  
依赖文档：[architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)  
目标：定义 `iBase` 的核心领域对象、对象边界、对象关系，以及哪些对象是 source of truth，哪些对象是可重建派生产物

## 1. 文档定位

这份文档回答的问题不是“代码怎么分目录”，而是：

- `iBase` 里到底有哪些核心对象
- 每个对象分别负责什么，不负责什么
- 对象之间如何引用和分层
- 哪些对象应该稳定持久存在
- 哪些对象可以重建，不应被当成最终真相

如果这些边界不先定清楚，后续实现很容易退化成：

- 某个 ingest 脚本自己定义一套 document
- 某个检索脚本自己定义一套 chunk
- 某个上层应用再拼一套临时证据结构

最终又回到“各写各的 summary”的状态。

## 2. 设计原则

### 2.1 先区分事实对象与消费对象

`iBase` 中至少有两类对象：

- 事实对象
  - 描述原始资料、派生产物、切块结果、关系映射。
- 消费对象
  - 描述面向查询和上层应用的结果打包。

前者重点是保真、可回溯、可重建。
后者重点是易查询、易消费、可解释。

### 2.2 source of truth 必须分层明确

在 `iBase` 中，不同层级有不同的 truth：

- `document`
  - 表示“这份资料存在，并且被系统登记了”。
- `artifact`
  - 表示“这份资料有哪些具体可消费载体”。
- `artifact_extraction`
  - 表示“某个 artifact 被哪一版 extractor 处理过，并产出了一份 extraction manifest”。

而以下对象不是最底层 truth：

- `extraction_unit`
  - 是 extraction manifest 内的文件级结构单元，不再作为 PG 核心事实对象单独持久化。
- `chunk`
  - 是从 extraction manifest 中某个 unit range 组合出来的可检索资产。
- embedding
  - 是 chunk 的索引投影，不是事实本体。
- `retrieval_bundle`
  - 是查询时临时打包结果，不是持久事实层。

### 2.3 上层应用只消费 bundle，不直接消费 raw source

`company-profile`、主题卡、事件卡等不应直接拼 raw 文档路径，也不应自己重新定义 chunk。

标准做法应是：

- `iBase` 持有 `document/artifact/artifact_extraction/chunk/entity_relation`
- `iBase` 输出 `retrieval_bundle`
- 上层应用消费 `retrieval_bundle`

### 2.4 一个对象只承担一层语义

例如：

- `document` 负责“这是什么资料”
- `artifact` 负责“它有哪些可用载体”
- `chunk` 负责“它有哪些可检索信息单元”
- `retrieval_bundle` 负责“针对某次查询应该把哪些 chunk 打包给上层”

不要让任何一个对象同时承担这四层语义。

## 3. 核心对象总览

当前建议的核心对象如下：

- `document`
- `artifact`
- `artifact_extraction`
- `chunk`
- `entity`
- `entity_relation`
- `retrieval_query`
- `retrieval_hit`
- `retrieval_bundle`

其中前六个是偏底层信息对象，后三个是偏查询消费对象。

## 4. document

### 4.1 定义

`document` 是对“一份原始资料”的逻辑登记对象。

它回答的是：

- 这份资料是什么
- 它来自哪里
- 它属于哪类 source type
- 它何时被观察到

它不直接回答：

- 具体切块文本是什么
- 用哪个 artifact 做切块
- 上层查询时应该召回哪几段

### 4.2 典型例子

- 一份 `onepage-stock` markdown
- 一份 `paperless` 文档目录族
- 一条 `market-intelligence` 原始情报
- 一份 `onepage-industry`

### 4.3 推荐字段

- `doc_id`
- `source_type`
- `source_family`
- `external_id`
- `title`
- `language`
- `source_path`
- `created_at`
- `observed_at`
- `published_at`
- `author`
- `provider`
- `content_hash`
- `ingest_status`
- `lifecycle_status`

### 4.4 关键约束

- `doc_id` 在系统内稳定
- 一份逻辑资料只对应一个 `document`
- `document` 不因为切块算法变化而变化
- `document` 不直接存放大段正文文本作为主事实载体

### 4.5 与其他对象的关系

- 一个 `document` 可以有多个 `artifact`
- 一个 `document` 可以关联多个 `entity_relation`
- 一个 `document` 可以派生多个 `chunk`

但需要注意：

- `document -> chunk` 通常不是直接生成关系，而是经过 `artifact -> artifact_extraction -> chunk`

## 5. artifact

### 5.1 定义

`artifact` 是 `document` 的具体可消费载体。

它解决的问题是：

- 同一份资料在系统里可能有多个实际文件或解析产物
- 这些文件的用途不同，不能混成一个“文档正文”

### 5.2 典型例子

- raw `pdf`
- raw `docx`
- raw `json`
- raw markdown
- MinerU `full.md`
- MinerU `content_list.json`
- MinerU `layout.json`
- preview summary
- generated note

### 5.3 artifact 分类建议

- `primary_text_artifact`
  - 主要正文来源。
- `structural_artifact`
  - 提供版面、层级、页码、目录等结构信息。
- `auxiliary_artifact`
  - 辅助增强，但不是主文本来源。
- `preview_artifact`
  - 供人工预览，不进入事实主链。

### 5.4 推荐字段

- `artifact_id`
- `doc_id`
- `artifact_type`
- `artifact_role`
- `format`
- `path`
- `mime_type`
- `content_hash`
- `byte_size`
- `parser_name`
- `parser_version`
- `generated_at`
- `is_primary`
- `status`

### 5.5 关键约束

- 同一 `document` 可以有多个 artifact
- 一个 artifact 必须明确自身 role
- summary/note 如果存在，也只是 artifact，不自动变成主事实入口
- chunk 必须明确来自哪个 artifact

### 5.6 与其他对象的关系

- 一个 `artifact` 属于一个 `document`
- 一个 `artifact` 可以产生多个 `artifact_extraction`
- 一个 `artifact` 可以经由某个 `artifact_extraction` 派生多个 `chunk`

## 6. artifact_extraction

### 6.1 定义

`artifact_extraction` 是对一次 extraction 运行的正式登记对象。

它回答的是：

- 哪个 `artifact` 被处理了
- 用了哪一版 extractor
- 产出的 extraction manifest 在哪里
- 这一版 extraction 是否有效

它存在的原因是：

- 直接对全文滑窗切块会丢失结构
- 不同 source type 的结构信息差异太大
- 需要保留 extraction 版本与 manifest 边界，但不需要把每条 unit 都作为 PG 核心表行持久化

### 6.2 为什么它不是 chunk

`artifact_extraction` 和 `chunk` 不能混为一谈。

前者强调：

- 记录 extraction 运行快照
- 为 chunk 回放和重建提供锚点
- 持有 manifest 路径与版本信息

后者强调：

- 可检索
- 可引用
- 可排序
- 可被上层拼装消费

### 6.3 推荐字段

- `extraction_id`
- `doc_id`
- `artifact_id`
- `extraction_version`
- `extractor_name`
- `extractor_config_hash`
- `manifest_path`
- `manifest_format`
- `manifest_hash`
- `unit_count`
- `status`
- `created_at`

### 6.4 关键约束

- 同一 `artifact` 在不同 extraction 版本下可以有多个 `artifact_extraction`
- 一个 `artifact_extraction` 一旦生成，应视为不可变的 extraction 快照
- `artifact_extraction` 必须能稳定指向一份 extraction manifest
- chunk 必须引用某个 `artifact_extraction`，而不是直接引用 unit 行主键

### 6.5 extraction_unit 的新定位

`extraction_unit` 仍然存在，但它的定位改为 extraction manifest 内的文件级结构单元：

- 它不再是 `IB-PG` 核心事实层中的独立表对象
- 它主要用于：
  - 生成 chunk
  - 调试 extraction 质量
  - 重跑 chunking

推荐每个 unit 至少包含：

- `unit_ordinal`
- `unit_type`
- `section_path`
- `text`
- `page_start`
- `page_end`
- `char_count`
- `token_estimate`
- `content_hash`

v1 在这里直接冻结最小 manifest contract：

- manifest 必须可按 `unit_ordinal` 稳定顺序读取
- `unit_ordinal` 必须从 `0` 开始连续编号
- 每个 unit 必须至少包含上面列出的字段
- 同一个 `extraction_id` 对应的 manifest 一旦发布，不允许原位改写

这不是后置事项，而是 `chunk.extraction_id + unit ordinal range` 这套引用方式的前置条件。

### 6.6 与其他对象的关系

- 一个 `artifact` 可以有多个 `artifact_extraction`
- 一个 `artifact_extraction` 对应一份 extraction manifest
- 一个 `chunk` 通常由某个 `artifact_extraction` 中一个或多个连续的 unit ordinal 组成

## 7. chunk

### 7.1 定义

`chunk` 是 `iBase` 的正式检索资产。

它是由某个 extraction manifest 中连续 unit range 组合生成的、可以被重复查询、重复排序、重复引用的信息单元。

### 7.2 chunk 的职责

- 作为检索主对象
- 作为引用主对象
- 作为排序和去重主对象
- 作为上层 bundle 的核心证据对象

### 7.3 chunk 不负责什么

- 不负责定义原始文档身份
- 不负责替代 summary 生成最终业务结论
- 不负责持有唯一 source of truth

### 7.4 推荐字段

- `chunk_id`
- `doc_id`
- `artifact_id`
- `chunk_type`
- `chunk_version`
- `title`
- `section_path`
- `text`
- `text_short`
- `page_start`
- `page_end`
- `order_index`
- `extraction_id`
- `unit_start_ordinal`
- `unit_end_ordinal`
- `citation_anchor`
- `content_hash`
- `char_count`
- `token_estimate`
- `quality_score`
- `ocr_noise_score`
- `entity_density`
- `numeric_density`
- `is_active`

### 7.5 关键约束

- `chunk_id` 必须稳定且可定位
- 一个 chunk 必须能回溯到 `document` 和 `artifact`
- 一个 chunk 必须能回溯到其 `artifact_extraction` 和 unit range
- chunk 可以重建，不能被当成不可变原始事实

### 7.6 chunk 的来源关系

建议系统中明确记录：

- `chunk` 来源于哪个 `artifact`
- 来源于哪个 `artifact_extraction`
- 使用了哪一段 unit ordinal range
- 使用了哪一版 chunking 策略

否则后续会无法解释：

- 为什么这段文字会被切成一个 chunk
- 为什么升级算法后结果变了

## 8. entity

### 8.1 定义

`entity` 是被系统识别和归一化后的对象，例如公司、行业、概念、主题、事件、产品。

### 8.2 为什么需要独立 entity

如果只在 chunk 上存 mention 文本，而没有独立 entity 层，会出现几个问题：

- 简称、别名、缩写难以统一
- symbol、行业 ID、概念 ID 无法稳定挂接
- 无法做跨文档关系聚合

### 8.3 典型类型

- `company`
- `industry`
- `concept`
- `theme`
- `event`
- `product`
- `person`
- `organization`

### 8.4 推荐字段

- `entity_id`
- `entity_type`
- `canonical_name`
- `aliases`
- `external_keys`
- `status`

### 8.5 关键约束

- entity 是归一化对象，不等于原文 mention
- entity 的存在不代表文档一定在“重点讨论”该 entity
- 是否强相关需要由 relation 层表达

## 9. entity_relation

### 9.1 定义

`entity_relation` 描述 `document` 或 `chunk` 与 `entity` 之间的关系。

它不只是“出现过”，而是要表达更可查询的关系语义。

### 9.2 为什么 relation 不能塞回 chunk 字段里

因为有些关系是：

- 文档级关系
  - 一份研报整体研究某个行业。
- chunk 级关系
  - 某一段具体谈到了某家公司。
- 强关系
  - 主体研究对象、主要标的、核心主题。
- 弱关系
  - 顺带提及、横向对比、背景补充。

这些关系如果只靠 `chunk.entities` 一类字段表达，会失去强弱和层级语义。

### 9.3 推荐字段

- `relation_id`
- `subject_kind`
  - `document` 或 `chunk`
- `subject_id`
- `entity_id`
- `relation_type`
- `confidence`
- `sources`
- `evidence_span`
- `as_of_date`
- `is_primary`

### 9.4 常见 relation_type

- `about`
- `mentions`
- `compares`
- `belongs_to_industry`
- `belongs_to_concept`
- `discusses_event`
- `references_product`

### 9.5 关键约束

- relation 应支持文档级和 chunk 级两种粒度
- relation 应能表达强弱和置信度
- relation 可以重跑，不应被手工写死在上层应用中

## 10. retrieval_query

### 10.1 定义

`retrieval_query` 表示一次标准化查询请求。

它的作用是把上层应用的“我要查什么”转成 `iBase` 可解释、可复用的查询对象。

### 10.2 推荐字段

- `query_id`
- `caller_id`
- `session_id`
- `query_type`
- `target_entity_ids`
- `canonical_symbols`
- `keywords`
- `time_range`
- `source_types`
- `filters`
- `top_k`
- `rerank_policy`
- `bundle_type`

### 10.3 为什么单独定义 query 对象

原因有三点：

- 便于查询日志和回放
- 便于统一不同上层应用的调用方式
- 便于区分不同 caller / session 的检索行为
- 便于后续做 retrieval evaluation

## 11. retrieval_hit

### 11.1 定义

`retrieval_hit` 是某次查询命中的单条结果对象。

它不是新的事实对象，而是“某个 chunk 在某次查询中的表现”。

### 11.2 推荐字段

- `query_id`
- `chunk_id`
- `rank`
- `score`
- `score_breakdown`
- `match_reasons`
- `dedupe_group`
- `selected_as_representative`

### 11.3 为什么需要单独 hit 层

如果直接把命中的 chunk 塞进 bundle，而没有 hit 层，就很难记录：

- 为什么它被召回
- 为什么它排第 3 而不是第 12
- 为什么两个相似 chunk 最后只保留了一个

## 12. retrieval_bundle

### 12.1 定义

`retrieval_bundle` 是面向上层应用的标准打包对象。

它是某次 `retrieval_query` 的结果封装，不是持久事实层。

### 12.2 bundle 的职责

- 对命中结果做去重和分组
- 把关键 chunk、引用锚点、相关 facts 一起打包
- 让上层应用不必再直接碰底层索引

### 12.3 推荐字段

- `query_id`
- `bundle_type`
- `query_snapshot`
- `hits`
- `representative_chunks`
- `linked_facts`
- `coverage_summary`
- `warnings`
- `generated_at`
- `generator_version`

### 12.4 关键约束

- bundle 是查询结果视图，不是 source of truth
- bundle 可以重复生成
- 不同上层应用可以请求不同 bundle 形态
- 但它们都应来自同一套 chunk 事实层

## 13. 对象关系图

可以先用下面这条主链理解对象关系：

`document -> artifact -> artifact_extraction -> chunk -> retrieval_hit -> retrieval_bundle`

同时有一条横向关系链：

- `document -> entity_relation -> entity`
- `chunk -> entity_relation -> entity`

补充说明：

- `document` 和 `artifact` 偏原始资料层
- `artifact_extraction` 和 `chunk` 偏中间信息层
- `retrieval_hit` 和 `retrieval_bundle` 偏消费层

## 14. 生命周期与可重建性

### 14.1 稳定对象

以下对象一旦登记，应尽量稳定：

- `document`
- `artifact`
- `entity`

### 14.2 可重建对象

以下对象应默认支持重建：

- `artifact_extraction`
- `chunk`
- `entity_relation`
- embedding / index projection
- `retrieval_bundle`

### 14.3 为什么必须允许重建

因为以下因素都会变化：

- parser 升级
- MinerU 解析质量提升
- chunking 策略升级
- entity 映射表升级
- embedding 模型升级
- dedupe 规则升级

如果这些对象不能重建，系统最终会积累大量历史脏状态。

## 15. 当前阶段最需要先定死的字段边界

在进入 schema 和代码实现前，建议先优先定死以下字段边界：

1. `document.doc_id` 的生成规则
2. `artifact.artifact_role` 的分类枚举
3. `artifact_extraction.manifest` 的最小 contract
4. `chunk.citation_anchor` 的标准格式
5. `entity_relation.relation_type` 的初始枚举
6. `retrieval_bundle.bundle_type` 的初始枚举

原因是：

- 这些边界一旦漂移，后续索引、检索和上层调用都会跟着漂
- 这些字段比具体存储选型更先决定系统稳定性

## 16. 一句话结论

`iBase` 的对象模型应围绕“原始资料登记 -> artifact 规范化 -> artifact extraction 登记 -> chunk 检索资产 -> relation 挂接 -> bundle 消费输出”展开；其中 `document/artifact/entity` 偏稳定事实层，`artifact_extraction/chunk/relation/index/bundle` 偏可重建信息层，这个分层必须在实现前就定清楚。
