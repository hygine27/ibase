# iBase Architecture

日期：2026-04-11  
状态：修订稿  
目标读者：后续在 `systems/ibase` 上继续设计和实现的人  
关注重点：如何将非结构化文档，例如情报、研报、一页纸，转换为可反复查询、可回溯引用、可被上层应用复用的 `chunk`，并在其上持续编译公司、行业、概念等 understanding objects

## 1. 文档定位

这份文档不是 tracking 记录，也不是某个单一应用的接入说明。

它的目标是明确 `iBase` 的核心架构问题：

- 输入是异构、非结构化、质量不齐的原始资料
- 输出不是 summary 卡，也不是最终业务结论
- 输出应是一个可长期复用的 information layer
- 这个 information layer 的最小核心载体是 `chunk`

这里的 `chunk` 不是为了临时喂一次模型而切出来的 prompt 碎片，而是 `iBase` 内部的正式信息单元。它需要支持：

- 反复查询
- 精确引用
- 回溯原文
- 重建索引
- 重做排序
- 面向不同上层应用重复消费

## 2. 架构目标

`iBase` 的目标不是“帮某个脚本生成一张摘要卡”，而是提供一条稳定的主链：

`raw document -> normalized artifacts -> structured chunks -> retrieval bundle`

这条主链需要满足以下要求：

- 原文保真
  - 不让 rule-based summary 承担事实主入口。
- 可回溯
  - 任意一个 `chunk` 都必须能回到来源文档、来源 artifact、来源页码或来源段落。
- 可重放
  - 原始资料不变时，应能重新执行 chunking、enrichment、indexing，而不破坏 source of truth。
- 可扩展
  - 新增资料类型时，不应重写整套 retrieval 逻辑。
- 可复用
  - `company-profile`、主题卡、事件卡、盘中解释等上层应用应消费同一套 `chunk` 和 `retrieval bundle`。
- 可审计
  - 上层结论需要能解释“为什么召回了这些证据，而不是别的证据”。

## 3. 非目标

`iBase` 不负责：

- 最终公司卡文案生成
- 某个业务卡片的 section 设计
- 最终结论成文
- 用 summary 替代证据层

`iBase` 可以保留 summary 或 preview，但它们只能是 `artifact` 的一种，不是事实主链。

## 4. 核心设计判断

### 4.1 为什么核心产物必须是 chunk，而不是 summary

summary 的问题在于：

- 它本质是一次性的消费视角
- 它提前替后续应用做了压缩和取舍
- 它容易丢掉原文中的限定条件、时间条件、口径说明和反例
- 它不适合作为多种上层应用共享的证据基础

而 `chunk` 的目标不是“替人总结”，而是“保存一个可检索、可引用、可打分的信息片段”。

因此，`iBase` 的正式主链必须围绕 `chunk` 组织，而不是围绕 summary 组织。

### 4.2 什么叫“可反复查询的 chunk”

一个合格的 `chunk` 至少要满足六个条件：

- 可定位
  - 有稳定 `chunk_id`，能关联 `doc_id` 和 `artifact_id`。
- 可解释
  - 能说明它来自哪个文档、哪一页、哪一段、哪种切分策略。
- 可独立检索
  - 自身包含足够文本和元数据，支持 FTS、BM25、向量召回和过滤。
- 可拼装
  - 能和其他 `chunk` 组合成 bundle，供上层应用一次性消费。
- 可比较
  - 能计算质量、时效性、实体密度、数字密度、标题权重等排序特征。
- 可更新
  - 原文更新或切分算法升级时，可以重建而不是人工修补。

### 4.3 chunk 的边界不是固定字数，而是“信息单元”

`chunk` 不应该简单定义成“每 800 字切一段”。

对 `iBase` 来说，更合理的边界原则是：

- 优先按文档天然结构切
  - 标题
  - 小节
  - 段落组
  - 表格
  - 图片说明
- 在天然结构过大时，再做窗口化切分
- 在天然结构过小且语义过碎时，再做邻近合并

因此，chunking 应是“结构优先，长度兜底”的策略，而不是“长度优先，结构随缘”。

## 5. 分层架构

从架构上，`iBase` 可以分成六层：

### 5.1 Source Layer

职责：

- 接收原始资料
- 维护来源路径和基础元数据
- 定义 raw canonical source

典型输入：

- `library/onepage-stock`
- `library/paperless`
- `library/market-intelligence`
- `library/onepage-industry`
- `library/reference`

