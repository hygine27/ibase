# iBase Understanding Architecture vNext

日期：2026-04-10  
状态：提案  
目标读者：继续设计和实现 `iBase` 的开发者、使用 `iBase` 构建研究代理或上层应用的工程师  
依赖文档：[architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md) [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)

## 1. Document Scope

这份文档定义 `iBase` 从“证据真值层 + 检索投影层”演进为“上市公司 / 行业持续理解系统”的新版架构。

它回答的问题是：

- `iBase` 在保留现有 truth-first write path 的前提下，如何新增理解层
- 为什么实体识别和实体理解必须由 agent / LLM 主导
- 如何让自动抽取、人工修正、检索投影、profile 更新在同一套系统里闭环
- 新版 `iBase` 与当前设计、与 `gbrain` 分别是什么关系

它不回答的问题是：

- 某一个具体模型或 prompt 的最终实现细节
- 某个前端或报告产品的页面布局
- 某个特定行业 taxonomy 的最终全集
- 某个单次任务如何在 UI 中呈现

这份文档是 `architecture.md` 和 `domain-model.md` 的续篇，不推翻现有事实层设计，而是在其上增加“持续理解”所需的语义层、事件层、事实层、profile 层和 review 机制。

## 2. Problem Statement

当前 `iBase` 已经解决了一个很重要的问题：

- 异构原始资料可被规范化
- 资料被稳定切成可回溯的 `chunk`
- PostgreSQL 作为 truth store
- Qdrant 作为 projection store
- truth-first ingest 与 async projection sync 已经分离
- reconcile / timeout reclaim 机制已建立

但当前 `iBase` 还没有正式解决下面这些问题：

- 某家上市公司的“当前理解”是什么
- 某个行业或主题的“当前理解”是什么
- 一条新证据进入后，系统应自动更新哪些公司 / 行业理解对象
- 实体识别、实体归一、关系理解、事实冲突、理解更新之间如何结构化闭环
- 人工修正 entity / relation / fact 后，如何稳定影响已经生成的理解对象

换句话说，当前 `iBase` 更像：

```text
raw sources -> chunks -> retrieval
```

而新版 `iBase` 需要演进成：

```text
raw sources -> chunks -> events/facts/entities -> understanding profiles -> retrieval + reasoning support
```

## 3. Design Goals

新版设计的目标如下：

- 保留当前 `iBase` 的事实层与投影层基本原则：
  - PostgreSQL 是 truth store
  - Qdrant 是 retrieval projection
  - ingest 与 projection 解耦
- 引入以 agent / LLM 为中心的实体识别与实体理解流程
- 增加事件层、事实层和 profile 层，让“公司理解”“行业理解”成为正式对象
- 保证任何理解更新都能追溯到 chunk / event / fact / source
- 默认自动运行，但允许在高风险节点人工介入
- 允许 profile 增量刷新，而不是每次只能全量重建
- 对 agent、MCP、上层应用提供统一 query / tool contract

## 4. Non-Goals

新版设计明确不追求下面这些目标：

- 不把 markdown page 当成 `iBase` 的 source of truth
- 不要求所有 entity detection 都人工确认
- 不让 LLM 直接把 prose profile 当作唯一真相
- 不把 “当前理解” 与 “底层事实对象” 合并成同一种对象
- 不在首版就解决所有跨市场、跨语言、跨层级 taxonomy 问题
- 不在首版就引入复杂的在线训练或 RL 流程

## 5. Current State Summary

当前 `iBase` 的核心运行形态可以概括为：

```text
                        CURRENT IBASE

   Source Files
   (markdown/json/pdf-derived)
            |
            v
   +------------------+
   | IB-UP            |
   | normalize/chunk  |
   +------------------+
            |
            v
   +------------------+        +----------------------+
   | IB-GW            |------->| Redis / Celery       |
   | truth-first      |        | sync task queue      |
   | ingest           |        +----------------------+
   +------------------+                    |
            |                              v
            v                     +------------------+
   +----------------------+       | IB-JR            |
   | PostgreSQL           |<------| rebuild          |
   | truth storage        |       | projection       |
   |----------------------|       +------------------+
   | documents            |                    |
   | artifacts            |                    v
   | artifact_extractions |       +------------------+
   | chunks               |------>| Qdrant           |
   | entities             |       | retrieval index  |
   | entity_relations     |       +------------------+
   | qdrant_sync_state    |
   | pipeline_runs        |
   +----------------------+
            ^
            |
   +------------------+
   | IB-RECONCILE     |
   | repair/recovery  |
   +------------------+
```

当前设计的优点：

- 事实层边界比大多数“知识库项目”清楚
- `document -> artifact -> artifact_extraction -> chunk` 的主链正确
- Qdrant 投影不直接反向污染 truth store
- async sync state 与 pipeline audit 已经建立

当前设计的缺口：

