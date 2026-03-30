# IB-JR Sync And Reconcile Review Draft

日期：2026-03-29  
状态：待 review  
模块：`IB-JR`  
目的：冻结 `IB-JR` 作为 `iBase` 异步 projection worker 的认领模型、状态推进、超时回收、补刷 / 重刷 / 重建主链，以及与 `IB-PG` / `IB-QD` / `IB-GW` 的边界

## 1. 文档定位

这份文档只回答：

- `IB-JR` 到底负责什么，不负责什么
- `qdrant_sync_state` 应如何被认领、推进、回收
- worker 成功 / 失败时必须更新哪些字段
- 什么叫补刷、重刷、重建、re-embedding
- `IB-JR` 如何做 PG truth 与 Qdrant projection 的对账

这份文档不回答：

- PostgreSQL 表结构本身
- `IB-GW` 的 ingest contract
- `IB-QD` 的 payload / vectors 具体字段设计
- 上游如何 parse / chunk / enrich

一句话：

- `IB-JR` 是 projection execution 层
- 负责“认领、生成、写投影、回写状态、定期对账”
- 不负责“定义 truth”或“在线直接接收上游 push”

## 2. 角色边界

### 2.1 `IB-JR` 负责什么

- 读取 `qdrant_sync_state`
- 认领待处理 `chunk_id`
- 从 `IB-PG` 读取权威 `chunk` 与相关聚合输入
- 生成稳定 payload / sparse projection / dense vector
- 写入 `IB-QD`
- 回写 `qdrant_sync_state`
- 执行超时回收
- 执行定期 reconciliation sweep
- 执行批量 re-embedding / rebuild 任务

### 2.2 `IB-JR` 不负责什么

- 不接收 raw source
- 不定义 `chunk` 真相
- 不改写 `chunks` 主事实字段
- 不直接对外提供 retrieval API
- 不让 `Qdrant` 反向覆盖 `IB-PG`

### 2.3 与其他层的边界

- `IB-GW`
  - 只负责初始化或更新 `qdrant_sync_state`
  - 事务提交成功后再 enqueue
- `IB-PG`
  - 是唯一 truth layer
- `IB-QD`
  - 是 retrieval projection
- `IB-UP`
  - 不直接写 `Qdrant`
- `IB-MEM`
  - 独立 memory service，不走 `IB-JR` 的 evidence projection 主链

## 3. 冻结结论先行

`IB-JR` 当前冻结为四类后台主链：

1. sync pending / failed / stale
2. reclaim timed-out syncing
3. reconcile PG truth vs Qdrant projection
4. batch re-embedding / rebuild

并固定三条原则：

- 认领权必须来自 `IB-PG.qdrant_sync_state.lock_version`
- 投影内容必须完全从权威 PG 输入重算
- 状态推进必须先写 `IB-QD`，再回写 `IB-PG`

也就是说：

- 不允许 `IB-JR` 只靠 Celery 去重保证并发安全
- 不允许 `IB-JR` 信任历史 payload 做增量拼补
- 不允许 `IB-JR` 先把 PG 状态写成 `synced` 再去写 `Qdrant`

## 4. 输入与触发源

### 4.1 正式输入对象

`IB-JR` 的正式工作对象不是 broker message 本身，而是：

- `qdrant_sync_state` 行
- 与其对应的权威 `chunk`

broker message 只负责传递“去处理哪个 `chunk_id`”。

### 4.2 触发源

当前冻结的触发源只有四类：

- `IB-GW` 提交成功后的单条 enqueue
- 定期 worker sweep
  - 扫描 `pending` / `failed` / `stale`
- timeout reclaimer
  - 扫描超时 `syncing`
- batch operator task
  - re-embedding
  - rebuild

### 4.3 `enqueued` 的冻结语义

`qdrant_sync_state.sync_status` 枚举里保留 `enqueued`，但当前冻结规则如下：

- 正常主链不要求 `IB-GW` 或 `IB-JR` 必须经过 `enqueued`
- `pending -> syncing -> synced/failed` 就足以表达正确状态
- `enqueued` 只保留给显式 dispatcher / sweeper 场景
  - 即某个后台调度器已经把任务放入 broker
  - 但 worker 尚未认领