这一层的关键原则：

- `library/` 是正式 raw source
- `cache/` 只作为抓取缓存或过渡输入
- 不在这一层做面向某个应用的业务摘要

### 5.2 Artifact Layer

职责：

- 把原始资料及其派生产物登记成统一 artifact
- 消除“不同资料类型长得完全不一样”的异构问题

artifact 例子：

- raw markdown
- raw json
- raw pdf
- raw docx
- MinerU `full.md`
- MinerU `content_list.json`
- MinerU `layout.json`
- image OCR 文本
- preview summary
- generated note

关键判断：

- `document` 是逻辑主对象
- `artifact` 是 document 的具体可消费载体
- chunk 永远从 artifact 生成，不直接从“抽象文档概念”生成

### 5.3 Segmentation Layer

职责：

- 从 artifact 中抽取可切分的内容单元
- 统一进入 chunking 流程

这一层先不直接产出最终 `chunk`，而是先产出中间 extraction units，例如：

- heading block
- paragraph block
- bullet list block
- table block
- caption block
- metadata block

这么做的原因是：

- 不同来源文档的结构差异太大
- 如果直接从 raw text 切 chunk，会丢掉版面和结构信息
- 先抽 extraction units，后做 chunk 组合，能保留更多解释性

### 5.4 Chunk Layer

职责：

- 生成正式 `chunk`
- 赋予 `chunk` 稳定主键、引用锚点和检索字段

输出的 `chunk` 是 `iBase` 最核心的数据资产。

### 5.5 Enrichment Layer

职责：

- 给 chunk 补充查询和排序所需特征

典型 enrichment：

- 实体识别
- symbol / alias 映射
- 时间归一化
- 数字抽取
- 表格事实抽取
- 主题标签
- 文本质量评分
- OCR 噪音评分
- 重复内容指纹

### 5.6 Retrieval Layer

职责：

- 将 chunk 暴露为可查询、可过滤、可打包的信息层

主要能力：

- 精确过滤
- FTS / BM25
- 向量召回
- 去重
- 重排
- bundle 输出

### 5.7 逻辑架构：Source -> Evidence Base -> Compilation

当前阶段，`iBase` 的主目标不是提供一个通用 truth serving API，而是：

- 从 `Source` 持续接收和处理原始资料
- 在 `Evidence Base` 中沉淀可回溯、可校正的 canonical truth
- 在 `Compilation` 中持续输出公司、行业、概念等 understanding objects

这里的 `Compilation` 当前主要输出 profile，但未来不限制为 profile。

逻辑架构如下：

```text
Source
  -> Evidence Base
  -> Compilation
```

更细的职责边界如下：

```text
┌──────────────────────────────────────────────────────────────┐
│ Source                                                      │
│ raw files / notes / reports / meetings / market intelligence│
│ parse / normalize / extraction units / chunking / enrich    │
└──────────────────────────────┬───────────────────────────────┘
                               v
┌──────────────────────────────────────────────────────────────┐
│ Evidence Base                                               │
│ canonical persistence and replayable evidence base          │
│-------------------------------------------------------------│
│ documents / artifacts / extraction_units / chunks           │
│ entity_registry / aliases / lineage                         │
│ claim_keys / assertion_records / fact_states                │
│ snapshot_tokens / review_items / human_corrections          │
│ retrieval projection is a derived sidecar of Evidence Base  │
└──────────────────────────────┬───────────────────────────────┘
                               v
┌──────────────────────────────────────────────────────────────┐
│ Compilation                                                 │
│ truth-backed understanding compilation                      │
│-------------------------------------------------------------│
│ entity understanding / claim normalization                  │
│ adjudication / fact_state transition                        │
│ profile projection / timeline / change views                │
│ stale marking / rebuild orchestration                       │
│ company / industry / concept understanding outputs          │
└──────────────────────────────────────────────────────────────┘
```

这张逻辑图对应五条判断：

- `Source` 不是 authority，它是 canonical evidence 的上游输入域。
- `Evidence Base` 是正式 authority，review、correction、replay 都必须落在这一层。
- `Compilation` 消费 `Evidence Base`，但不反向成为 authority。
- `Qdrant` projection 不单独升成一级 layer，它是 `Evidence Base` 的派生 sidecar。
- 当前阶段不把 `Serving` 升成一级架构层，API/query surface 属于后续能力，不是主目标。

