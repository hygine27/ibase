# iBase Implementation Plan

日期：2026-03-29  
状态：进行中  
范围：`systems/ibase`  
目的：把已经冻结的设计按模块顺序落地为代码，并固定每个模块的实现、自检、review 节奏

当前设计与代码现状之间的缺口清单，统一见：

- [2026-03-29_ibase-implementation-gap-backlog.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ibase-implementation-gap-backlog.md)

## 1. 实施原则

实现阶段固定遵守以下原则：

- 只实现已经通过专项 review 的模块设计
- 不提前实现仍在 review 中的设计
- 每个模块都必须完整经过：
  - 实现
  - 自检
  - 用户 review
  - 通过后再进入下一个模块
- 不接受“先铺半成品目录，后面慢慢补”的做法
- 目录命名和部署边界必须先稳定，再持续复用

## 2. 代码组织

当前冻结的代码组织如下：

```text
systems/ibase/
├─ apps/
│  ├─ source/
│  └─ service/
├─ packages/
│  └─ ibase/
├─ tests/
├─ docs/
├─ sql/
├─ runtime/
└─ pyproject.toml
```

边界说明：

- `apps/`
  - 可运行入口
  - 按 source / service 两个运行面拆分
- `packages/ibase/`
  - 共享实现
  - 放 contract、domain、PG、QD、GW、JR、UP、MEM 模块
- `tests/`
  - 单元测试和集成测试
- `runtime/`
  - 运行时产物，不放正式源码

## 3. 实现顺序

按当前设计冻结程度，统一按以下顺序推进：

1. 模块 0：工程骨架与基础共享层
2. 模块 1：`IB-QD` projection helper
3. 模块 2：`IB-GW` ingest path
4. 模块 3：`IB-GW` retrieval path
5. 模块 4：`IB-UP` source-side push producer
6. 模块 5：`IB-JR` worker / reconcile / timeout reclaim
7. 模块 6：`IB-MEM` 接口接入
8. Consumers migration

说明：

- 模块 5 `IB-JR` 代码实现必须等当前 `IB-JR` 设计 review 通过后再开始
- 在此之前，`IB-GW / IB-QD / IB-UP` 优先落地

## 4. 模块计划

### 4.1 模块 0：工程骨架与基础共享层

目标：

- 建立正式 `apps/ + packages/ + tests + runtime` 骨架
- 建立基础共享模块
- 建立 source / service 两侧可运行入口

实现内容：

- `pyproject.toml`
- `packages/ibase/__init__.py`
- `packages/ibase/shared/`
  - `config.py`
  - `enums.py`
  - `logging.py`
  - `clock.py`
- `apps/source/ibase_upstream/`
- `apps/service/ibase_gateway/`
- `apps/service/ibase_job_runner/`
- `apps/service/ibase_reconcile/`
- 基础测试结构

完成标准：

- 包可以被 Python 正常导入
- 入口脚本可以启动最小配置流程
- 测试命令可以执行
- 没有目录语义冲突

### 4.2 模块 1：`IB-QD` projection helper

目标：

- 把 `projection_hash`、payload builder、sparse text projection 固定成一份共享实现

实现内容：

- `packages/ibase/qd/projection.py`
- `packages/ibase/qd/payloads.py`
- `packages/ibase/qd/sparse_text.py`
- `packages/ibase/qd/filters.py`

完成标准：

- 同一输入重复计算，结果稳定
- searchable payload / `chunk_version` / model id 变化会正确反映到 `projection_hash`
- 与正式设计文档完全对齐

### 4.3 模块 2：`IB-GW` ingest path

目标：

- 落地 ingest push contract 和 PG 写入主链

实现内容：

- `packages/ibase/contracts/ingest.py`
- `packages/ibase/gw/validators.py`
- `packages/ibase/pg/repositories/...`
- `packages/ibase/gw/ingest_service.py`
- `apps/service/ibase_gateway/` ingest 入口

完成标准：

- 固定写入顺序正确
- 幂等 upsert 正确
- `projection_hash` 初始化和 `qdrant_sync_state` 更新语义正确
- 事务失败不会 enqueue

### 4.4 模块 3：`IB-GW` retrieval path

目标：

- 落地 retrieval query / bundle / audit 主链

实现内容：

- `packages/ibase/contracts/retrieval.py`
- `packages/ibase/gw/retrieval_service.py`
- `packages/ibase/gw/audit.py`
- `apps/service/ibase_gateway/` retrieval 入口

完成标准：

- `Qdrant-first + PG authority backfill` 主链正确
- `is_active = true` 强制 filter 正确
- `retrieval_queries` / `retrieval_hits` audit 语义正确
- `coverage_summary` / `warnings` 生成规则正确

### 4.5 模块 4：`IB-UP` source-side push producer

目标：

- 把 source-side parse / extract / chunk / enrich 结果稳定产出为正式 push package

实现内容：

- `packages/ibase/up/push_package.py`
- `packages/ibase/up/normalize.py`
- `packages/ibase/up/chunking.py`
- `apps/source/ibase_upstream/`

完成标准：

- `chunk_id` 稳定
- push package 能被 `IB-GW` 正常 ingest
- 不输出权威 `citation_anchor`

### 4.6 模块 5：`IB-JR` worker / reconcile / timeout reclaim

前提：

- `IB-JR` 设计 review 通过

目标：

- 落地 claim、sync、timeout reclaim、reconcile、batch 主链

实现内容：

- `packages/ibase/jr/claim.py`
- `packages/ibase/jr/sync_service.py`
- `packages/ibase/jr/reclaimer.py`
- `packages/ibase/jr/reconcile.py`
- `packages/ibase/jr/audit.py`
- `apps/service/ibase_job_runner/`
- `apps/service/ibase_reconcile/`

完成标准：

- 并发 claim 正确
- timeout reclaim 正确
- `projection_hash_mismatch` 不会无限重试
- bounded reconciliation 范围正确

### 4.7 模块 6：`IB-MEM` 接口接入

目标：

- 接入 memory sidecar，但不改变 evidence 主链 authority

实现内容：

- `packages/ibase/mem/client.py`
- `packages/ibase/gw/mem_sidecar.py`

完成标准：

- 不改变 evidence 排序与 truth 边界

## 5. 每个模块的自检清单

每个模块完成后，固定执行以下自检：

1. 设计对齐检查
   - 对照已冻结文档逐条确认实现没有漂移
2. 代码结构检查
   - 没有跨层偷逻辑
   - 没有把共享逻辑写死在 app entry 中
3. 测试
   - 运行对应单测
   - 必要时补集成测试
4. 失败路径检查
   - 不只验证 happy path
5. 命名与目录检查
   - 不新增垃圾桶模块

## 6. 用户 Review 输出格式

每个模块提交给用户 review 时，固定输出：

- 改了什么
- 对应哪些冻结设计
- 自检跑了什么
- 还没覆盖什么
- 建议重点 review 哪几处

## 7. 当前执行点

当前正式进入：

- 模块 0：工程骨架与基础共享层

模块 0 完成并通过用户 review 后，再进入模块 1。
