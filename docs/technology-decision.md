# iBase Technology Decision

日期：2026-03-28  
状态：建议定版 / 作为后续实现的正式 ADR  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)
- [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
- [storage.md](/home/yh/.openclaw/workspace/projects/ibase/docs/storage.md)
- [retrieval.md](/home/yh/.openclaw/workspace/projects/ibase/docs/retrieval.md)

## 1. 文档目的

这份文档的目的不是泛泛讨论“有哪些向量数据库”，而是为 `systems/ibase` 给出正式的技术决策：

- 最终推荐的底座工具方案是什么
- 为什么选这个方案，而不是其他主流候选
- `PostgreSQL`、对象存储、向量检索引擎、OpenClaw、Mem0 之间如何分层
- 后续应该按什么部署形态和演进路线落地

这份 ADR 的目标是结束“原型级技术选型讨论”，进入“正式架构约束”阶段。

## 2. 当前约束

当前约束已经足够明确，不适合继续采用实验型方案：

- 资料规模不是几十篇，而是：
  - 研报接近 `10,000`
  - 情报接近 `100,000`
  - 后续还会持续增长
- 文档类型不是单一纯文本，而是：
  - 一页纸
  - 市场情报
  - 长研报
  - `paperless` 原始文件与 MinerU sidecar
- 系统要求不是“搜到一段像的文本”就结束，而是：
  - 可回溯
  - 可审计
  - 可引用
  - 可重建
  - 可被多个上层应用复用
- 已有基础设施和现实条件包括：
  - 后端已有 `PostgreSQL`
  - 服务器侧可以部署完整 vector database
  - 后面需要被 OpenClaw 访问
  - 后面可能要与 Mem0 等 memory layer 结合

结论：

- `SQLite + FAISS` 这类组合不再是正式候选
- 选型必须以正式生产级底座为标准，而不是以“最快跑通 demo”为标准

## 3. 决策摘要

### 3.1 最终推荐方案

`iBase` 的正式底座技术方案推荐为：

- 对象存储：
  - `S3 / MinIO`
- 系统真相层：
  - `PostgreSQL 16+`
- 主检索与向量数据库：
  - `Qdrant`
- 应用服务层：
  - `Python 3.11+`
  - `FastAPI`
- 异步任务层：
  - `Celery + Redis`
- 数据模型校验：
  - `pydantic v2`
- 可选图层：
  - 暂不作为第一阶段必选
  - 如后续确需强化图关系，可评估 `Kuzu / Neo4j / Memgraph`

### 3.2 一句话决策

`PostgreSQL` 管系统真相和审计，`S3 / MinIO` 管原始资料与 artifact，`Qdrant` 管 chunk 检索与 hybrid retrieval，`FastAPI Gateway` 对外暴露稳定 retrieval / memory contract，OpenClaw 和 Mem0 都通过 gateway 或稳定服务边界接入，不直接碰底层事实库。

## 4. 为什么是这个方案

这个系统不是“普通 RAG”，更不是“给模型挂个向量库”。

它更准确地说是：

- 一个面向研究资料的 evidence base
- 一个可反复查询、可回溯引用、可被多个应用复用的检索底座

因此它需要同时满足四类能力：

- 原始资料保真
- 结构化主数据与审计
- 向量与 hybrid retrieval
- agent / memory / 上层应用访问边界稳定

单一组件无法同时把这四件事都做对。

## 5. 正式架构图

### 5.1 逻辑架构图

```mermaid
flowchart LR
    A[Raw Documents And Sidecars\nonepage/paperless/market-intel/reference] --> B[S3 Or MinIO]
    A --> C[Ingest Workers]
    C --> D[PostgreSQL\nsystem of record]
    C --> E[Qdrant\nchunk retrieval engine]
    D --> F[iBase Gateway]
    E --> F
    B --> F
    F --> G[OpenClaw]
    F --> H[company-profile]
    F --> I[theme/event apps]
    F --> J[Mem0 Integration Layer]
```

### 5.2 检索与记忆协同图

```mermaid
flowchart TB
    subgraph Evidence[iBase Evidence Layer]
        E1[PostgreSQL\n documents/artifacts/chunks/entities/relations]
        E2[Qdrant Collections\n ibase evidence retrieval]
        E3[S3 MinIO\n raw docs and artifacts]
    end

    subgraph Memory[Memory Layer]
        M1[Mem0]
        M2[Qdrant Memory Collections]
    end

    subgraph Access[Access Layer]
        A1[iBase Gateway]
        A2[OpenClaw]
        A3[Other Applications]
    end

    E1 --> A1
    E2 --> A1
    E3 --> A1
    M1 --> A1
    M2 --> M1
    A1 --> A2
    A1 --> A3
```

### 5.3 核心边界

- `PostgreSQL`
  - 真相层、身份层、审计层
- `Qdrant`
  - chunk 检索引擎，不是 source of truth
- `S3 / MinIO`
  - 原始文档和 artifact 的 source of truth
- `Mem0`
  - 偏好和连续性记忆层，不是企业证据层
- `OpenClaw`
  - 只访问 gateway，不直连底层库

## 6. 为什么选 Qdrant

`Qdrant` 被选为正式主检索引擎，不是因为“它更轻”，而是因为它最贴近本系统的问题形态。

### 6.1 选择标准

本轮选型主要看以下维度：

- 是否是完整可部署的 vector database，而不是单纯库
- 是否支持 payload filtering
- 是否支持 hybrid retrieval
- 是否容易表达 chunk 级对象和元数据
- 是否容易和 OpenClaw / Mem0 / Python 服务层结合
- 是否适合“检索引擎”和“系统真相层”分离的架构

### 6.2 Qdrant 的优势

#### 6.2.1 检索对象模型贴合 chunk 场景

Qdrant 的 `point + payload + vectors` 模型非常适合 `chunk`：

- `point id` 对应 `chunk_id`
- `payload` 对应：
  - `doc_id`
  - `artifact_id`
  - `source_type`
  - `published_at`
  - `symbol`
  - `citation_anchor`
  - `quality_score`
- `named vectors` 对应 dense / sparse 检索投影

这意味着：

- 它天然适合作为 chunk retrieval engine
- 不会和 `PostgreSQL` 的身份层职责冲突

#### 6.2.2 filtering 能力适合 metadata-heavy retrieval

`iBase` 的检索不是纯语义 ANN，而是强依赖：

- symbol / entity
- source type
- 日期
- 状态
- 质量阈值

Qdrant 官方明确支持 payload filtering。  
参考：

- https://qdrant.tech/documentation/concepts/filtering/

#### 6.2.3 hybrid retrieval 能力符合主链设计

本系统不是只做 dense vector search，而是明确需要：

- dense vector
- sparse retrieval
- hybrid query
- multi-stage query

Qdrant 官方明确支持 hybrid and multi-stage queries。  
参考：

- https://qdrant.tech/documentation/concepts/hybrid-queries/

#### 6.2.4 更适合作为服务化检索引擎

我们需要的是：

- 服务器部署
- 稳定 API
- 和 Python 服务层低摩擦集成
- 后续被 OpenClaw / Mem0 使用

Qdrant 在这一点上比“嵌入数据库里的向量能力”更适合作为独立检索引擎。

#### 6.2.5 与 Mem0 的接入现实更顺

Mem0 官方文档支持多种 vector store，并提供 Qdrant 集成。  
参考：

- https://docs.mem0.ai/components/vectordbs/overview
- https://docs.mem0.ai/v0x/components/vectordbs/dbs/qdrant

这意味着：

- Qdrant 后续不仅能承载 `iBase` 的 evidence retrieval
- 还可以承载 Mem0 的 memory retrieval
- 但通过不同 collection / namespace 严格分层

## 7. 为什么不选其他方案

这一节不是说别的方案“不能做”，而是解释为什么它们不是本次最优正式方案。

### 7.1 为什么不选 pgvector 作为主检索引擎

#### 7.1.1 pgvector 不是不行，而是不适合作为唯一主检索层

`pgvector` 官方明确支持：

- exact / approximate nearest neighbor
- HNSW
- IVFFlat
- 与 PostgreSQL 过滤配合

参考：

- https://github.com/pgvector/pgvector

问题不在于它“不能做”，而在于：

- 它更适合在已有 PostgreSQL 中补充向量能力
- 不适合作为一个持续增长的大型研究资料检索系统的唯一主检索层

#### 7.1.2 本系统对检索引擎的要求比“数据库内向量搜索”更高

我们需要的是：

- 检索引擎独立演化
- dense / sparse / hybrid 策略独立演化
- memory retrieval 可独立接入
- 不把事实层和检索层耦在同一个数据库引擎里

如果把这套能力都压进 `PostgreSQL + pgvector`：

- `PostgreSQL` 同时承担：
  - 真相层
  - 审计层
  - 结构化过滤
  - ANN 检索
  - 后续 memory 检索
- 这样会导致架构耦合过重

#### 7.1.3 结论

`pgvector` 适合作为：

- 较轻量的一体化方案
- 中等规模系统的统一数据库增强

但不建议作为：

- `iBase` 的正式主检索引擎

### 7.2 为什么不选 FAISS

#### 7.2.1 FAISS 是高质量 ANN library，不是完整 vector database

FAISS 的优势是：

- 相似度搜索快
- ANN 算法成熟

参考：

- https://faiss.ai/
- https://github.com/facebookresearch/faiss

但它不提供我们正式系统需要的完整能力边界：

- 服务化数据库语义
- payload filtering 主能力
- collection 治理
- 多系统稳定接入边界
- memory / evidence 分 collection 管理
- 正式运维和权限边界

#### 7.2.2 结论

FAISS 适合作为：

- 原型
- 实验
- 本地离线索引库

但不适合作为：

- 当前规模下的正式生产底座

### 7.3 为什么不优先选 Milvus

#### 7.3.1 Milvus 是强候选，但不是最贴合当前问题形态的方案

Milvus 官方也支持：

- filtered search
- hybrid search

参考：

- https://milvus.io/docs/id/filtered-search.md
- https://milvus.io/docs/hybrid_search_with_milvus.md

#### 7.3.2 不优先选择的核心原因

不是因为社区不够大。恰恰相反，Milvus 社区很大，GitHub stars 也高于 Qdrant。

但 stars 不是本次主决策标准，原因是：

- stars 更反映社区热度和历史传播
- 不直接反映本系统的 engineering fit

不优先选 Milvus 的核心原因是：

- 它更偏向“专用向量检索平台本身就是主角”的场景
- 我们这里的核心问题是：
  - evidence retrieval
  - chunk payload filtering
  - agent / memory / evidence 协同
  - 与 `PostgreSQL` 真相层明确分工

在这些维度上，Qdrant 的对象模型和集成摩擦更贴近当前系统形态。

#### 7.3.3 这不是否定 Milvus

如果未来出现：

- 向量规模远高于当前预期
- 更强的专用向量平台团队
- 更高的分布式检索吞吐要求

Milvus 仍然是可认真评估的二阶段替换候选。

### 7.4 为什么不优先选 Weaviate

#### 7.4.1 Weaviate 能力并不弱

Weaviate 官方支持：

- hybrid search
- filters

参考：

- https://docs.weaviate.io/weaviate/search/hybrid
- https://docs.weaviate.io/weaviate/search/filters

#### 7.4.2 不优先选择的原因

Weaviate 更偏向 AI-native database / object database 语义。

问题在于：

- 我们已经明确有 `PostgreSQL` 作为系统真相层
- 再上 Weaviate，边界更容易模糊：
  - 哪边管事实对象
  - 哪边管 schema
  - 哪边管关系语义
  - 哪边只是检索投影

相比之下，Qdrant 的角色更容易收敛为：

- 检索引擎
- 而不是第二套事实对象系统

#### 7.4.3 结论

Weaviate 不是不能用，而是不如 Qdrant 适合作为当前架构里的“纯检索引擎角色”。

## 8. 为什么不以 GitHub stars 作为主决策标准

这一点需要明确写下来，避免后续反复回到“谁 stars 更多”。

stars 代表：

- 社区热度
- 历史沉淀
- 市场传播
- 教程数量

stars 不直接代表：

- 对当前问题的适配度
- 与现有基础设施的摩擦成本
- OpenClaw / Mem0 / `PostgreSQL` 的边界是否清晰

因此本次选型以以下标准优先：

1. 架构 fit
2. 对 chunk retrieval 的模型贴合度
3. filtering / hybrid / service access 的匹配度
4. 与现有 `PostgreSQL` 的边界清晰度
5. 与 OpenClaw / Mem0 的接入现实
6. 社区成熟度和 stars 作为参考项，而不是主裁决项

## 9. OpenClaw 如何访问底层系统

### 9.1 原则

OpenClaw 不应直连：

- `PostgreSQL`
- `Qdrant`
- 对象存储

OpenClaw 应只访问稳定的 `iBase Gateway`。

### 9.2 为什么不能让 OpenClaw 直接查库

如果让 OpenClaw 直接查底层库，会出现：

- query normalization 边界丢失
- retrieval strategy 在 agent 端失控
- citation/bundle contract 失稳
- 底层检索实现变动时，上层全部要改

### 9.3 推荐访问形态

建议 gateway 对外暴露统一服务接口，例如：

- `POST /retrieval/search`
- `POST /retrieval/bundles`
- `POST /memory/search`
- `POST /context/assemble`

或者通过 MCP / plugin tool 暴露，但本质相同：

- OpenClaw 面向稳定 contract
- 底层系统面向可替换实现

## 10. Mem0 如何与底层信息结合

### 10.1 先定边界

Mem0 不是 `iBase` 的事实库。

Mem0 的职责是：

- 用户偏好记忆
- agent 连续性记忆
- 会话间上下文记忆

`iBase` 的职责是：

- 企业资料证据层
- 可引用、可审计的 chunk retrieval

因此必须坚持：

- `Mem0` 影响“怎么回答”
- `iBase` 决定“依据什么回答”

### 10.2 推荐结合方式

可以共享基础设施，但不能共享语义层。

推荐方式：

- 同一个 Qdrant 集群
- 不同 collection / namespace
- 不同 payload schema
- 不同生命周期和治理策略

### 10.3 推荐 collection 设计

第一阶段建议至少拆成：

- `ibase_evidence_chunks`
- `mem0_user_memory`
- `mem0_agent_memory`

如果后续要按证据语料拆 collection，再视情况增加：

- `ibase_research_chunks`
- `ibase_market_intel_chunks`

但第一阶段不建议机械按资料类型把 evidence 过度拆碎。

### 10.4 为什么 memory 和 evidence 不能混 collection

因为二者完全不是同一种语义对象：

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

如果混在一个 collection 里，后果通常是：

- payload schema 变形
- retrieval target 不清楚
- 审计边界被污染

## 11. Qdrant collection 设计建议

### 11.1 第一阶段推荐

先用单集群、少量 collection，避免过早碎片化：

- `ibase_evidence_chunks`
- `mem0_user_memory`
- `mem0_agent_memory`

### 11.2 evidence collection 的 payload 最小集合

建议至少包括：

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

补充冻结边界：

- `point_id = chunk_id`
- `citation_anchor` 不进入 evidence payload 最小集合
- 命中后必须回 `PostgreSQL` 获取权威 citation 和 chunk 元数据
- `entity_ids`
  - 允许包含强关系与弱关系，属于宽口径过滤维度
- `canonical_symbols`
  - 只聚合强关系公司
  - 强关系定义为：
    - `relation_type = 'about'`
    - 或 `relation_type = 'mentions' and is_primary = true`
- `concept_ids`
  - 只聚合强关系概念
  - 强关系定义为：
    - `relation_type = 'belongs_to_concept'`
    - 或 `relation_type = 'mentions' and is_primary = true`
- `industry_ids`
  - 只聚合强关系行业
  - 强关系定义为：
    - `relation_type = 'belongs_to_industry'`
    - 或 `relation_type = 'mentions' and is_primary = true`
- 上述 entity 聚合字段：
  - 只聚合 chunk-level relations
  - 不聚合 document-level relations
  - 写入前必须去重并稳定排序

### 11.3 evidence collection 的 vectors

建议使用 named vectors：

- `dense`
- `sparse`

这样可以：

- 单点承载 hybrid retrieval
- 避免 dense / sparse 拆成两套对象
- 更适合后续统一 query pipeline

补充冻结规则：

- `dense`
  - 输入以权威 `chunk.text` 为主
  - 可选拼接 `title`
- `sparse`
  - 输入来自稳定生成的 `sparse_text_projection`
  - 当前冻结规则：

```text
sparse_text_projection =
  normalize(title)
  + "\n\n" +
  normalize(join(section_path, " > "))
  + "\n\n" +
  normalize(chunk.text)
```

其中：

- `title` 为空时跳过该段
- `section_path` 为空数组时跳过该段
- `normalize(...)` 仅做稳定文本规范化
  - trim
  - 合并重复空白
  - 统一换行
- 第一阶段不做：
  - alias expansion
  - synonym expansion
  - entity-driven rewrite

模型版本不写进 vector name，而是由 `IB-PG.qdrant_sync_state` 中的：

- `projection_hash`
- `synced_projection_hash`
- `synced_dense_model`
- `synced_sparse_model`

来治理。

### 11.4 是否按资料类型拆 evidence collection

当前建议：

- 第一阶段先不强制拆
- 以统一 evidence collection 为主
- 通过 `is_active = true`、`source_type`、`source_family`、`published_at`、`entity_ids`、`canonical_symbols`、`concept_ids`、`industry_ids` 做过滤

其中：

- `is_active = true`
  - 是所有在线 evidence 查询的强制 payload filter 条件
  - 不允许省略

只有在以下情况同时出现时，再考虑拆 collection：

- embedding 模型不同
- sparse 策略明显不同
- payload schema 差异明显
- 生命周期差异明显
- 查询路径差异已经远高于统一收益

也就是说：

- memory 必须独立 collection
- evidence 是否按资料类型拆，不要机械决策

## 12. PostgreSQL 在正式架构里的职责

`PostgreSQL` 不应被弱化成“可有可无的元数据表”。

它是整个系统的系统真相层，应负责：

- `documents`
- `artifacts`
- `chunks`
- `entities`
- `entity_relations`
- ingest / parse / chunk / index job 状态
- 版本治理
- 审计与回溯

### 12.1 PostgreSQL 不负责什么

- 不负责做正式主检索引擎
- 不负责承载 memory retrieval
- 不负责直接替代 vector DB

### 12.2 Qdrant 命中后为什么还要回 PG

因为命中只是 retrieval 结果，不是权威事实层。

Qdrant 命中后，gateway 仍应回到 `PostgreSQL`：

- 补全审计字段
- 补全权威 chunk 元数据
- 补全权威 citation 字段
- 校验状态
- 组装最终 bundle

## 13. 推荐的在线查询路径

### 13.1 正常路径

1. OpenClaw 或上层应用请求 gateway
2. gateway 标准化 `retrieval_query`
3. gateway 调 Qdrant 做 payload filtering + hybrid retrieval
   - 默认强制附带 `is_active = true`
4. Qdrant 返回 chunk 命中
5. gateway 回 PostgreSQL 取权威元数据和关系信息
6. gateway 组装 `retrieval_bundle`
7. 返回给 OpenClaw 或其他上层应用

### 13.2 什么时候先查 PG 再查 Qdrant

允许，但不作为唯一主路径。

适用场景：

- 复杂结构化预筛
- 某些严格业务规则必须先在真相层过滤
- 候选集合必须显著缩小后再查向量引擎

结论：

- `PG-first` 是一种策略
- `Qdrant-first with payload filtering` 才应是默认在线检索主路径

## 14. 推荐部署形态

### 14.1 第一阶段生产部署

建议采用以下部署形态：

- `PostgreSQL`
  - 独立服务
- `Qdrant`
  - 独立服务
- `MinIO`
  - 独立服务
- `FastAPI Gateway`
  - 独立服务
- `Celery Workers`
  - 独立服务
- `Redis`
  - 任务队列和缓存

### 14.2 为什么不把所有东西都塞进一个进程

因为这不是本地实验：

- ingest / parse / index 是离线重任务
- retrieval 是在线服务路径
- memory 是另一种语义路径

这些职责分开，后续才能演进。

## 15. 分阶段落地路线

### 15.1 Phase 1：证据主链打通

目标：

- 跑通 `document -> artifact -> extraction_unit -> chunk`
- Qdrant 中建立 evidence collection
- Gateway 返回稳定 `retrieval_bundle`

这一阶段先不要做：

- UI
- 复杂图谱
- 多租户复杂策略

### 15.2 Phase 2：Memory 接入

目标：

- 接入 Mem0
- 独立 memory collections
- 在 gateway 中做 evidence + memory context assembly

### 15.3 Phase 3：高级优化

目标：

- 更强 rerank
- 更细粒度 entity relation enrichment
- 可选图层
- collection 拆分优化

## 16. 风险与注意事项

### 16.1 不要把 memory 污染 evidence 主链

这是最大的设计风险之一。

### 16.2 不要让 OpenClaw 直连底层数据库

否则后续 contract 稳不住。

### 16.3 不要过早把 evidence collection 拆太碎

否则：

- schema 管理复杂
- 检索路径复杂
- 早期运维成本高

### 16.4 不要把 stars 当主裁决标准

stars 可以参考，但不能替代架构 fit。

## 17. 最终结论

本次正式技术决策为：

- 原始文档与 artifact：`S3 / MinIO`
- 系统真相层：`PostgreSQL`
- 主检索与向量数据库：`Qdrant`
- 服务访问层：`FastAPI Gateway`
- 异步任务层：`Celery + Redis`
- Memory 接入：`Mem0`，但与 `iBase` evidence layer 使用独立 collection / namespace

这套方案的关键不是“用了某个热门向量数据库”，而是把以下边界定清楚了：

- 真相层和检索层分离
- evidence 和 memory 分离
- agent 访问和底层实现分离
- retrieval contract 和底层索引实现分离

这才是后续避免大重构、支撑规模增长和多应用复用的核心。

## 18. 参考资料

- Qdrant Concepts  
  https://qdrant.tech/documentation/concepts/
- Qdrant Filtering  
  https://qdrant.tech/documentation/concepts/filtering/
- Qdrant Hybrid Queries  
  https://qdrant.tech/documentation/concepts/hybrid-queries/
- pgvector README  
  https://github.com/pgvector/pgvector
- FAISS  
  https://faiss.ai/
- FAISS GitHub  
  https://github.com/facebookresearch/faiss
- Milvus Filtered Search  
  https://milvus.io/docs/id/filtered-search.md
- Milvus Hybrid Search  
  https://milvus.io/docs/hybrid_search_with_milvus.md
- Weaviate Hybrid Search  
  https://docs.weaviate.io/weaviate/search/hybrid
- Weaviate Filters  
  https://docs.weaviate.io/weaviate/search/filters
- Mem0 Vector DB Overview  
  https://docs.mem0.ai/components/vectordbs/overview
- Mem0 Qdrant Integration  
  https://docs.mem0.ai/v0x/components/vectordbs/dbs/qdrant