- 如果当前实现没有独立 dispatcher：
  - 可以完全不使用 `enqueued`

这样做的目的很直接：

- 不让 schema 里“存在一个状态”就逼实现必须走它
- 也不让不同工程师各自发明 `enqueued` 的进入时机

补充操作字段语义：

- `last_enqueued_at`
  - 只在“确实把任务发布到 broker”时更新
  - 正常 correctness 不依赖它
  - 它是运维观测字段，不是认领依据

## 5. Worker 认领模型

### 5.1 可认领集合

`IB-JR` 可认领的正式集合固定为：

- `sync_status = 'pending'`
- `sync_status = 'stale'`
- `sync_status = 'failed'`
  - 且 `last_error_code <> 'projection_hash_mismatch'`

不允许直接认领：

- `synced`
- `syncing`

`enqueued` 只有在当前部署显式使用 dispatcher 时才允许被 worker 消费；否则默认不进入主链。

补充冻结边界：

- `projection_hash_mismatch` 属于终止型失败，不进入自动重试集合
- 它表达的是：
  - `IB-GW` 与 `IB-JR` 的 projection recipe 漂移
  - 或 batch rebuild / deploy 过程中的版本不一致
- 这类问题必须触发人工介入或重新部署后显式重置状态

### 5.2 单条认领语义

认领必须使用单条乐观锁更新：

```sql
update qdrant_sync_state
set
  sync_status = 'syncing',
  lock_version = lock_version + 1,
  syncing_started_at = now(),
  last_attempted_at = now(),
  updated_ts = now()
where
  chunk_id = $1
  and lock_version = $2
  and (
    sync_status in ('pending', 'stale')
    or (
      sync_status = 'failed'
      and last_error_code <> 'projection_hash_mismatch'
    )
  );
```

冻结规则：

- 若更新行数为 `1`
  - 说明认领成功
- 若更新行数为 `0`
  - 说明该行已被其他 worker 抢占，当前 worker 直接跳过

### 5.3 为什么不能只依赖 Celery

- broker 只能保证“消息投递”，不能表达 PG truth 当前状态
- 同一 `chunk_id` 可能被 replay、重试、补刷同时命中
- 没有 `lock_version`，就无法证明“我拿到的仍然是最新处理权”

## 6. Projection Build 输入边界

### 6.1 必须读取的权威输入

`IB-JR` 生成 projection 时，至少必须读取：

- `chunks`
  - 权威正文与结构列
- `documents`
  - `source_family` 等冗余不足时的补充字段
- `entity_relations`
  - 只取 chunk-level relations
- `entities`
  - 用于生成 `canonical_symbols` / `concept_ids` / `industry_ids`
- `qdrant_sync_state`
  - 当前目标 `projection_hash`

### 6.2 生成规则必须完全继承已冻结约束

- payload 最小字段集合
  - 以 `IB-QD` 正式文档为准
- `entity_ids` / `canonical_symbols` / `concept_ids` / `industry_ids`
  - 聚合口径以 `IB-QD` 正式文档为准
- `sparse_text_projection`
  - 拼接规则以 `IB-QD` 正式文档为准
- `is_active = true`
  - 是在线查询的强制过滤条件
  - 但 `IB-JR` 必须写出真实的当前 `is_active` payload 值，而不是硬编码为 true

### 6.3 collection / point identity 冻结规则

当前 evidence projection 固定为：

- `collection_name = 'ibase_evidence_chunks'`
- `point_id = chunk_id`

`IB-JR` 不允许自行派生第二套 point identity。

reconciliation 补建 `qdrant_sync_state` 行时，也必须沿用这套固定值。

### 6.4 `projection_hash` 校验规则

`IB-JR` 在正式写 `Qdrant` 之前，必须使用与 `IB-GW` 相同的 deterministic helper：

- 基于当前权威输入重算目标 `projection_hash`
- 并与 `qdrant_sync_state.projection_hash` 做一致性校验

冻结规则：

- 若两者一致：
  - 允许继续写 projection
- 若两者不一致：
  - 当前 attempt 按失败处理
  - `sync_status = 'failed'`
  - `last_error_code = 'projection_hash_mismatch'`
  - 不进入自动重试集合
  - 必须触发运维告警