- 实体识别是“协议可承载”，还不是“系统层正式流程”
- 没有正式事件对象
- 没有正式事实对象
- 没有正式 `company_profile` / `industry_profile`
- 没有 correction propagation 机制
- 没有对 agent 暴露的 understanding-first contract

## 6. Comparison: Current Ibase vs GBrain

### 6.1 What GBrain Is

`gbrain` 的本质是一个 page-centric knowledge brain。它的核心对象是：

- `pages`
- `content_chunks`
- `links`
- `timeline_entries`
- `raw_data`

在 `gbrain` 中：

- entity 更接近 page
- slug 更接近 canonical identity
- aliases 往往存在 frontmatter 中
- compiled truth + timeline 是核心表达形式
- agent workflow 比数据库 schema 更重要

### 6.2 What Current Ibase Is

当前 `iBase` 的本质是一个 evidence-centric system。它的核心对象是：

- `document`
- `artifact`
- `artifact_extraction`
- `chunk`
- `entity`
- `entity_relation`
- `qdrant_sync_state`
- `pipeline_runs`

在 `iBase` 中：

- entity 不是 page，而是事实层对象
- `chunk` 是正式信息单元
- source of truth 在 PostgreSQL，不在 markdown 页面
- retrieval projection 与 truth layer 明确分离

### 6.3 What Should Be Borrowed From GBrain

新版 `iBase` 应吸收 `gbrain` 的以下思想：

- entity-driven read/write workflow
- compiled truth + timeline 作为“当前理解”的表达范式
- 每条新 signal 都应触发 entity understanding
- identity / alias / dedup 必须是一等问题
- graph / backlink / relationship 不是附属信息，而是理解结构的一部分

### 6.4 What Should Not Be Copied From GBrain

新版 `iBase` 不应照搬 `gbrain` 的以下做法：

- 不应让 page 成为主真值对象
- 不应把 alias 只放在 frontmatter 约定里
- 不应让 dedup 主要依赖 agent workflow discipline
- 不应让 profile 文本替代 event / fact / chunk 这些结构化层

### 6.5 Three-Way Comparison

| 维度 | current `iBase` | `gbrain` | `iBase vNext` |
| --- | --- | --- | --- |
| 核心范式 | evidence-centric | page-centric | registry-centric understanding |
| 主真值对象 | `chunk` 及其上游 evidence chain | `page` | `chunk + entity/event/fact registry` |
| identity 载体 | `entity` 协议位点，尚未完整闭环 | `page.slug` + aliases | `entity_registry` + `entity_aliases` + merge/split history |
| LLM 角色 | 可选抽取器 | 核心维护者 | 语义解释器与 profile synthesizer |
| 系统角色 | truth ingest / projection sync | page storage / linking | canonical persistence / dependency / governance |
| 当前理解载体 | 基本没有正式对象 | page compiled truth + timeline | `profiles` + `profile_sections` + `profile_timeline` |
| 冲突处理 | 尚未形成 fact conflict 闭环 | 多在 page 层消化 | `fact_records` + `fact_conflicts` + review routing |
| 人工介入点 | 运维与局部修正为主 | page 编辑较自然 | structured correction + invalidation + republish |
| 检索层 | Qdrant evidence retrieval | page/chunk retrieval | evidence retrieval + profile retrieval |
| 适合的问题 | 证据落库与检索 | 知识页维护 | 上市公司/行业持续理解 |

### 6.6 Summary

可以把两者差异概括成：

```text
gbrain:
signal -> page update

ibase vNext:
signal -> chunk -> entity understanding -> event/fact -> profile update
```

或者：

```text
gbrain = page-centric knowledge maintenance
ibase  = registry-centric evidence + understanding system
```

更具体地说，新版 `iBase` 相对当前设计的变化点是：

- 新增 `entity_mentions` / `entity_registry` / `entity_aliases`，把“提到了谁”和“系统认定它是谁”拆开
- 新增 `entity_events` / `fact_records`，把“发生了什么”和“当前可引用判断”拆开
- 新增 `profiles` / `profile_sections` / `profile_timeline`，把“当前理解”变成正式派生对象
- 新增 `profile_section_dependencies` / `human_corrections` / `review_items`，让人工修正能稳定传播到 profile 与检索层
- 保留 PostgreSQL truth store 与 Qdrant projection 的基本分工，不退回 page-as-truth

## 7. Core Design Principles

新版 `iBase` 采用以下核心原则：

### 7.1 LLM-First Semantic Understanding

实体识别与实体理解由 agent / LLM 主导，不由纯规则主导。

LLM 负责：

- 判断文本里提到了哪些值得进入系统的对象
- 判断对象的类型和语义角色
- 提议 canonical entity 绑定
- 抽取关系、事件、事实
- 生成 profile draft

### 7.2 Registry-Backed Canonical Truth

虽然 LLM 负责语义理解，但 canonical truth 必须由系统层持有。

系统层负责：

- entity registry
- alias registry
- taxonomy / ontology 约束
- confidence gating
- unresolved review queue
- provenance binding
- replayability

### 7.3 Profiles Are Derived Objects

