# iBase Context And Design Tracking

日期：2026-03-28  
状态：进行中  
范围：`systems/ibase`

## 1. 当前基线

本轮已形成的架构与设计基线如下：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)
- [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
- [storage.md](/home/yh/.openclaw/workspace/projects/ibase/docs/storage.md)
- [retrieval.md](/home/yh/.openclaw/workspace/projects/ibase/docs/retrieval.md)
- [technology-decision.md](/home/yh/.openclaw/workspace/projects/ibase/docs/technology-decision.md)
- [ib-pg-design.md](/home/yh/.openclaw/workspace/projects/ibase/docs/ib-pg-design.md)
- [001_ib_pg_v1_schema.sql](/home/yh/.openclaw/workspace/projects/ibase/sql/001_ib_pg_v1_schema.sql)

## 2. 模块缩写

后续 tracking、任务名、提交信息、接口命名统一沿用：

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

## 3. 当前推荐推进顺序

后续设计与实现统一按下面顺序推进，不再来回跳层：

1. `IB-PG`
   - system of record 先冻结
2. `IB-QD`
   - 设计 Qdrant projection 与 payload
3. `IB-GW`
   - 定 ingest / retrieval contract 与 PG 写入主链
4. `IB-JR`
   - 定异步刷库、补刷、重建、对账
5. `IB-UP`
   - 将 parse / extract / chunk / enrich / initial embedding contract 对齐到 `IB-GW`
6. `IB-MEM`
   - evidence 主链稳定后再接入
7. Consumers migration
   - 最后迁移 `company-profile`、主题卡、事件卡、OpenClaw agent

## 4. 当前进度

截至当前，状态如下：

- 已完成
  - `IB-SRC`
    - raw source 边界已明确，正式 raw canonical source 以 `library/` 为准
  - `IB-PG`
    - schema 设计已冻结并已落成 DDL
    - `ibase` 数据库已创建
    - [001_ib_pg_v1_schema.sql](/home/yh/.openclaw/workspace/projects/ibase/sql/001_ib_pg_v1_schema.sql) 已成功执行
  - `IB-GW`
    - ingest push contract、retrieval contract、PG 写入主链、audit 规则已通过专项 review
    - 已并回正式文档：
      - [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
      - [retrieval.md](/home/yh/.openclaw/workspace/projects/ibase/docs/retrieval.md)
      - [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
  - `IB-UP`
    - chunking contract 与 `chunk_id` 稳定性规则已通过专项 review
    - 已并回正式文档：
      - [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
  - `IB-JR`
    - 高层职责已冻结：异步刷 Qdrant、补刷 sync_state、支持 re-embedding / rebuild
  - `IB-QD`
    - 已确定为 retrieval projection，Qdrant 已在 Ubuntu 安装完成
    - collection / payload / vectors / filter schema 已通过专项 review
  - `IB-MEM`
    - 已确定采用 Mem0 作为独立 memory service，但尚未进入详细设计
  - 文档层
    - 已形成当前架构基线

- 正在推进
  - `IB-JR`
    - 进入异步刷库、补刷、重建、对账详细设计阶段

- 暂未开始
  - `IB-JR` 代码实现
  - `IB-UP` parse / extract / enrich producer 实现细化
  - `IB-MEM` 接入 contract
  - Consumers migration 设计

## 5. 单独 Review 草案与实现追踪

从这一轮开始，每一层的详细设计优先单独出 review draft，再决定是否 merge 回最终文档。

当前已单独拿出的草案：

- 实现推进
  - [2026-03-29_ibase-implementation-plan.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ibase-implementation-plan.md)
- 实现缺口 / backlog
  - [2026-03-29_ibase-implementation-gap-backlog.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ibase-implementation-gap-backlog.md)
- `IB-UP`
  - [2026-03-28_ib-up-chunking-v1-review-draft.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-28_ib-up-chunking-v1-review-draft.md)
- `IB-QD`
  - [2026-03-28_ib-qd-projection-review-draft.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-28_ib-qd-projection-review-draft.md)
- `IB-GW`
  - [2026-03-28_ib-gw-ingest-retrieval-review-draft.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-28_ib-gw-ingest-retrieval-review-draft.md)
- `IB-JR`
  - [2026-03-29_ib-jr-sync-reconcile-review-draft.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ib-jr-sync-reconcile-review-draft.md)

原则：

- 大 tracking 文档只保留推进状态、模块缩写、顺序、指针
- 每一层的可争议细节单独成 review draft
- Claude review 通过后，再 merge 到最终文档

当前状态：

- `IB-UP` chunking 规则已通过专项 review
- 已并回正式文档：
  - [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
- `IB-QD` projection 规则已通过专项 review
- 已并回正式文档：
  - [technology-decision.md](/home/yh/.openclaw/workspace/projects/ibase/docs/technology-decision.md)
- `IB-GW` ingest / retrieval 规则已通过专项 review
- 已并回正式文档：
  - [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
  - [retrieval.md](/home/yh/.openclaw/workspace/projects/ibase/docs/retrieval.md)
  - [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)

## 6. 当前下一步

当前最直接的下一步只有一个：

1. 进入 `IB-JR` 详细设计
   - 冻结 worker 认领与并发控制
   - 冻结 `qdrant_sync_state` 状态推进与超时回收
   - 冻结补刷 / 重刷 / 重建 / re-embedding 主链
   - 冻结 PG truth 与 Qdrant projection 的对账规则

## 7. 避免重蹈覆辙

后续 `ibase` 设计与实现阶段，需要持续避免以下问题：

- 不要为某一个消费者单独定制资料主链
- 不要再把 rule-based summary 当正式事实入口
- 不要让多层 summary 链式失真
- 不要把“预览层”和“证据层”混为一谈
- 不要把尚未沉淀的中间信息误称为 knowledge
- 不要把底层能力继续塞回 `company-profile`

## 8. 本轮结论摘要

一句话总结：

- 资料底座应独立成 `systems/ibase`
- `ibase` 是 information base，不是 knowledge base
- summary 降级为预览层
- 真正的主链应是：原始资料 / 解析产物 -> chunk / relation / retrieval -> 上层应用 bundle -> 一次性 writer 合成
- `company-profile` 未来应只做公司卡应用层，不再承载通用资料底座能力