恢复路径固定为二选一：

1. 部署修正后，由 operator 或 batch rebuild 显式重算并改写目标 `projection_hash`
2. 人工确认后把该行重新置回：
   - `pending`
   - 或 `stale`

这样做的目的：

- 防止 `IB-GW` 与 `IB-JR` 的 projection recipe 漂移
- 防止 batch rebuild 刚更新 state，但 worker 仍按旧逻辑写 projection
- 防止 `failed -> retry -> failed` 的无限重试风暴

### 6.5 不允许的捷径

- 不从旧 Qdrant payload 反读并 patch 新 payload
- 不只因为 `chunk.text` 没变就跳过 entity payload 重算
- 不在 worker 内私自改写 `projection_hash` 计算口径

## 7. 成功 / 失败回写语义

### 7.1 成功时必须回写什么

当 `IB-QD` upsert 成功后，`IB-JR` 必须回写：

- `sync_status = 'synced'`
- `synced_projection_hash = projection_hash`
- `synced_chunk_version = chunks.chunk_version`
- `synced_dense_model = 当前 dense model 标识`
- `synced_sparse_model = 当前 sparse model 标识`
- `last_synced_at = now()`
- `syncing_started_at = null`
- `last_error_code = null`
- `last_error_message = null`
- `updated_ts = now()`

并且必须：

- `retry_count = 0`

这里的 `retry_count` 语义固定为：

- 当前连续失败次数

不表示：

- 历史总尝试次数

原因如下：

- 连续失败次数才适合驱动自动重试阈值、退避和告警
- 历史 attempt 明细由 `pipeline_runs` 保存
- 一条最终已经成功同步的记录，不应长期背着旧失败次数影响后续重试判断

### 7.2 失败时必须回写什么

当 projection 生成或 Qdrant 写入失败时，`IB-JR` 必须回写：

- `sync_status = 'failed'`
- `retry_count = retry_count + 1`
- `syncing_started_at = null`
- `last_error_code`
- `last_error_message`
- `updated_ts = now()`

冻结边界：

- 失败时不更新：
  - `synced_projection_hash`
  - `synced_chunk_version`
  - `synced_dense_model`
  - `synced_sparse_model`
- 因为这些字段表达的是“上一次成功同步的版本”，不能被失败尝试污染

### 7.3 为什么必须先写 Qdrant 再回写 PG

如果先把 PG 写成 `synced`，再去写 `Qdrant`：

- 一旦中途失败
- PG 会静默声称“已经同步成功”
- reconciliation 会更难判断到底是数据缺失还是状态脏写

因此顺序固定为：

1. 认领
2. 生成 projection
3. 写 `IB-QD`
4. 回写 `IB-PG.qdrant_sync_state`

## 8. Timeout 回收

### 8.1 `syncing` 不是终态

当前冻结规则：

- `syncing` 只表示“某个 worker 当前持有处理权”
- 不是成功态，也不是可长期停留状态

### 8.2 超时判定

定期回收任务必须扫描：

- `sync_status = 'syncing'`
- 且 `syncing_started_at < now() - interval '10 minutes'`

满足条件时，强制回写：

- `sync_status = 'failed'`
- `syncing_started_at = null`
- `last_error_code = 'sync_timeout'`
- `last_error_message`
  - 记录超时回收说明
- `updated_ts = now()`

### 8.3 为什么超时后回到 `failed`

- 它表达的是“一次尝试已失败，但对象仍可重试”
- 回到 `pending` 会丢失失败语义
- 回到 `stale` 会误导成“只是版本过期”

## 9. Reconciliation Sweep

### 9.1 reconciliation 的目标

`IB-JR` 的定期 sweep 不只是补任务，而是维持以下一致性：

- PG 中有 truth
- Qdrant 中有与之匹配的 projection
- `qdrant_sync_state` 正确表达两者关系

### 9.2 当前冻结的最小对账规则

对每个正式 `chunk_id`，至少检查：

1. `qdrant_sync_state` 行是否存在
   - 这一项也不允许在高频 sweep 中对全量 `chunks` 做无界扫描
