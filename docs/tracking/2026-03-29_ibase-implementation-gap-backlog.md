# iBase Implementation Gap Backlog

日期：2026-03-29  
状态：进行中  
范围：`systems/ibase`  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [technology-decision.md](/home/yh/.openclaw/workspace/projects/ibase/docs/technology-decision.md)
- [2026-03-29_ibase-implementation-plan.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ibase-implementation-plan.md)

目标：把当前冻结设计与当前代码现状之间的差距整理成按模块推进的实现 backlog，避免实现阶段重新回到“边写边重新设计”。

## 1. 文档定位

这份文档不重复各模块设计细节，只回答三件事：

- 当前代码已经落到了哪里
- 还缺哪些正式实现
- 下一轮应按什么顺序补齐

## 2. 当前代码基线

当前已落地的内容，已经从模块 0 骨架推进到了“写链 core + 远程 service adapter 首版”：

- 工程骨架、打包与测试入口
  - [pyproject.toml](/home/yh/.openclaw/workspace/projects/ibase/pyproject.toml)
- 共享基础模块
  - [packages/ibase/shared/config.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/shared/config.py)
  - [packages/ibase/shared/enums.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/shared/enums.py)
  - [packages/ibase/shared/logging.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/shared/logging.py)
  - [packages/ibase/shared/clock.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/shared/clock.py)
- 四个最小启动入口
  - [apps/source/ibase_upstream/main.py](/home/yh/.openclaw/workspace/projects/ibase/apps/source/ibase_upstream/main.py)
  - [apps/service/ibase_gateway/main.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/main.py)
  - [apps/service/ibase_job_runner/main.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_job_runner/main.py)
  - [apps/service/ibase_reconcile/main.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_reconcile/main.py)
- 少量共享领域对象
  - [packages/ibase/domain/sync_state.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/domain/sync_state.py)
- 第一批写链正式实现
  - [packages/ibase/contracts/ingest.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/contracts/ingest.py)
  - [packages/ibase/qd/projection.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/qd/projection.py)
  - [packages/ibase/qd/payloads.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/qd/payloads.py)
  - [packages/ibase/qd/sparse_text.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/qd/sparse_text.py)
  - [packages/ibase/qd/filters.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/qd/filters.py)
  - [packages/ibase/gw/validators.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/gw/validators.py)
  - [packages/ibase/gw/ingest_service.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/gw/ingest_service.py)
  - [packages/ibase/gw/transport.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/gw/transport.py)
  - [packages/ibase/pg/repositories.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/pg/repositories.py)
  - [packages/ibase/pg/unit_of_work.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/pg/unit_of_work.py)
  - [apps/service/ibase_gateway/runtime.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/runtime.py)
- 第一批远程 service adapter
  - [packages/ibase/pg/psycopg_ingest.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/pg/psycopg_ingest.py)
  - [apps/service/ibase_gateway/bootstrap.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/bootstrap.py)
  - [apps/service/ibase_gateway/http_api.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/http_api.py)
  - [apps/service/ibase_gateway/pydantic_payloads.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/pydantic_payloads.py)
  - [apps/service/ibase_gateway/celery_queue.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_gateway/celery_queue.py)
- 第一批 `IB-JR` broker / worker 壳
  - [packages/ibase/jr/task_message.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/jr/task_message.py)
  - [packages/ibase/jr/claim.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/jr/claim.py)
  - [packages/ibase/jr/repositories.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/jr/repositories.py)
  - [packages/ibase/jr/sync_service.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/jr/sync_service.py)
  - [apps/service/ibase_job_runner/celery_app.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_job_runner/celery_app.py)
  - [apps/service/ibase_job_runner/runtime.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_job_runner/runtime.py)
  - [apps/service/ibase_job_runner/bootstrap.py](/home/yh/.openclaw/workspace/projects/ibase/apps/service/ibase_job_runner/bootstrap.py)
- 第一批真实 `IB-QD` 写入 adapter
  - [packages/ibase/qd/writer.py](/home/yh/.openclaw/workspace/projects/ibase/packages/ibase/qd/writer.py)
- PostgreSQL v1 DDL
  - [sql/001_ib_pg_v1_schema.sql](/home/yh/.openclaw/workspace/projects/ibase/sql/001_ib_pg_v1_schema.sql)