### 5.8 运行时路径图

先固定两条运行时路径，而不是继续用一张图同时表达写入流和查询流。

#### Write Path

```text
Note:
- PostgreSQL and Qdrant are the same physical instances used by Retrieval Path.
- Gateway and Job Runner are two separate processes.
- Idempotent dedup is enforced in Gateway by chunk_id.
- Async handoff is implemented via Redis / Celery.
- Gateway regenerates `citation_anchor` in the PG transaction.
- Gateway computes the target `projection_hash` before initializing `qdrant_sync_state`.

┌──────────────────────────┐
│ [IB-SRC] Raw Source      │
│ openclaw host filesystem │
└─────────────┬────────────┘
              │ (1) local read / file scan
              ▼
┌──────────────────────────┐
│ [IB-UP] Upstream         │
│ Processing               │
│ - parse / extract        │
│ - chunk / enrich         │
│ - initial embedding      │
│ - local retry queue      │
└─────────────┬────────────┘
              │ (2) HTTP push API
              │     API key auth / batch push
              │     idempotent push / chunk_id dedup
              ▼
┌──────────────────────────┐
│ [IB-GW] iBase Gateway    │
│ (online process)         │
│ - validate contract      │
│ - dedup by chunk_id      │
│ - write truth first      │
│ - init sync_state=pending│
│ - enqueue async task     │
└───────┬───────────┬──────┘
        │           │
        │ (3)       │ (4)
        │ write     │ enqueue
        ▼           ▼
┌──────────────────┐   ┌──────────────────────┐
│ [IB-PG]          │   │ Redis / Celery       │
│ PostgreSQL       │   │ Broker               │
│ Evidence Base    │   └──────────┬───────────┘
│ - documents      │              │ (5) consume task
│ - artifacts      │              ▼
│ - extraction_    │   ┌──────────────────────┐
│   units          │   │ [IB-JR] Job Runner   │
│ - chunks         │   │ (async worker)       │
│ - entities       │   │ - sync pending/failed│
│ - entity_        │   │ - write Qdrant       │
│   relations      │   │ - update PG sync     │
│ - qdrant_        │   │ - re-embedding jobs  │
│   sync_state     │   └───────┬────────┬─────┘
│ - ingest logs    │           │        │
└──────────────────┘           │        │
                               │ (6)    │ (7)
                               │ write  │ update
                               │ proj.  │ sync_state
                               ▼        ▼
                         ┌──────────────────────┐
                         │ [IB-QD] Qdrant       │
                         │ Single Instance      │
                         │ Collections:         │
                         │ - ibase_evidence_    │
                         │   chunks             │
                         │ - mem0_user_memory   │
                         │ - mem0_agent_memory  │
                         │                      │
                         │ Job Runner only      │
                         │ writes ibase_        │
                         │ evidence_chunks      │
                         └──────────────────────┘

[External Dependency] Embedding Service / API
- initial embedding: called by Upstream Processing
- re-embedding: called by Job Runner
```

#### Retrieval Path

```text
Note:
- PostgreSQL and Qdrant are the same physical instances used by Write Path.
- Gateway queries Qdrant first, then queries PostgreSQL and Mem0.
- Mem0 is an independent service and uses memory collections in the same Qdrant instance.
- Online evidence queries must always filter with `is_active = true`.
- Mem0 is optional sidecar enrichment, not evidence authority.

┌──────────────────────────┐
│ Consumers                │
│ - OpenClaw               │
│ - company-profile        │
│ - 主题卡 / 事件卡        │
│ - send request           │
│ - receive bundle         │
│ - evidence read-only     │
│ - memory updates via     │
│   Gateway                │
└─────────────┬────────────┘
              ▲
              │ (4) receive retrieval_bundle / context bundle
              │
              │ (1) retrieval / context API
              ▼
┌──────────────────────────┐
│ [IB-GW] iBase Gateway    │
│ (online process)         │
│ Step 1: query Qdrant     │
│         hybrid retrieval │
│         -> chunk_id list │
│ Step 2: query PostgreSQL │
│         by chunk_id      │
│ Step 3: query Mem0       │
│         for memory ctx   │
│ Step 4: assemble bundle  │
└───────┬──────────┬───────┘
        │          │
        │ (2)      │ (3a)
        │ hybrid   │ fetch metadata
        │ retrieval│ by chunk_id
        ▼          ▼
┌──────────────────┐   ┌──────────────────┐
│ [IB-QD] Qdrant   │   │ [IB-PG]          │
│ Single Instance  │   │ PostgreSQL       │
│ Collections:     │   │ Evidence Base    │
│ - ibase_evidence_│   │ - chunks         │
│   chunks         │   │ - citation_anchor│
│ - mem0_user_     │   │ - entity_        │
│   memory         │   │   relations      │
│ - mem0_agent_    │   │ - status/quality │
│   memory         │   └──────────────────┘
└─────────▲────────┘
          │ (3b) uses mem0_* collections
          │
┌─────────┴────────┐
│ [IB-MEM] Mem0    │
│ Service          │
│ Independent      │
│ Memory Service   │
│ - user prefs     │
│ - agent context  │
└──────────────────┘
```