2. `projection_hash` 与 `synced_projection_hash` 是否一致
3. `chunks.chunk_version` 与 `synced_chunk_version` 是否一致
4. `Qdrant` 中对应 `point_id = chunk_id` 是否存在
   - 但这一项不允许在高频 sweep 中对全量 `synced` 行逐条检查

### 9.3 第一阶段 point existence 检查范围

第一阶段冻结为两层：

- 高频 reconciliation sweep
  - 只做 PG 侧一致性检查
  - 即第 1 / 2 / 3 条
  - 但范围固定为：
    - `chunks.updated_ts >= now() - interval '1 hour'`
    - 或 `qdrant_sync_state.updated_ts >= now() - interval '1 hour'`
- 有界 point existence 检查
  - 只检查以下集合：
    - `sync_status = 'synced'`
    - 且 `last_synced_at >= now() - interval '24 hours'`
  - 外加人工触发的 manual full audit batch

原因很直接：

- “缺失 `qdrant_sync_state` 行”检查需要以 `chunks` 为基准做 PG 侧补洞
- 它不能在高频任务里对全量 active corpus 无界扫描
- `point_id` 存在性检查需要访问 `Qdrant`
- 不能把它设计成“对全量已同步 corpus 高频逐条探测”
- 第一阶段应优先覆盖最近变更和人工排障场景

若 `Qdrant` 当前不可用：

- 本轮 point existence 子阶段直接跳过
- 不批量改写 PG 中的 `synced` 状态
- 由 reconcile service log / metric 记录一次 point-check skipped 事件

补充冻结边界：

- `pipeline_runs` 当前只审计 per-chunk projection attempt
  - 即 `sync_qdrant`
  - `reembed`
  - `rebuild`
- reconciliation 高频 sweep 是 batch housekeeping
  - 第一阶段不为整轮 sweep 额外写一条 `pipeline_runs`
  - 否则会引入一类尚未进入 schema 冻结范围的 batch-stage 审计

### 9.4 对账动作

当前冻结规则：

- 若 `qdrant_sync_state` 行缺失：
  - 由 reconciliation job 补建一行
  - `collection_name = 'ibase_evidence_chunks'`
  - `sync_status = 'pending'`
  - `point_id = chunk_id`
  - `projection_hash` 由当前规则重算
- 若 `projection_hash != synced_projection_hash`
  - 置为 `stale`
- 若 `chunks.chunk_version != synced_chunk_version`
  - 置为 `stale`
- 若 PG 认为 `sync_status = 'synced'`
  - 但 `Qdrant` point 缺失：
    - 置为 `failed`
    - `last_error_code = 'projection_missing'`
- 若当前行 `sync_status = 'syncing'`
  - 高频 reconciliation 不改写它
  - 交由当前 worker 主链或 timeout reclaimer 处理

原因如下：

- hash / version 不一致表达的是“过期”
- point 缺失表达的是“投影实际不存在”
- 这两类问题不能混用同一状态
- `syncing` 表达的是“当前仍有合法 owner”
  - reconciliation 不应抢占或取消 in-flight attempt

### 9.5 reconciliation 不做什么

- 不直接改写 `chunks`
- 不把 Qdrant payload 当 truth 回填 PG
- 不试图在 sweep 中推断业务级 relation 真相

## 10. 补刷 / 重刷 / 重建 / Re-embedding

### 10.1 四类动作的正式定义

- 补刷
  - 某条记录未成功同步
  - 再次尝试把当前 truth 刷到 `Qdrant`
- 重刷
  - truth 未变，但 projection 丢失或需要重新写入
- re-embedding
  - dense / sparse 模型标识变化
  - 需要重算 vector projection
- rebuild
  - projection recipe 或 payload 规则变化
  - 需要系统性重算 projection

### 10.2 统一入口规则

这四类动作最终都必须收敛为同一套 `qdrant_sync_state` 主链：

- 先重算当前目标 `projection_hash`
- 再把状态显式置为：
  - `pending`
  - 或 `stale`
- 再由 `IB-JR` 正常认领执行

不允许单独长出一套“绕过 `qdrant_sync_state` 直接写 Qdrant”的后门流程。

### 10.3 re-embedding 的冻结语义

当当前激活的 dense / sparse model 标识变化时：