`company_profile`、`industry_profile`、`concept_profile` 是 derived objects，而不是 source of truth。

source of truth 在：

- chunk
- entity registry
- relation claims / stable relations
- events
- facts
- human correction events

### 7.4 Human-In-The-Loop

系统默认自动运行，但高风险节点允许人工介入。

人工介入针对：

- 模糊 entity resolution
- 重要 taxonomy 决策
- 高价值事实冲突
- 高价值 profile 的最终发布

### 7.5 Every Understanding Change Must Be Traceable

任何 profile 的变化都必须能追溯到：

- 哪些 chunk
- 哪些 event
- 哪些 fact
- 哪些人工修正
- 哪个模型版本 / prompt 版本 / refresh run

## 8. Target Architecture Overview

新版 `iBase` 的目标架构如下：

```text
                         IBASE VNEXT

   Raw Sources
   (onepage / paperless / market-intelligence / etc)
            |
            v
   +----------------------+
   | IB-UP                |
   | parse/extract/chunk  |
   +----------------------+
            |
            v
   +----------------------+
   | IB-GW                |
   | truth-first ingest   |
   +----------------------+
            |
            +----------------------------------+
            |                                  |
            v                                  v
   +-----------------------------+    +----------------------+
   | PostgreSQL                  |    | Redis / Celery       |
   | Evidence Truth Layer        |    | async jobs           |
   +-----------------------------+    +----------------------+
            |                                  |
            v                                  v
   +--------------------------------------------+
   | Agent / LLM Understanding Pipeline         |
   |--------------------------------------------|
   | mention detect                             |
   | entity understand                          |
   | canonical proposal                         |
   | relation extract                           |
   | event extract                              |
   | fact extract                               |
   | impact plan                                |
   +--------------------------------------------+
            |
            v
   +-----------------------------+    +----------------------+
   | PostgreSQL                  |    | IB-JR                |
   | Entity/Event/Fact/Profile   |    | qdrant sync          |
   | Layer                       |    +----------------------+
   +-----------------------------+              |
            |                                   v
            v                          +----------------------+
   +-----------------------------+     | Qdrant               |
   | Profile Layer               |     | evidence retrieval   |
   | company / industry /        |     +----------------------+
   | concept understanding       |
   +-----------------------------+
            |
            v
   +-----------------------------+
   | Query / Tool / MCP Layer    |
   | evidence search             |
   | profile get                 |
   | explain changes             |
   +-----------------------------+
            |
            v
   Agents / Reports / Apps
```

## 9. Layered Architecture

### 9.1 Source Layer

职责：

- 接收原始资料和 signal
- 保留 source path、provider、business time
- 不做最终理解裁决

典型输入：

- onepage stock markdown
- onepage industry markdown
- paperless full.md
- market-intelligence json
- meeting note
- research memo
- chat/message-derived note

### 9.2 Evidence Truth Layer

职责：

- 保真持久化原始资料及切块结果
- 存储 `document -> artifact -> artifact_extraction -> chunk`
- 保存 chunk-level citation anchor
- 存储投影同步状态

这一层延续当前 `iBase` 的主链，不应被 page-centric 设计替代。

### 9.3 Entity Understanding Layer

职责：

- 由 agent / LLM 解析 chunk 的语义对象
- 识别 mentions
- 提议 canonical entities
- 识别关系、事件、事实候选
- 对无法稳定归一的对象标记 unresolved

### 9.4 Event / Fact Layer

职责：

- 把“文本中发生了什么”与“当前可引用的结构化判断”分开存储
- 让后续 profile update 不直接依赖原始 prose

### 9.5 Profile / Understanding Layer

职责：

- 为公司、行业、概念生成当前理解对象
- 提供 compiled truth + timeline 表达
- 为上层应用提供稳定消费面

### 9.6 Retrieval Layer

职责：

- 对 evidence 提供 keyword / vector / hybrid retrieval
- 对 profile 提供 understanding-first retrieval

### 9.7 Tool / Query Layer

职责：

- 统一对外 contract
- 同时支持 CLI、HTTP、MCP、agent tools

### 9.8 Review / Governance Layer

职责：

- 高风险节点 review
- correction event persistence
- stale marking
- publish / draft gating

## 10. Entity Understanding Design

### 10.1 Why Entity Understanding Must Be LLM-First

在上市公司 / 行业持续理解场景下，纯规则做不好这些问题：

- 简称、多义词、品牌名、主体公司之间的歧义
- 行业词汇、产业链环节、主题赛道之间的边界
- “北美云厂商”“头部互联网客户”这类 group mention 的解释
- 同一句话中的正负信号、条件约束、口径变化

因此需要让 agent / LLM 主导语义理解。

### 10.2 Conceptual Pipeline

实体理解流程如下：

```text
chunk
  -> mention detection
  -> entity typing
  -> canonical entity proposal
  -> relation extraction
  -> event extraction
  -> fact extraction
  -> impacted profile planning
```