- 骨架期与写链 adapter 单测
  - [tests/unit/test_shared_config.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_shared_config.py)
  - [tests/unit/test_sync_state_domain.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_sync_state_domain.py)
  - [tests/unit/test_app_entrypoints.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_app_entrypoints.py)
  - [tests/unit/test_qd_projection.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_qd_projection.py)
  - [tests/unit/test_gw_validators.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gw_validators.py)
  - [tests/unit/test_gw_ingest_service.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gw_ingest_service.py)
  - [tests/unit/test_gw_transport.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gw_transport.py)
  - [tests/unit/test_gateway_runtime.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gateway_runtime.py)
  - [tests/unit/test_pg_psycopg_ingest.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_pg_psycopg_ingest.py)
  - [tests/unit/test_gateway_celery_queue.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gateway_celery_queue.py)
  - [tests/unit/test_gateway_pydantic_payloads.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gateway_pydantic_payloads.py)
  - [tests/unit/test_gateway_http_api.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gateway_http_api.py)
  - [tests/unit/test_gateway_bootstrap.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_gateway_bootstrap.py)
  - [tests/unit/test_jr_claim.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_jr_claim.py)
  - [tests/unit/test_jr_task_message.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_jr_task_message.py)
  - [tests/unit/test_jr_sync_service.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_jr_sync_service.py)
  - [tests/unit/test_jr_reclaimer.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_jr_reclaimer.py)
  - [tests/unit/test_jr_reconcile.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_jr_reconcile.py)
  - [tests/unit/test_job_runner_celery_app.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_job_runner_celery_app.py)
  - [tests/unit/test_job_runner_runtime.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_job_runner_runtime.py)
  - [tests/unit/test_job_runner_bootstrap.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_job_runner_bootstrap.py)
  - [tests/unit/test_reconcile_runtime.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_reconcile_runtime.py)
  - [tests/unit/test_reconcile_bootstrap.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_reconcile_bootstrap.py)
  - [tests/unit/test_qd_writer.py](/home/yh/.openclaw/workspace/projects/ibase/tests/unit/test_qd_writer.py)

当前尚未落地的正式能力：

- `IB-GW` 已有真实 `FastAPI` / `pydantic` / `psycopg` / `Celery` 适配层，且已按冻结边界把 broker payload 收窄到只传 `chunk_id`
- `IB-JR` 已有 task message contract、claim 状态机、sync service core、runtime split、Celery app / task registration 壳、remote bootstrap
- `IB-JR` 已补上 `pipeline_runs` attempt 审计、timeout reclaim、reconcile sweep、projection target refresh 与对应 runtime wiring
- 写链已经有 contract / projection / validator / ingest service / transport / runtime split，并已接上真实 PostgreSQL repository、显式 unit-of-work、HTTP 薄壳与 Celery enqueue adapter
- `IB-QD` 已有真实 `qdrant-client` 写入 adapter，且 worker 已能在远程 service wiring 中显式注入 dense / sparse embedder
- `IB-UP` 已有 markdown 正式 producer、manifest 落盘、稳定 `chunk_id`、source-side push runtime 与端到端单测
- `retrieval` 主链与 `IB-MEM` sidecar 仍未正式实现
- [pyproject.toml](/home/yh/.openclaw/workspace/projects/ibase/pyproject.toml) 已新增 `service` extra，但 base dependencies 仍保持为空，避免把远程 service 依赖强绑到 source-side / 本地文档处理环境

## 2.1 写入侧交付状态

从“资料入库 -> truth 持久化 -> 异步投影 -> Qdrant upsert”这条写链看，当前已经完成的不是 prototype 骨架，而是以下正式主路径能力：

- [x] gateway truth-first ingest
  - `document / artifact / artifact_extraction / chunk / entity / entity_relation / qdrant_sync_state` 已按冻结 contract 和 PG schema 写入
- [x] 显式事务边界
  - `IB-GW` 只有在 PG commit 成功后才 enqueue
- [x] 固定 broker contract
  - gateway -> worker 当前只传 `chunk_id`
- [x] worker claim / compare-and-swap 主链
  - `IB-JR` 已按 `qdrant_sync_state.lock_version` 认领和回写
- [x] worker truth reload + deterministic projection rebuild
  - worker 不信任 broker projection，统一从 PG truth 重建 projection
- [x] 真实 `Qdrant` 写入 adapter
  - 已有 collection bootstrap 和 named dense / sparse vector upsert
- [x] 远程 service split
  - gateway / job-runner 都已拆成 bootstrap、runtime、transport / HTTP / Celery adapter

如果按“完整交付”口径评估，写链仍然**没有完成交付**。当前还缺的是交付必需项，不是锦上添花：

- [x] `pipeline_runs` attempt 审计
  - worker 每次 sync / rebuild refresh 都已有正式 attempt 审计闭环
- [x] timeout reclaim
  - 卡死 `syncing` 已可自动回收并关闭对应 running run