#### 三层关系图：Source / Evidence Base / Compilation

下面这张图专门回答一个容易混淆的问题：

- `Source` 负责“资料从哪里来、如何被切成 chunk”
- `Evidence Base` 负责“正式 authority 在哪里”
- `Compilation` 负责“如何把 authority 编译成当前理解对象”

```mermaid
flowchart TB
    subgraph S[Source]
        RAW[Raw files / notes / reports]
        UP[Parse / normalize / extraction units / chunking]
    end

    subgraph E[Evidence Base]
        PG[PostgreSQL\ncanonical evidence base]
        QD[Qdrant\nretrieval projection sidecar]
        RV[Review / Correction]
    end

    subgraph C[Compilation]
        EU[Entity understanding]
        ADJ[Adjudication / fact_state transition]
        PROF[Profiles / timeline / change views]
    end

    RAW --> UP
    UP --> PG
    PG --> QD
    PG --> RV
    PG --> EU
    EU --> ADJ
    ADJ --> PROF
```

这张图对应四条冻结判断：

- `Source` 不等于 authority。
- `Evidence Base` 是 authority。
- `Compilation` 是 truth-backed compilation，不是 truth 本身。
- retrieval projection 依附于 `Evidence Base`，不单独升成一级 layer。

#### vNext 运行时总览：在 Source / Evidence Base / Compilation 之上补齐对象

上面的图描述的是当前已经冻结的基础资料主链。  
`iBase vNext` 不推翻这条主链，而是在运行时组件上补齐 `Evidence Base` 和 `Compilation` 所需的对象与流程。

当前阶段的主要新增对象是：

- `claim_key`
- `assertion_record`
- `fact_state`
- `profile_view`

系统级总览如下：

```text
                              IBASE VNEXT

        Raw Sources / Notes / Reports / Meetings / Market Intelligence
                                   |
                                   v
                     +------------------------------+
                     | [IB-UP] Upstream Processing  |
                     | parse / extract / chunk      |
                     | enrich / initial embedding   |
                     +---------------+--------------+
                                     |
                                     v
                     +------------------------------+
                     | [IB-GW] Gateway              |
                     | truth-first ingest           |
                     | contract validation          |
                     +---------------+--------------+
                                     |
                    +----------------+----------------+
                    |                                 |
                    v                                 v
         +----------------------+          +----------------------+
         | [IB-PG] PostgreSQL   |          | Redis / Celery       |
         | Evidence Base Store  |          | Async Orchestration  |
         |----------------------|          | Infrastructure       |
         +----------+-----------+          +----------+-----------+
         | documents            |                     |
         | artifacts            |                     v
         | extraction_units     |          +----------------------+
         | chunks               |          | [IB-JR] Job Runner   |
         | entity_registry      |          | projection / rebuild |
         | claim_keys           |          | compilation jobs     |
         | assertion_records    |          +----------+-----------+
         | fact_states          |                     |
         | snapshot_tokens      |                     |
         | profile_views        |                     v
         +----------+-----------+          +----------------------+
                    |                      | [IB-QD] Qdrant       |
                    |                      | Evidence Projection  |
                    |                      | Store                |
                    |                      +----------------------+
                    v
      +-----------------------------------------------------------+
      | Compilation                                               |
      |-----------------------------------------------------------|
      | entity understanding                                      |
      | claim normalization                                       |
      | assertion extraction                                      |
      | adjudication policy                                       |
      | fact_state transition                                     |
      | profile projection                                        |
      | timeline/change projection                                |
      | stale marking / rebuild                                   |
      +-------------------------------+---------------------------+
                                      |
                                      v
                    Company / Industry / Concept Outputs
```