### 10.3 Mention vs Entity vs Relation vs Fact

边界定义：

- mention
  - 文本中的一个显式或隐式提及片段
- entity
  - 注册表里的 canonical object
- relation
  - 两个 entity 之间的结构化连接
- event
  - 具有业务时间和业务意义的变化单元
- fact
  - 可被当前理解引用的结构化判断

### 10.4 Canonical Entity Types

首版建议支持以下 entity types：

- `company`
- `industry`
- `concept`
- `product`
- `brand`
- `person`
- `organization`
- `security`
- `company_group`
- `supply_chain_role`
- `geography`

### 10.5 Registry Responsibilities

entity registry 层负责：

- canonical id
- canonical name
- aliases
- symbol / ticker / external ids
- status
- merge / split history
- taxonomy binding

### 10.6 What "Agent Detects Entities" Means

这里的 `agent detects entities` 不是指 agent 直接往库里写一个“实体名字符串”。

它至少要完成四个动作：

- 找 mention
  - 文本里哪些片段值得进入理解流程
- 做 typing
  - 这是公司、概念、产品，还是一个 group mention
- 做 resolution proposal
  - 这个 mention 最可能绑定哪个 canonical entity，或者目前无法绑定
- 做 semantic role judgment
  - 这个对象在句子里是被评价对象、客户群、需求驱动、竞争对手，还是条件约束

因此，“detect entities” 实际上更接近：

```text
mention discovery
  + type inference
  + canonical binding proposal
  + role understanding
```

## 11. Event and Fact Model

### 11.1 Why Events Are Needed

chunk 是 evidence atom，但不是 business-relevant change unit。

要做持续理解，必须引入 event，使系统能回答：

- 最近发生了什么
- 哪个变化影响了当前判断
- 哪些变化应进入 timeline

### 11.2 Why Facts Are Needed

如果没有 fact layer，profile 只能每次直接从 prose 总结，后果是：

- 冲突难以结构化保存
- profile 难以局部刷新
- 人工修正难以传播

所以必须引入 fact objects。

### 11.3 Event/Fact Relationship

```text
chunk
  -> event extraction
  -> fact extraction

events explain change over time
facts support current understanding
profiles consume both
```

## 12. Profile / Understanding Layer

### 12.1 Purpose

profile layer 不是为了替代 evidence layer，而是为了把 evidence layer 持续沉淀成理解对象。

### 12.2 Core Profile Types

首版建议支持：

- `company_profile`
- `industry_profile`
- `concept_profile`

### 12.3 Profile Structure

建议每个 profile 包含两层：

```text
compiled truth
---
timeline
```

其中：

- compiled truth
  - 当前最佳理解
  - 允许按 section 组织
- timeline
  - append-only 的演进记录
  - 由 event / fact / correction 派生

### 12.4 Suggested Company Profile Sections

- business_overview
- product_exposure
- customer_structure
- supply_chain_position
- competitive_position
- operating_signals
- recent_changes
- risks_and_debates

### 12.5 Suggested Industry Profile Sections

- industry_definition
- chain_structure
- demand_drivers
- supply_drivers
- competitive_landscape
- key_companies
- recent_changes
- open_questions

## 13. Data Model

### 13.1 Existing Tables Kept

保留并继续使用：

- `documents`
- `artifacts`
- `artifact_extractions`
- `chunks`
- `entities`
- `entity_relations`
- `qdrant_sync_state`
- `pipeline_runs`

### 13.2 New Core Tables

建议新增：

- `entity_registry`
- `entity_aliases`
- `entity_mentions`
- `relation_claims`
- `stable_relations`
- `entity_events`
- `fact_records`
- `fact_conflicts`
- `impacted_entities`
- `profiles`
- `profile_sections`
- `profile_timeline`
- `profile_refresh_runs`
- `profile_section_dependencies`
- `human_corrections`
- `review_items`

### 13.3 Object Relationships

```text
chunk
  -> entity_mentions
  -> relation_claims
  -> entity_events
  -> fact_records

entity_registry
  -> entity_aliases
  -> stable_relations
  -> profiles

profiles
  -> profile_sections
  -> profile_timeline
  -> profile_refresh_runs
```

### 13.4 Legacy Table Compatibility

`iBase` 当前已有 `entities` 与 `entity_relations`，新版不能让两套实体模型长期并存且语义不清。

建议迁移语义如下：

- `entity_registry`
  - canonical identity truth
- `entity_mentions`
  - chunk 级 mention / resolution result
- `relation_claims`
  - chunk 级关系候选
- `stable_relations`
  - 经聚合或审核后的稳定关系

对现有表的建议：

- `entities`
  - 在迁移期保留，作为 legacy extraction object
  - 中长期改造成 compatibility view，或逐步废弃
- `entity_relations`
  - 在迁移期保留
  - 中长期映射到 `relation_claims` / `stable_relations`

原则上：

- 新写路径写入新表
- 老接口必要时通过 compatibility view 继续服务
- 不再把 `entities` 当成最终 canonical registry