- [x] reconcile / rebuild
  - PG truth 和 Qdrant projection 偏差已有正式修复主链
- [~] source-side `IB-UP`
  - markdown 主链已经可稳定产出正式 push package
  - 仍缺更多 source family 覆盖、sample 回归与必要的 source-side 观测/重试能力
- [ ] 真实服务集成测试
  - 需要覆盖 PG + Redis/Celery + Qdrant 的联调语义，而不只是 unit test
- [~] 服务端发版与运维基座
  - 已补 schema bootstrap、gateway / worker / reconcile / source 启动命令
  - 已补稳定 smoke 命令：`scripts/run_service_smoke.py`
  - 仍缺更接近生产的部署收口
- [~] ingest API 的外围运维边界
  - API key auth 与 batch ingest 已落地
  - 仍缺更接近生产面的限流、外层鉴权收口与真实联调验证

因此，当前更准确的判断是：

- evidence 写链核心主路径：已基本打通
- 写链完整交付：尚未完成
- 当前最关键剩余项：`integration/deploy 收口 -> retrieval 主链 -> source-side 扩面`

## 3. 差距总览

| 模块 | 设计状态 | 当前代码现状 | 关键缺口 | 建议顺序 |
| --- | --- | --- | --- | --- |
| 模块 0：骨架与共享层 | 已冻结并已实现骨架 | 已有 `shared/`、入口脚本、骨架测试与 service extra 配置 | 仅缺更强集成测试基座与发版脚本 | 已完成，维持稳定 |
| 模块 1：`IB-QD` | 设计已通过专项 review | 已有 deterministic projection helper、真实 Qdrant writer 与单测 | 缺 collection schema check 与集成测试 | 持续推进 |
| 模块 2：`IB-GW` ingest | 设计已通过专项 review | 已有 contract、validator、ingest service、transport、runtime split、真实 PG/Celery/FastAPI adapter、API key auth、batch push、正式 serve 入口 | 仍缺服务端集成测试 | 当前主线 |
| 模块 3：`IB-GW` retrieval | 设计已通过专项 review | 无 retrieval service | query contract、Qdrant-first 查询、PG authority backfill、bundle、audit | 模块 2 后 |
| 模块 4：`IB-UP` | chunking 规则已冻结 | 已有 markdown normalize / manifest / chunking / push package / source runtime | 仍缺多 source family 扩面、sample regression、source-side 观测与重试收口 | 模块 3 后 |
| 模块 5：`IB-JR` | 高层职责已冻结，tracking draft 已接近冻结 | 已有 broker task message、claim 状态机、sync service core、pipeline audit、reclaim、reconcile、rebuild、真实 Qdrant writer、runtime split、Celery app / task registration 壳 | 正式文档合并、集成测试 | 可进入正式文档合并 |
| 模块 6：`IB-MEM` | 仅高层边界明确 | `packages/ibase/mem/` 为空 | Mem0 client、gateway sidecar、降级语义 | evidence 主链稳定后 |

## 4. 实现 Backlog

### 4.1 跨模块基础项

- [x] 按 ADR 补齐 runtime dependencies：
  - `FastAPI`
  - `pydantic v2`
  - PostgreSQL client / transaction library
  - `qdrant-client`
  - `Celery` / Redis client
  - `uvicorn`
  - source-side HTTP client
- [x] 把当前最小 `main.py` bootstrap 扩展为真实运行入口：
  - source-side push producer 进程
  - gateway API 进程
  - job runner worker 进程
  - reconcile batch 进程
- [ ] 建立集成测试基座：
  - 已有 env-gated live harness：
    `tests/integration/test_live_write_flow.py`
  - 当前覆盖：真实 PG + Redis broker + Qdrant + 进程内 HTTP/worker/reconcile runtime
  - 当前已覆盖：ingest/sync、reconcile point audit、timeout reclaim
  - 仍缺：更完整的 fixture 抽象
- [x] 为当前 DDL 补可重复执行的本地 bootstrap 流程，避免 schema 存在但代码侧没有初始化入口
  - 已新增 `packages/ibase/pg/schema.py`
  - 空库 apply、已完整初始化 no-op、部分残留 hard fail

### 4.2 模块 1：`IB-QD` projection helper

- [x] 新增 `packages/ibase/qd/projection.py`
  - 计算稳定 `projection_hash`
  - 明确哪些字段变化会触发 projection 失效
- [x] 新增 `packages/ibase/qd/payloads.py`
  - 从权威 `chunk` 记录构造 searchable payload
  - 固定 evidence payload 与 memory payload 的隔离边界