这张图对应三条新增冻结判断：

- `IB-PG` 不再只承载 `chunk` truth，也承载 `claim/assertion/fact_state/view` truth。
- `IB-QD` 仍然主要承担 evidence retrieval projection，而不是成为 authority store。
- `Compilation` 是建立在当前 write path 和 retrieval path 之上的扩展过程，不是另一套平行系统。

命名约定：

- `Source / Evidence Base / Compilation`
  - 用于顶层逻辑边界
- `Store` / `Infrastructure`
  - 用于运行时存储或编排组件角色

更细的对象模型、state machine、contract schema，统一以 [understanding-architecture-vnext-final.md](/home/yh/.openclaw/workspace/projects/ibase/docs/understanding-architecture-vnext-final.md) 为准。

### 5.9 正式技术边界

当前冻结的模块缩写如下，后续文档、日志、任务名、接口命名统一沿用这套编码：

- `IB-SRC`
  - Raw Source access
- `IB-UP`
  - Upstream Processing
- `IB-GW`
  - iBase Gateway
- `IB-JR`
  - Job Runner
- `IB-PG`
  - PostgreSQL system of record
- `IB-QD`
  - Qdrant retrieval projection
- `IB-MEM`
  - Mem0 integration / memory service

这一版架构文档只保留当前已经冻结的正式技术边界：

- 原始资料与 sidecar：
  - 保留在 openclaw 安装主机侧，不迁入 Ubuntu 作为 raw source layer
- 上游处理：
  - 在资料所在侧完成 parse / chunk / enrich / initial embedding
- Ubuntu 侧：
  - `PostgreSQL` 作为 system of record
  - `Qdrant` 作为 retrieval projection
  - `Mem0` 作为独立 memory service
  - `Gateway` 与 `Job Runner` 分进程运行
  - `Redis / Celery` 作为异步任务交接

更完整的技术选型理由、替代方案比较、部署建议，统一以 [technology-decision.md](/home/yh/.openclaw/workspace/projects/ibase/docs/technology-decision.md) 为准。

## 6. 核心数据流：非结构化文档如何变成 chunk

这一节是整份架构文档的重点。

### 6.1 第一步：文档登记

目标是把原始资料变成统一的 `document` 记录。

每份 `document` 至少需要回答：

- 它来自哪里
- 它属于哪种 source type
- 它的原始文件路径是什么
- 它的创建时间和观察时间是什么
- 它是单文件文档还是一个 sidecar 目录族

建议字段：

- `doc_id`
- `source_type`
- `source_family`
- `source_path`
- `created_at`
- `observed_at`
- `title`
- `primary_language`
- `content_hash`
- `status`

这里的关键点是：

- `document` 解决“这份资料是什么”
- 但它还不解决“怎么检索其中的内容”

### 6.2 第二步：artifact 规范化

同一份 `document` 可能对应多个 artifact。

例如一份 `paperless` 文档，可能同时有：

- 原始 `pdf`
- 原始 `docx`
- MinerU `full.md`
- MinerU `content_list.json`
- MinerU `layout.json`
- 图片目录
- 处理状态 `processing.json`

规范化的目标是：

- 统一识别哪些 artifact 可直接切块
- 统一识别哪些 artifact 用于补充定位和版面信息
- 统一识别哪些 artifact 只是调试或预览用途

建议把 artifact 分为三类：

- `primary_text_artifact`
  - 适合直接抽正文，例如 `full.md`、标准 note、markdown onepage。
- `structural_artifact`
  - 适合提供结构和定位，例如 `content_list.json`、`layout.json`。
- `auxiliary_artifact`
  - 适合补充信息，但不直接作为 chunk 主文本来源，例如图片、processing 状态、preview summary。

这一步的产物不是 summary，而是一个明确判断：

- 该文档的主切块来源是谁
- 该文档的页码、标题、布局定位信息来自谁
- 该文档有哪些辅助 artifact 可以用于增强 chunk

### 6.3 第三步：抽取 extraction units

chunking 不应该直接对整篇文本做滑窗。

更好的方法是先从主 artifact 中抽 extraction units。

不同 source type 的建议策略：

#### onepage-stock / onepage-industry

优先策略：

- 按 markdown 标题切 section
- 在 section 内按段落组切 block
- 将明显的列表和表格作为独立 block

原因：