## 14. Dependency and Invalidation Model

### 14.1 Why Dependency Tracking Is Required

如果人工修正 relation / fact 后系统不知道哪些 profile 依赖它，就会发生：

- truth 已经改对
- published profile 仍然是旧理解

这是不可接受的。

### 14.2 Dependency Model

每次 profile refresh 都要记录：

- used entity ids
- used relation ids
- used fact ids
- used event ids
- used chunk ids
- model version
- prompt version

同时，每个 section 要记录 dependency metadata。

### 14.3 Invalidation Rules

建议规则：

- entity merge / split
  - full-profile rebuild
- relation correction
  - section refresh preferred
  - full rebuild as fallback
- fact correction
  - section refresh
- taxonomy change
  - broad invalidation

### 14.4 Profile State Transition After Correction

人工修正不会直接原地覆盖已有 profile 文本，而是走显式状态迁移：

```text
published(v=n)
  -> stale(v=n)
  -> rebuilding(v=n+1)
  -> draft_ready(v=n+1)
  -> published(v=n+1)
```

建议语义如下：

- `published`
  - 当前对外可读版本
- `stale`
  - 底层依赖已经变化，但新版本尚未完成
- `rebuilding`
  - refresh worker 正在基于新 truth 重建
- `draft_ready`
  - 新版本生成完成，等待自动发布或人工审批
- `published(v=n+1)`
  - 新版本替代旧版本，旧版本进入 history

这样做的意义是：

- 人工修正 entity / relation / fact 后，旧 profile 不会悄悄失真
- 上层系统可看到 `stale_reason` 与 `stale_since`
- 所有已发布版本都可审计和回放

## 15. End-to-End Processing Flows

### 15.1 New Signal to Profile Refresh

```text
signal
  -> chunk persistence
  -> LLM entity understanding
  -> mention/entity/relation/event/fact persistence
  -> impacted profile plan
  -> profile refresh enqueue
  -> LLM profile synthesis
  -> publish draft
```

### 15.2 Manual Correction to Profile Regeneration

```text
manual correction
  -> truth-layer update
  -> correction event
  -> dependency lookup
  -> stale marking
  -> profile refresh enqueue
  -> new draft generated
  -> publish / approve
```

### 15.3 Relation Correction Affecting Retrieval Projection

```text
relation correction
  -> entity projection for chunk changed
  -> qdrant_sync_state target stale
  -> async resync by IB-JR
  -> profile stale
  -> profile refresh
```

### 15.4 Unresolved Entity Review Flow

```text
LLM proposes entity
  -> confidence too low
  -> create review item
  -> human resolves
  -> canonical registry updated
  -> downstream claims/events/facts re-bound
  -> profiles refreshed
```

### 15.5 Worked Example: 中际旭创 / 800G 光模块 / 北美云厂商 Capex

输入 signal：

```text
今天和中际旭创管理层聊了，感觉他们对 800G 光模块的需求判断还是偏积极，
但北美云厂商 capex 节奏有点扰动。
```

建议系统处理如下：

```text
raw note
  -> chunk persisted
  -> agent detects mentions
  -> canonical resolution
  -> relation/event/fact extraction
  -> impacted profiles planned
  -> profile sections refreshed
```

第一步，mention detection：

- `中际旭创`
- `800G 光模块`
- `北美云厂商`
- `capex 节奏`

第二步，canonical proposal：

- `中际旭创`
  - bind 到 `company:zhongji-xuchuang`
- `800G 光模块`
  - bind 到 `concept:800g-optical-module`
  - 或按 taxonomy 设计 bind 到 `product_family:800g-optical-module`
- `北美云厂商`
  - 识别为 `company_group`，可能绑定到现有 group entity
  - 若无稳定对象则先落 unresolved group proposal
- `capex 节奏`
  - 通常不单独作为 entity，更多作为 event/fact qualifier

第三步，relation / event / fact：

- relation claim
  - `中际旭创` `exposed_to` `800G 光模块`
- event claim
  - `北美云厂商 capex 节奏扰动`
  - business_time 取 note 所属会谈时间
- fact claim
  - `中际旭创` 在 `800G 光模块需求判断` 上给出 `偏积极` 信号
  - 该 fact 需要引用原 chunk，并标注来源口径为 management conversation
- inference
  - “capex 节奏扰动可能影响订单兑现节奏” 只能作为 inference，不能伪装成 observation

第四步，impact plan：

- refresh `company_profile:zhongji-xuchuang`
  - `product_exposure`
  - `operating_signals`
  - `recent_changes`
- refresh `industry_profile:optical-module`
  - `demand_drivers`
  - `recent_changes`
- optional refresh `concept_profile:800g-optical-module`
  - 若该 concept 已被正式管理

第五步，profile synthesis：

- 在 `company_profile` 的 `operating_signals` 中写入：
  - 近期管理层对 `800G 光模块` 需求判断偏积极