- [x] 新增 `packages/ibase/qd/sparse_text.py`
  - 固定 sparse retrieval 可见文本的拼装规则
- [x] 新增 `packages/ibase/qd/filters.py`
  - 固定默认在线 filter，尤其是 `is_active = true`
- [x] 补齐单测
  - hash 稳定性
  - payload 字段完整性
  - filter 默认语义
- [x] 接入真实 Qdrant client 与 point upsert 适配层
- [~] 补 collection bootstrap / schema check 逻辑
  - 已有缺失 collection 自动创建
  - 仍缺现存 collection schema 校验与 drift fail-fast

### 4.3 模块 2：`IB-GW` ingest path

- [x] 新增 `packages/ibase/contracts/ingest.py`
  - 用正式 contract 表达上游 push package
- [x] 新增 `packages/ibase/gw/validators.py`
  - 做 application-layer 一致性检查
  - 覆盖 `artifact_id` / `extraction_id` / `chunk_id` 跨对象引用关系
- [~] 新增 `packages/ibase/pg/repositories/...`
  - `documents`
  - `artifacts`
  - `artifact_extractions`
  - `chunks`
  - `entity_relations`
  - `qdrant_sync_state`
  - `pipeline_runs`
- [x] 新增 `packages/ibase/pg/psycopg_ingest.py`
  - 对接冻结 PG schema 的真实 repository
  - 提供远程部署可用的 `psycopg` unit-of-work factory
- [x] 新增显式 transaction / unit-of-work 边界
  - `packages/ibase/pg/unit_of_work.py`
  - `IB-GW` 只在 commit 成功后 enqueue
- [x] 新增 `packages/ibase/gw/ingest_service.py`
  - 固定 PG 事务写入顺序
  - gateway 侧重生成权威 `citation_anchor`
  - 计算并初始化 `projection_hash`
  - 保证事务失败时不会 enqueue
- [~] 扩展 `apps/service/ibase_gateway/`
  - 已有 runtime split、payload handler、`FastAPI` 薄壳、`pydantic` payload guard、`Celery` queue wiring、remote bootstrap
  - 已提供正式 ingest API 入口、ASGI `create_app()` 与 `serve` 命令
  - 已补 API key auth 与 batch push 边界
- [x] 补齐 ingest path 单测
  - 幂等 upsert
  - after-commit enqueue
  - failure rollback
- [x] 补 transport / runtime adapter 单测
- [x] 接入真实 PostgreSQL repository 与显式事务边界
- [x] 接入真实 Redis / Celery enqueue
- [x] 接入正式 HTTP framework 薄壳
- [x] 固定 gateway -> worker 的 broker contract
  - 当前只传 `chunk_id`
  - `projection_hash` / `collection_name` / `point_id` 必须由 `IB-JR` 从 PG truth 重取 / 重算
- [ ] 补服务端集成测试

### 4.4 模块 3：`IB-GW` retrieval path

- [ ] 新增 `packages/ibase/contracts/retrieval.py`
  - 定义 `retrieval_query`
  - 定义 `retrieval_bundle`
  - 定义 `retrieval_hit`
- [ ] 新增 `packages/ibase/gw/retrieval_service.py`
  - 执行 `Qdrant-first + PG authority backfill`
  - 合并候选、去重、重排、bundle assembly
- [ ] 新增 `packages/ibase/gw/audit.py`
  - 写入 `retrieval_queries`
  - 写入 `retrieval_hits`
- [ ] 扩展 `apps/service/ibase_gateway/`
  - 提供 retrieval / context API 入口
- [ ] 补齐 retrieval 测试
  - 强制 `is_active = true`
  - 空结果与失败结果语义
  - `coverage_summary` / `warnings` 生成规则

### 4.5 模块 4：`IB-UP` source-side push producer

- [x] markdown source-side 正式主链
  - 已在 `packages/ibase/up/markdown.py` 内落地 normalize / unit manifest / deterministic chunking / push request 生成
  - 已写真实 manifest 文件，并固定 `manifest_path` / `manifest_hash` / `chunk_id`
- [ ] 非 markdown source family 扩面
  - 需要补 paperless / MinerU sidecar / 其他规范化入口
- [ ] source-side 接入 initial embedding
  - 但不输出权威 `citation_anchor`
- [~] 扩展 `apps/source/ibase_upstream/`
  - 已有本地扫描、单文件 push、HTTP push 到 `IB-GW`
  - 仍缺更强重试 / 观测 / 失败收口
- [ ] 补齐 sample-driven 测试
  - onepage-stock
  - onepage-industry
  - market-intelligence
  - paperless / MinerU sidecar

### 4.6 模块 5：`IB-JR` worker / reconcile / timeout reclaim