- 受影响 `chunk` 的 `projection_hash` 必然变化
- `IB-GW` 或 batch operator 将对应行置为 `stale`
- `IB-JR` 按普通 stale 主链处理

### 10.4 rebuild 的冻结语义

当 payload schema、聚合规则、sparse projection recipe 发生正式变更时：

- 批量任务逐条重算目标 `projection_hash`
- 发现 hash 变化的行：
  - 若已同步成功过，置为 `stale`
  - 否则置为 `pending`
- 再由 `IB-JR` 按普通主链执行

## 11. `pipeline_runs` 审计边界

### 11.1 为什么 `IB-JR` 还要写运行审计

`qdrant_sync_state` 只表达对象状态，不表达每次执行尝试的审计明细。

因此 `IB-JR` 还应写：

- `pipeline_runs`

### 11.2 当前冻结的最小审计要求

每次正式 worker attempt 至少应写一条 run：

- `stage`
  - `sync_qdrant`
  - `reembed`
  - `rebuild`
- `chunk_id`
- `trigger_source`
  - `gateway_enqueue`
  - `retry_sweep`
  - `timeout_reclaimer`
  - `manual_batch`
- `status`
  - `queued` / `running` / `succeeded` / `failed`
- `input_version`
  - 当前 `projection_hash`
- `output_version`
  - 成功时写 `synced_projection_hash`
- `error_code`
- `error_message`

### 11.3 写入时机

`pipeline_runs` 的写入时机固定为：

1. worker 认领成功后
   - 立即插入一条 `pipeline_runs`
   - `status = 'running'`
   - `started_at = now()`
2. attempt 成功后
   - 更新同一条 run
   - `status = 'succeeded'`
   - `finished_at = now()`
3. attempt 失败后
   - 更新同一条 run
   - `status = 'failed'`
   - `finished_at = now()`

补充冻结边界：

- 不采用“只在完成后补写一条终态 run”的模式
- 因为 worker 中途崩溃时，必须能看到它确实启动过一次 attempt
- timeout reclaimer 在回收卡死 `syncing` 记录时：
  - 也必须把仍处于 `running` 的对应 run 关闭为 `failed`
  - `error_code = 'sync_timeout'`

### 11.4 timeout reclaimer 如何定位对应 run

当前冻结方案不新增 `qdrant_sync_state.current_run_id`。

定位规则固定为：

- 以 `chunk_id = $1`
- `stage = 'sync_qdrant'`
- `status = 'running'`
- 按 `started_at desc`
- 取最新一条 running run 作为当前 attempt 对应 run

这样做成立的前提是：

- `IB-JR` 的处理权由 `qdrant_sync_state.lock_version` 单独认领
- 同一时刻同一 `chunk_id` 只能有一个合法的 `syncing` owner
- 因此 timeout reclaimer 关闭“最新 running run”不会与正常主链冲突

若未找到 running run：

- 仍然回收 `qdrant_sync_state`
- 但额外写一条 `pipeline_runs`
  - `stage = 'sync_qdrant'`
  - `trigger_source = 'timeout_reclaimer'`
  - `status = 'failed'`
  - `error_code = 'sync_timeout_run_missing'`

这样做的目的：

- 不为了这个定位问题反向扩大 schema
- 同时避免 timeout 回收时悄悄丢失 attempt 审计

冻结边界：

- `pipeline_runs` 是 attempt 审计
- `qdrant_sync_state` 是对象当前状态
- 两者不能互相替代

## 12. 第一阶段不做什么

当前冻结明确不做：

- 不让 `IB-JR` 物理删除正式 `chunk`
- 不让 `IB-JR` 直接改写 `chunks` truth
- 不让 `IB-JR` 维护另一套独立于 `qdrant_sync_state` 的任务状态表
- 不让 `IB-JR` 依赖 Qdrant 回读来决定 PG truth

## 13. Review 重点

这份设计提交 review 时，建议重点审以下问题：

1. `enqueued` 状态是否已经被收敛到不再制造实现分叉
2. 成功 / 失败回写字段是否足够完整
3. timeout reclaimer 是否会与普通 worker 主链冲突
4. reconciliation 对 hash mismatch 与 point missing 的区分是否足够清楚
5. 补刷 / 重刷 / re-embedding / rebuild 是否已经收敛到同一条状态主链