- 在 `recent_changes` 或 timeline 中写入：
  - 北美云厂商 capex 节奏扰动可能影响需求兑现节奏
- 所有句子必须带 supporting chunk ids

如果后续人工介入并修改：

- 把 `北美云厂商` 从 unresolved group 改绑到既有 `company_group:hyperscalers-na`
- 或把 `800G 光模块` 从 `concept` 改为 `product_family`

则系统需要：

- 记录 correction event
- 重绑 relation/event/fact 依赖
- 标记受影响 profile 为 `stale`
- 重新生成新版本，而不是手工改旧 profile 文本

## 16. Human Review and Intervention

### 16.1 General Rule

采用：

```text
human-in-the-loop
not
human-in-the-path
```

### 16.2 Review Tiers

建议三层：

```text
level 1: auto commit
level 2: reviewable but non-blocking
level 3: approval required
```

### 16.3 Review Routing Matrix

| 场景 | 默认路由 | 说明 |
| --- | --- | --- |
| mention detection 高置信、低价值实体 | level 1 | 自动提交 |
| 已存在 canonical entity 的高置信绑定 | level 1 | 自动提交 |
| 新 alias 写入，但映射到已有高置信实体 | level 1 | 自动提交并审计 |
| group mention 首次出现 | level 2 | 可自动落草稿，但进入 review queue |
| 新 concept proposal | level 2 | 不阻塞 ingest，但不直接升级为高权重 profile target |
| relation claim 影响高价值公司核心画像 | level 2 | 可先落 draft，再等待复核 |
| fact conflict 涉及重要经营判断 | level 2 | 允许继续写库，但 profile 发布带 warning |
| entity merge / split | level 3 | 必须人工批准 |
| taxonomy 一级层级调整 | level 3 | 必须人工批准 |
| high-value profile publish | level 3 | 必须人工批准 |
| 低置信 unresolved entity resolution | level 3 | 必须人工批准 |

建议初始阈值：

- `resolution_confidence >= 0.90`
  - 默认 level 1
- `0.60 <= resolution_confidence < 0.90`
  - 默认 level 2
- `< 0.60`
  - 默认 level 3

但以下标签直接提升到更高 review tier：

- `high_materiality`
- `merge_split`
- `taxonomy_change`
- `profile_publish_gate`
- `cross_entity_conflict`

### 16.4 Cases Requiring Human Attention

- entity resolution ambiguity
- taxonomy / ontology disputes
- high-materiality fact conflicts
- high-value profile publish

### 16.5 Cases That Should Stay Automatic

- chunk persistence
- ordinary mention detection
- ordinary entity linking
- ordinary relation extraction
- ordinary low-value profile refresh

## 17. Agent / LLM Responsibilities

### 17.1 Entity Understanding Worker

职责：

- detect mentions
- infer entity types
- propose canonical entity bindings
- extract relations
- extract events
- extract facts
- propose impact set

### 17.2 Profile Synthesis Worker

职责：

- read events/facts/chunks for one profile target
- synthesize compiled truth
- synthesize section drafts
- synthesize timeline items
- preserve citation trace

### 17.3 Boundary

LLM 是 semantic interpreter，不是 primary truth holder。

## 18. Prompt / Output Contract Design

### 18.1 Entity Understanding Output

建议输出 schema 至少包含：

- mentions
- entity proposals
- resolution confidence
- relation claims
- event claims
- fact claims
- impact targets

建议 contract 形态如下：

```json
{
  "chunk_id": "chk_20260410_001",
  "document_id": "doc_meeting_20260410",
  "model_version": "llm-entity-worker-v3",
  "mentions": [
    {
      "surface": "中际旭创",
      "span_text": "今天和中际旭创管理层聊了",
      "entity_type": "company",
      "semantic_role": "subject_of_operating_view",
      "resolution": {
        "status": "resolved",
        "entity_id": "company:zhongji-xuchuang",
        "confidence": 0.98
      }
    },
    {
      "surface": "北美云厂商",
      "span_text": "但北美云厂商 capex 节奏有点扰动",
      "entity_type": "company_group",
      "semantic_role": "demand_side_customer_group",
      "resolution": {
        "status": "unresolved_candidate",
        "candidate_entity_ids": [
          "company_group:hyperscalers-na"
        ],
        "confidence": 0.63
      }
    }
  ],
  "relation_claims": [
    {
      "subject_entity_id": "company:zhongji-xuchuang",
      "predicate": "exposed_to",
      "object_entity_id": "concept:800g-optical-module",
      "evidence_chunk_ids": ["chk_20260410_001"],
      "confidence": 0.88
    }
  ],
  "event_claims": [
    {
      "event_type": "customer_capex_pacing_change",
      "subject_entity_id": "company_group:hyperscalers-na",
      "polarity": "negative",
      "business_date": "2026-04-10",
      "evidence_chunk_ids": ["chk_20260410_001"],
      "confidence": 0.74
    }
  ],
  "fact_claims": [
    {
      "fact_type": "demand_signal",
      "subject_entity_id": "company:zhongji-xuchuang",
      "qualifier_entity_ids": ["concept:800g-optical-module"],
      "value": "positive",
      "source_kind": "management_conversation",
      "evidence_chunk_ids": ["chk_20260410_001"],
      "confidence": 0.86,
      "statement_mode": "observation"
    },
    {
      "fact_type": "demand_realization_risk",
      "subject_entity_id": "company:zhongji-xuchuang",
      "qualifier_entity_ids": [
        "concept:800g-optical-module",
        "company_group:hyperscalers-na"
      ],
      "value": "elevated",
      "evidence_chunk_ids": ["chk_20260410_001"],
      "confidence": 0.58,
      "statement_mode": "inference"
    }
  ],
  "impact_targets": [
    {
      "profile_id": "company_profile:zhongji-xuchuang",
      "reason": "company fact changed"
    },
    {
      "profile_id": "industry_profile:optical-module",
      "reason": "industry demand signal changed"
    }
  ],
  "warnings": [
    "group mention unresolved with medium confidence"
  ]
}
```