- [ ] 等 [2026-03-29_ib-jr-sync-reconcile-review-draft.md](/home/yh/.openclaw/workspace/projects/ibase/docs/tracking/2026-03-29_ib-jr-sync-reconcile-review-draft.md) 通过后开始正式编码
- [x] 新增 broker task message contract
  - queue payload 当前固定只传 `chunk_id`
- [x] 新增 `packages/ibase/jr/claim.py`
  - 固定 `qdrant_sync_state` claim / success / failure 纯状态机
- [x] 新增 `packages/ibase/jr/sync_service.py`
  - `claim -> load truth -> rebuild projection -> write adapter -> mark synced/failed`
  - 覆盖 `projection_hash_mismatch` 终止型失败
- [x] 新增 `packages/ibase/jr/repositories.py`
  - 固定 worker 所需 repository / unit-of-work 协议
- [x] 扩展 `apps/service/ibase_job_runner/`
  - 提供 runtime split 与 Celery app / task registration 壳
- [x] 为 `sync_service` 接入真实 `Qdrant` writer adapter
- [x] 新增 `apps/service/ibase_job_runner/bootstrap.py`
  - 远程 service host 显式注入 PostgreSQL unit-of-work、Qdrant writer、dense/sparse embedder
- [ ] 为 `sync_service` 接入真实 PostgreSQL compare-and-swap / truth load 集成测试
- [ ] 新增 `packages/ibase/jr/reclaimer.py`
  - reclaim timed-out syncing
- [ ] 新增 `packages/ibase/jr/reconcile.py`
  - 对账 PG truth vs Qdrant projection
- [ ] 新增 `packages/ibase/jr/audit.py`
  - pipeline run / sync failure 审计
- [ ] 扩展 `apps/service/ibase_job_runner/` 与 `apps/service/ibase_reconcile/`
- [ ] 补齐并发、超时、重复投影、rebuild 语义测试

### 4.7 模块 6：`IB-MEM` 接口接入

- [ ] 新增 `packages/ibase/mem/client.py`
  - 封装 `Mem0` 调用
- [ ] 新增 `packages/ibase/gw/mem_sidecar.py`
  - 在 gateway 中把 memory 作为 optional enrichment 注入
- [ ] 固定降级语义
  - `Mem0` 故障不影响 evidence retrieval 主链成功语义
- [ ] 补齐 sidecar 测试
  - memory 命中
  - memory 缺失
  - memory 服务不可用

### 4.8 Consumers migration

- [ ] 盘点 `company-profile`、OpenClaw、主题卡、事件卡目前对资料层的直接依赖
- [ ] 逐步改为只消费 `retrieval_bundle / context bundle`
- [ ] 把通用资料能力从消费者代码中回收至 `systems/ibase`

## 5. 建议推进方式

当前最合理的推进方式不再是“先补骨架”，而是按上线阻塞顺序收口：

1. 先补服务端 integration / deploy，覆盖 PG + Redis/Celery + Qdrant 的真实联调，并把最小 smoke test 固定下来。
2. 再完成模块 3 `IB-GW` retrieval，把 `Qdrant-first + PG authority backfill` 变成可调用的正式 API。
3. 然后扩面模块 4 `IB-UP`，把 markdown 之外的 source family 纳入正式 producer。
4. 模块 6 `IB-MEM` 最后接入，保持它始终是 sidecar，而不是 evidence authority。

## 6. 服务端上线前检查指令

以下指令应在远程服务端执行，不应以当前本地开发环境是否安装为准：

### 6.1 Python 依赖检查

```bash
python3 -c "import fastapi, pydantic, psycopg, redis, celery, uvicorn; print('python deps ok')"
```

### 6.2 PostgreSQL 连通性检查

```bash
pg_isready -d "$IBASE_DATABASE_URL"
```

### 6.3 Redis 连通性检查

```bash
redis-cli -u "$IBASE_REDIS_URL" ping
```

### 6.4 Qdrant 连通性检查

```bash
curl -fsS "$IBASE_QDRANT_URL/collections"
```

### 6.5 稳定 Smoke 命令

```bash
python3 scripts/run_service_smoke.py --pretty
```

### 6.6 最小启动命令

```bash
# one-time schema bootstrap
python3 scripts/apply_pg_schema.py
```

```bash
# long-running gateway process
python3 scripts/run_gateway_api.py serve --host 0.0.0.0 --port 8000
```

```bash
# long-running worker process
python3 scripts/run_job_runner_worker.py worker --pool solo
```

```bash
# periodic reconcile batch
python3 scripts/run_reconcile_cycle.py
```