- 一页纸通常结构天然较好
- 章节标题对检索有很强的语义约束

#### market-intelligence

优先策略：

- 保留元数据头
- 正文按段落和列表切 block
- 对极短快讯可允许整条作为单一 chunk

原因：

- 情报通常篇幅不长
- 时效性比层级结构更重要

#### paperless / 长研报

优先策略：

- 以 MinerU `content_list.json` 和 `layout.json` 还原章节层级
- 用 `full.md` 提供正文文本
- 按 section -> subsection -> paragraph group 抽 block
- 表格单独抽成 table block
- 图片说明和图表标题抽成 caption block

原因：

- 长文最怕整篇滑窗导致语义边界错位
- 研报中的页码、表格和标题对后续引用很关键

这一步建议输出统一结构：

- `unit_id`
- `doc_id`
- `artifact_id`
- `unit_type`
- `text`
- `page_start`
- `page_end`
- `section_path`
- `order_index`
- `char_count`

### 6.4 第四步：由 extraction units 组合成 chunk

正式 `chunk` 应由 extraction units 组合而来，而不是直接对全文随机截断。

推荐策略如下：

#### 规则一：结构优先

如果一个 section block 本身长度适中，就直接成为一个 chunk。

#### 规则二：超长再切

如果一个 block 太长，再在 block 内做窗口化切分，但必须保留：

- 原 section 标题
- 页面范围
- 在 section 内的位置

#### 规则三：过短则并

如果一个 block 太短、信息密度不足，则与相邻 block 合并，但必须满足：

- 同属一个 section
- 页面范围连续
- 不跨越明显主题边界

#### 规则四：表格独立

表格不应简单并入正文 chunk。

更合理的做法是：

- 单独保存表格 chunk
- 单独抽 facts
- 与相邻正文 chunk 建关系

#### 规则五：列表保留原子性

如果 bullet list 本身表达了一组同主题事实，应尽量保留为一个 chunk，而不是拆成若干句子。

#### 规则六：chunk 必须有 citation anchor

任何进入正式检索层的 chunk，都必须带上稳定引用锚点，例如：

- 文档路径
- artifact 路径
- 页码范围
- section path
- unit range

### 6.5 第五步：chunk enrichment

原始 chunk 还不够直接支撑高质量查询。

在正式入索引前，建议补充以下信息：

- `entity_mentions`
  - 文中提到的公司、行业、主题、事件、产品、人名。
- `canonical_entities`
  - 归一化后的 symbol、行业 ID、概念 ID。
- `time_signals`
  - 文中明确提到的日期、季度、年份。
- `numeric_facts`
  - 比例、金额、销量、产能、增长率等数字。
- `quality_features`
  - OCR 噪音、是否标题壳、是否模板化语言、是否疑似目录页。
- `dedupe_features`
  - 内容指纹、近重复指纹、来源优先级。
- `retrieval_features`
  - 文本长度、实体密度、数字密度、标题权重、时效性分。

这一层的目标不是直接输出业务结论，而是让 chunk 后续“更容易被正确召回和正确排序”。

### 6.6 第六步：多索引入库

一个成熟的 `chunk` 不应只进入单一存储。

建议至少分成三类索引：

#### 结构化索引

存：

- `chunk_id`
- `doc_id`
- `artifact_id`
- source type
- symbol / entity relations
- 时间
- 页码
- 质量特征

用途：

- 精确过滤
- 审计回溯
- 去重控制

#### 稀疏文本索引

存：

- 主文本
- 标题
- section path
- 别名展开文本

用途：

- 关键词检索
- BM25 / FTS
- 高可解释召回

#### 向量索引

存：

- 语义 embedding

用途：

- 语义相似召回
- 别称、同义改写、弱提及召回

关键点是：

- `chunk` 是同一个 chunk
- 只是被投影进不同索引
- 查询时做 hybrid retrieval，而不是把不同索引视为不同数据源

## 7. chunk 的建议数据契约

以下不是最终 schema，但建议作为设计起点。

### 7.1 主键与身份字段

- `chunk_id`
- `doc_id`
- `artifact_id`
- `chunk_version`
- `chunk_type`
- `source_type`

### 7.2 文本与结构字段

- `title`
- `section_path`
- `text`
- `text_short`
- `page_start`
- `page_end`
- `order_index`
- `char_count`
- `token_estimate`

### 7.3 引用与回溯字段