### 18.2 Profile Synthesis Output

建议输出 schema 至少包含：

- profile target id
- compiled truth draft
- section drafts
- timeline entries
- supporting citations
- synthesis confidence / warning notes

建议 contract 形态如下：

```json
{
  "profile_id": "company_profile:zhongji-xuchuang",
  "profile_type": "company_profile",
  "refresh_run_id": "prr_20260410_0042",
  "input_scope": {
    "entity_ids": ["company:zhongji-xuchuang"],
    "fact_ids": ["fact_901", "fact_902"],
    "event_ids": ["evt_771"],
    "chunk_ids": ["chk_20260410_001"]
  },
  "compiled_truth": {
    "summary": "公司近期对 800G 光模块需求判断偏积极，但北美云厂商 capex 节奏扰动增加需求兑现节奏的不确定性。",
    "statement_mode": "mixed_observation_and_inference"
  },
  "sections": [
    {
      "section_key": "operating_signals",
      "draft_text": "管理层交流显示，公司对 800G 光模块需求判断仍偏积极。",
      "supporting_chunk_ids": ["chk_20260410_001"],
      "supporting_fact_ids": ["fact_901"],
      "warnings": []
    },
    {
      "section_key": "recent_changes",
      "draft_text": "北美云厂商 capex 节奏扰动，可能影响需求兑现节奏。",
      "supporting_chunk_ids": ["chk_20260410_001"],
      "supporting_event_ids": ["evt_771"],
      "warnings": ["contains inference"]
    }
  ],
  "timeline_entries": [
    {
      "business_date": "2026-04-10",
      "entry_text": "管理层交流释放偏积极的 800G 需求信号，同时北美云厂商 capex 节奏出现扰动。",
      "supporting_chunk_ids": ["chk_20260410_001"]
    }
  ],
  "quality": {
    "confidence": 0.83,
    "citation_density": 1.0,
    "has_unresolved_dependencies": true
  },
  "publish_recommendation": {
    "route": "reviewable_non_blocking",
    "reasons": ["depends on unresolved company_group binding"]
  }
}
```

### 18.3 Constraint Principles

- 必须引用 supporting chunk ids
- 必须区分 observation / inference
- 必须保留 unresolved items
- 不允许 silently discard conflicts

额外约束：

- entity worker 不直接创建 canonical truth，只能提出 proposal
- profile worker 不直接修改 `fact_records`，只能消费它们
- profile worker 必须返回 dependency footprint，供后续 invalidation 使用
- 任一 worker 输出若缺少 citation，不得进入 published profile

## 19. Query / MCP / Tool Contract

建议新增或统一以下对外能力：

- `search_evidence`
- `get_chunk`
- `get_company_profile`
- `get_industry_profile`
- `get_profile_timeline`
- `explain_profile_change`
- `list_recent_events`
- `list_fact_conflicts`
- `refresh_profile`
- `resolve_entity_review_item`

这些工具面应为：

- CLI
- HTTP
- MCP
- internal orchestration

共享同一份 contract-first schema。

### 19.1 Example: `get_company_profile`

请求：

```json
{
  "profile_id": "company_profile:zhongji-xuchuang",
  "version": "latest",
  "include_sections": [
    "operating_signals",
    "recent_changes"
  ],
  "include_timeline": true,
  "include_dependencies": false
}
```

响应：

```json
{
  "profile_id": "company_profile:zhongji-xuchuang",
  "status": "published",
  "freshness": {
    "is_stale": false,
    "last_refresh_at": "2026-04-10T10:30:00Z"
  },
  "sections": [
    {
      "section_key": "operating_signals",
      "text": "管理层交流显示，公司对 800G 光模块需求判断仍偏积极。",
      "supporting_chunk_ids": ["chk_20260410_001"]
    },
    {
      "section_key": "recent_changes",
      "text": "北美云厂商 capex 节奏扰动，可能影响需求兑现节奏。",
      "supporting_chunk_ids": ["chk_20260410_001"],
      "warnings": ["contains inference"]
    }
  ],
  "timeline": [
    {
      "business_date": "2026-04-10",
      "entry_text": "管理层交流释放偏积极的 800G 需求信号，同时北美云厂商 capex 节奏出现扰动。"
    }
  ]
}
```

### 19.2 Example: `explain_profile_change`

请求：

```json
{
  "profile_id": "company_profile:zhongji-xuchuang",
  "from_version": 12,
  "to_version": 13
}
```

响应：

```json
{
  "profile_id": "company_profile:zhongji-xuchuang",
  "from_version": 12,
  "to_version": 13,
  "changed_sections": [
    {
      "section_key": "recent_changes",
      "reason": "new event and fact linked to 2026-04-10 management note",
      "added_chunk_ids": ["chk_20260410_001"],
      "added_event_ids": ["evt_771"],
      "added_fact_ids": ["fact_901", "fact_902"]
    }
  ],
  "correction_events": [],
  "publish_route": "reviewable_non_blocking"
}
```

## 20. Retrieval Strategy

新版 retrieval 不应只依赖 vector search。

建议组合：

- keyword retrieval
- vector retrieval
- optional event retrieval
- RRF fusion
- dedup
- diversity controls
- rerank

建议的 diversity 维度：

- source type diversity
- time diversity
- entity diversity
- evidence type diversity

同时显式区分：

- evidence retrieval
- profile retrieval

## 21. Health, Quality, and Observability

建议跟踪以下指标：

- ingest success rate
- projection sync health
- entity resolution confidence distribution
- unresolved review queue size
- fact conflict count
- profile freshness by type
- profile citation density
- stale section count
- profile refresh latency
- chunk coverage by entity / industry

## 22. Migration Plan

### Phase 1: Entity Layer Scaffolding

- 建立 entity registry / alias / mention 表
- 新增 LLM entity understanding worker
- 不立即重构所有上游 source builders

### Phase 2: Event / Fact Persistence

- 引入 event / fact objects
- 引入 relation claims
- 对高价值 source type 先落地

### Phase 3: Profile Layer

- 新增 company / industry / concept profiles
- 新增 refresh planner / refresh worker
- 先支持 full rebuild

### Phase 4: Human Review Loop

- 引入 review items
- 引入 human corrections
- 引入 stale propagation

### Phase 5: Unified Query / Tool Layer

- 将 evidence/profile 查询能力整理为统一 contract
- 接入 CLI / MCP / HTTP

### Phase 6: Partial Refresh and Governance

- section-level refresh
- draft/published states
- publish gates for high-value entities

## 23. Compatibility with Existing Modules

建议模块演进如下：

- `contracts/`
  - 保留，新增 entity / event / fact / profile contracts
- `domain/`
  - 保留，扩展核心领域对象
- `gw/`
  - 保留，继续 truth-first ingest
- `jr/`
  - 保留，扩展 projection + profile refresh orchestration
- `pg/`
  - 保留，扩展 repository / schema / unit of work
- `qd/`
  - 保留，增强 retrieval strategy
- `up/`
  - 保留，逐步增加 LLM extraction hooks

建议新增模块：

- `ev/`
  - event derivation
- `fc/`
  - fact derivation / conflict handling
- `eu/`
  - entity understanding
- `pr/`
  - profile planning / synthesis / publishing
- `qr/`
  - query layer
- `tool/`
  - contract-first tool definitions
- `rv/`
  - review / correction / governance

## 24. Open Questions

以下问题需要后续明确：

- `company_group` 是否作为一级 canonical entity type
- `industry` 与 `concept` 的边界由谁定义、如何演化
- 首版 fact schema 的最小集合是什么
- `profile` 是否允许 editorial override
- 哪些实体属于 high-value publish-gated pool
- `event` 与 `fact` 的自动抽取何时允许直接上线、何时必须进入 review
- concept / product / supply-chain-role 三者的分层规则是否单独建 taxonomy 文档

## 25. Appendix: ASCII Summary Diagrams

### 25.1 Current vs vNext

```text
CURRENT
-------
source
  -> ingest
  -> PG truth
  -> async sync
  -> Qdrant
  -> search chunks

VNEXT
-----
source
  -> ingest
  -> PG truth
  -> LLM entity understanding
  -> events/facts/entities
  -> profile refresh
  -> Qdrant + profile retrieval
```

### 25.2 GBrain vs Ibase

```text
gbrain:
signal -> page update

ibase vNext:
signal -> chunk -> entity understanding -> event/fact -> profile update
```

### 25.3 Correction Propagation

```text
manual correction
   -> truth update
   -> correction event
   -> dependency lookup
   -> stale marking
   -> profile refresh
   -> publish/approve
```

### 25.4 Entity Pipeline

```text
chunk
  -> mention detection
  -> entity typing
  -> canonical proposal
  -> relation extraction
  -> event extraction
  -> fact extraction
  -> impacted profile planning
```