- `citation_anchor`
- `source_path`
- `artifact_path`
- `unit_start`
- `unit_end`
- `content_hash`

### 7.4 检索增强字段

- `entity_mentions`
- `canonical_symbols`
- `concept_ids`
- `industry_ids`
- `event_tags`
- `as_of_date`
- `freshness_score`
- `numeric_density`
- `entity_density`
- `quality_score`
- `ocr_noise_score`

### 7.5 去重与治理字段

- `exact_fingerprint`
- `near_duplicate_fingerprint`
- `supersedes_chunk_id`
- `is_active`

## 8. 为什么要把 chunk 设计成“可重建资产”

对 `iBase` 来说，chunk 不应是一次性产物，而应是可重建资产。

这意味着：

- 原始 `document` 和 `artifact` 是 source of truth
- `chunk` 可以随着切分算法升级而重算
- embedding 可以随着模型升级而重建
- relation 可以随着映射表升级而重跑

因此系统实现上应避免：

- 手工修改单个 chunk 文本并将其视为最终真相
- 让上层应用直接依赖某个脆弱中间文件
- 把 chunk 生成过程写死在单一业务脚本里

## 9. 查询路径：上层如何反复消费 chunk

上层应用不应直接扫描原始文档，也不应直接依赖 preview summary。

标准查询路径应是：

1. 上层提出查询目标
   - 例如 symbol、主题、事件、时间窗、source type。
2. `IB-GW` 先做标准化查询与 payload filter 构建
   - 默认强制 `is_active = true`
3. `IB-GW` 调 `IB-QD` 做 hybrid retrieval
4. `IB-GW` 回 `IB-PG` 做权威 metadata / citation backfill
5. `IB-GW` 视需要再查 `IB-MEM`
6. 对结果做去重、重排、分组
7. 输出 `retrieval_bundle`
8. 上层应用消费 bundle，而不是自己拼原始资料

一个合格的 `retrieval_bundle` 至少应包含：

- `query_id`
- `bundle_type`
- 查询条件回显
- 命中的 chunk 列表
- 每个 chunk 的引用锚点
- 召回原因或得分特征
- 去重后的代表证据
- `coverage_summary`
- `warnings`
- 可选的关联 facts

## 10. 针对不同资料类型的 chunk 策略建议

### 10.1 onepage-stock

建议：

- 章节级 chunk 为主
- 列表和表格独立
- 对“公司概况 / 主营 / 财务 / 风险提示”类标题赋更高结构权重

不建议：

- 直接抽前三句生成所谓核心摘要，再把摘要当主输入

### 10.2 market-intelligence

建议：

- 保留时效性和来源信息
- 短文直接单 chunk
- 长文按段落组切
- 重点抽实体和时间信号

不建议：

- 为了统一格式强行做过度 chunking，导致一条快讯被切得支离破碎

### 10.3 paperless

建议：

- 依赖 MinerU sidecar 恢复结构
- section 和 table 分开处理
- 对页码、表格、图表标题保留强引用能力
- 大文档必须采用“召回相关 chunk”而不是“全文喂 writer”

不建议：

- 只保留一个 summary 卡
- 只保留纯文本全文，不保留结构和定位信息

## 11. 实现建议

实现上建议把这条主链拆成独立模块，而不是写成一个巨大的 ingest 脚本。

至少拆成：

- `document_registry`
- `artifact_registry`
- `extractors`
- `chunkers`
- `enrichers`
- `dedupe`
- `indexers`
- `retrievers`

这样做的好处是：

- source type 扩展时，影响面更可控
- chunking 策略可以独立迭代
- retrieval 不被某个单一资料源绑死

## 12. 当前阶段最应该先定死的东西

在真正开工前，最优先要定死的不是 UI，不是 writer prompt，而是以下几项 contract：

1. `document` contract
2. `artifact` contract
3. extraction unit contract
4. `chunk` contract
5. retrieval query contract
6. retrieval bundle contract

原因很简单：

- 只要这几个 contract 稳定，后续存储、索引、召回、上层接入都能并行演进
- 如果这些 contract 不稳定，后续所有脚本都会重新长成“各写各的 summary”

## 13. 一句话结论

`iBase` 的核心不是做 summary，而是把非结构化资料稳定地转成可回溯、可检索、可重建、可反复消费的 `chunk` 资产；只有这样，上层应用才能真正共享一条长期可维护的 evidence 主链。
