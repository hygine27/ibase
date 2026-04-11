# iBase Understanding Architecture vNext Final

日期：2026-04-11  
状态：finalized architecture draft  
目标：为 `iBase` 提供一份可直接进入 schema / compilation contract 设计的最终版架构文档  
依赖文档：[architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md) [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md) [understanding-architecture-vnext.md](/home/yh/.openclaw/workspace/projects/ibase/docs/understanding-architecture-vnext.md)

## 1. Scope

这份文档冻结以下内容：

- foundations object model
- truth write path
- read models
- deferred interface semantics
- key state machines
- key contracts

这份文档不再讨论：

- 单个模型或 prompt 的最终选型
- 初始权重和阈值的线上调参
- UI 呈现细节
- 某个 fact family 的行业专属 ontology 细节

原则：

- object boundary first
- contract first
- policy versioned
- replayable and auditable

当前阶段优先级：

- `Source -> Evidence Base -> Compilation`
- 主交付是：
  - `company_profile`
  - `industry_profile`
  - `concept_profile`
- 通用 serving / query surface 不是当前阶段主交付，只保留 future-compatible contract

## 2. Architecture Summary

`iBase vNext` 采用五层对象模型：

```text
evidence
  -> claim
  -> assertion
  -> fact_state
  -> view
```

说明：

- `evidence`
  - 原始资料及 chunk truth chain
- `claim`
  - 可比较、可聚合的命题槽位
- `assertion`
  - 某来源对 claim 的一次断言
- `fact_state`
  - 系统在某个 snapshot 下对 claim 的聚合判断
- `view`
  - 给 analyst / agent / report / audit 消费的读模型

整体结构：

```text
raw source
  -> ingest/chunk
  -> entity understanding
  -> claim normalization
  -> assertion records
  -> adjudication policy
  -> fact_state
  -> profile views and other compilation outputs
```

## 3. Foundations

### 3.1 Entity Identity and Lineage

`entity` 是 canonical identity object。  
`entity` 的变化必须通过 lineage 记录，而不是直接覆盖历史。

最少字段：

```json
{
  "entity_id": "company:zhongji-xuchuang",
  "entity_type": "company",
  "canonical_name": "中际旭创",
  "aliases": ["中际", "ZJXC"],
  "external_refs": {
    "ticker": "300308.SZ"
  },
  "status": "active",
  "lineage_version": 12,
  "created_at": "2026-04-11T00:00:00Z",
  "updated_at": "2026-04-11T00:00:00Z"
}
```

lineage events：

- `created`
- `merged_into`
- `split_from`
- `renamed`
- `retired`

约束：

- 历史 snapshot 必须可引用旧 lineage
- 当前推理默认使用当前 canonical lineage
- 若历史 snapshot 对当前 canonical topology 已失效，必须显式返回 `rebase_required`

### 3.2 Claim Key

`claim_key` 是命题槽位，不包含具体值。

固定定义：

```text
claim_key
  = (subject_entity, predicate, normalized_scope, normalized_time_scope, schema_ref)
```

最少字段：

```json
{
  "claim_key_id": "ck_000001",
  "subject_entity_id": "company:zhongji-xuchuang",
  "predicate": "demand_signal",
  "normalized_scope": {
    "product": "concept:800g-optical-module",
    "customer_group": "company_group:hyperscalers-na"
  },
  "normalized_time_scope": {
    "kind": "interval",
    "from": "2026-04-01",
    "to": "2026-06-30"
  },
  "schema_ref": "fact_family:demand_signal:v1"
}
```

约束：

- `claim_key` 不包含 `value`
- `claim_key` 不包含 source-specific phrasing
- 同一 `claim_key` 下允许存在多条 assertions

### 3.3 Claim Relation

`claim_relation` 不是开放式自由语义图，只能建立在可计算 scope algebra 上。

固定枚举：

- `exact_match`
- `broader_than`
- `narrower_than`
- `overlap`
- `disjoint`
- `unknown`

关系建立规则：

- LLM 只能提议 `normalized_scope`
- system 只在 scope/time 可计算比较时生成 relation
- 若 scope 无法规范化到可比较表达式，则 relation = `unknown`

最少字段：

```json
{
  "relation_id": "cr_000001",
  "left_claim_key_id": "ck_000001",
  "right_claim_key_id": "ck_000002",
  "relation_type": "narrower_than",
  "derived_by": "scope_algebra_v1",
  "derived_at": "2026-04-11T00:00:00Z"
}
```

### 3.4 Assertion Record

`assertion_record` 是 source/chunk 对 claim 的一次断言。

固定语义：

- `asserted_value`
  - 来源原始表述或 source-local parse
- `epistemic_mode_at_source`
  - 该 source 对这条 assertion 的知识口径
- `assertion_time`
  - 该断言发生或被表达的时间

最少字段：

```json
{
  "assertion_id": "as_000001",
  "claim_key_id": "ck_000001",
  "source_document_id": "doc_meeting_20260410",
  "source_chunk_id": "chk_20260410_001",
  "asserted_value": {
    "raw_text": "偏积极",
    "parsed_candidate": "positive"
  },
  "source_kind": "management_conversation",
  "epistemic_mode_at_source": "reported_claim",
  "assertion_time": "2026-04-10",
  "business_time": "2026-04-10",
  "ingest_time": "2026-04-11T00:00:00Z",
  "extraction_confidence": 0.86,
  "parse_integrity_status": "ok",
  "eligibility_status": "eligible",
  "eligibility_reason": "passed_default_gate",
  "review_required": false,
  "reextract_recommended": false
}
```

### 3.5 Fact State

`fact_state` 是系统在某个 snapshot 下对 `claim_key` 的聚合判断。  
它不是原始断言，也不是最终 view 文案。

最少字段：

```json
{
  "fact_state_id": "fs_000001",
  "claim_key_id": "ck_000001",
  "resolved_value": {
    "canonical_value": "positive",
    "display_value": "需求偏积极"
  },
  "state_status": "stable",
  "fact_quality": {
    "provenance_tier": "stable",
    "epistemic_ceiling": "reported_claim",
    "conflict_status": "clean",
    "support_density": "medium",
    "resolution_basis": "policy_adjudicated"
  },
  "adjudication_policy_ref": "demand_signal_v1",
  "policy_version": 1,
  "support_assertion_ids": ["as_000001", "as_000005"],
  "conflict_assertion_ids": [],
  "policy_input_hash": "sha256:placeholder",
  "snapshot_token": "snap_20260411_0001",
  "valid_interval": {
    "from": "2026-04-11T00:00:00Z",
    "to": null
  },
  "supersedes_fact_state_id": null,
  "decided_at": "2026-04-11T00:00:00Z"
}
```

`state_status` 固定枚举：

- `provisional`
- `stable`
- `disputed`
- `superseded`
- `retracted`

### 3.6 Time Semantics

系统固定区分以下时间：

- `assertion_time`
  - 来源表达该断言的时间
- `business_time`
  - 断言涉及的业务时间
- `ingest_time`
  - 资料入库时间
- `valid_interval`
  - 某个 `fact_state` 在 truth layer 中有效的时间区间
- `snapshot_time`
  - 某个 read model 被 materialize 的时间

约束：

- conflict 判定优先按 `claim_key + normalized_time_scope`
- timeline 展示优先按 `business_time`
- refresh / staleness 判定优先按 `snapshot_time` 和 `ingest_time`

### 3.7 Snapshot Token

`snapshot_token` 不是简单时间戳，而是语义世界版本。

最少字段：

```json
{
  "snapshot_token": "snap_20260411_0001",
  "truth_watermark": 1042,
  "identity_topology_version": 12,
  "taxonomy_version": 7,
  "claim_schema_version": 3,
  "promotion_policy_version": 5,
  "created_at": "2026-04-11T00:00:00Z"
}
```

约束：

- 同一 `understanding_bundle` 内所有 components 必须共享同一个 `snapshot_token`
- merge/split 后旧 snapshot 不等于当前 canonical truth
- historical replay 与 current reasoning 必须区分

### 3.8 Data Model and Storage Mapping

最终版 contract 需要落到明确的持久化对象，而不是只停留在 schema 示例。

#### 3.8.1 Existing Tables Kept

迁移期继续保留：

- `documents`
- `artifacts`
- `artifact_extractions`
- `chunks`
- `entities`
- `entity_relations`
- `qdrant_sync_state`
- `pipeline_runs`

#### 3.8.2 New Core Tables

建议新增或重定义：

- `entity_registry`
- `entity_aliases`
- `entity_lineage_events`
- `claim_keys`
- `claim_relations`
- `assertion_records`
- `adjudication_policies`
- `fact_states`
- `fact_state_supports`
- `fact_state_conflicts`
- `profile_views`
- `profile_view_sections`
- `editorial_overlays`
- `snapshot_tokens`
- `review_items`
- `human_corrections`
- `query_plans`
- `query_plan_steps`

#### 3.8.3 Table/Object Mapping

对象到表的推荐映射：

```text
entity
  -> entity_registry
  -> entity_aliases
  -> entity_lineage_events

claim_key
  -> claim_keys
claim_relation
  -> claim_relations

assertion_record
  -> assertion_records

fact_state
  -> fact_states
  -> fact_state_supports
  -> fact_state_conflicts
  -> adjudication_policies (ref)
  -> snapshot_tokens (ref)

profile_view
  -> profile_views
  -> profile_view_sections
  -> editorial_overlays
  -> snapshot_tokens (ref)

query_plan
  -> query_plans
  -> query_plan_steps

review / correction
  -> review_items
  -> human_corrections

understanding_bundle
  -> no dedicated source-of-truth table required
  -> assembled from profile_views + fact_states + snapshot_tokens at read time
  -> optional materialized cache is implementation-specific
```

#### 3.8.4 Object Relationships

```text
documents
  -> artifacts
  -> artifact_extractions
  -> chunks

entity_registry
  -> entity_aliases
  -> entity_lineage_events

claim_keys
  -> assertion_records
  -> fact_states
  -> claim_relations

assertion_records
  -> chunks
  -> claim_keys

fact_states
  -> fact_state_supports
  -> fact_state_conflicts
  -> adjudication_policies
  -> snapshot_tokens

profile_views
  -> profile_view_sections
  -> editorial_overlays
  -> snapshot_tokens

query_plans
  -> query_plan_steps

review_items
  -> human_corrections
```

#### 3.8.5 Foreign Key Direction

关键外键建议如下：

- `assertion_records.claim_key_id -> claim_keys.claim_key_id`
- `assertion_records.source_chunk_id -> chunks.chunk_id`
- `claim_relations.left_claim_key_id -> claim_keys.claim_key_id`
- `claim_relations.right_claim_key_id -> claim_keys.claim_key_id`
- `fact_states.claim_key_id -> claim_keys.claim_key_id`
- `fact_states.adjudication_policy_ref -> adjudication_policies.policy_ref`
- `fact_states.snapshot_token -> snapshot_tokens.snapshot_token`
- `fact_state_supports.fact_state_id -> fact_states.fact_state_id`
- `fact_state_supports.assertion_id -> assertion_records.assertion_id`
- `profile_views.snapshot_token -> snapshot_tokens.snapshot_token`
- `profile_views.target_entity_id -> entity_registry.entity_id`
- `profile_view_sections.profile_view_id -> profile_views.profile_view_id`
- `editorial_overlays.profile_view_id -> profile_views.profile_view_id`
- `human_corrections.review_item_id -> review_items.review_item_id`
- `query_plan_steps.plan_id -> query_plans.plan_id`

#### 3.8.6 Legacy Compatibility

迁移期 `entities` 与 `entity_relations` 不立即删除。

边界定义：

- `entity_registry`
  - 新 canonical identity truth
- `entities`
  - legacy extraction object
- `claim_relations`
  - 新 claim-level relation truth
- `entity_relations`
  - legacy entity relation extraction object

迁移原则：

- 新写路径不再写入 `entities` 作为 canonical registry
- 老读接口如仍依赖 `entities` / `entity_relations`，可通过 compatibility view 过渡
- 只有当以下条件满足时，才允许废弃 legacy 表的主语义：
  - `entity_registry` 覆盖核心实体集
  - `claim_keys` / `fact_states` 已进入主写路径
  - old readers 已迁移或被 compatibility view 承接

#### 3.8.7 Dependency Metadata

为了支持 correction propagation，建议显式存储依赖元数据：

- `profile_view_sections.used_fact_state_ids`
- `profile_view_sections.used_claim_key_ids`
- `profile_view_sections.used_chunk_ids`
- `profile_views.snapshot_token`
- `editorial_overlays.bound_claim_key_ids`

这些依赖不是可选信息，而是 stale marking 和 rebuild 的基础。

## 4. Truth Write Path

### 4.1 Entity Understanding

entity understanding pipeline：

```text
chunk
  -> mention detection
  -> entity typing
  -> canonical proposal
  -> semantic role inference
  -> claim candidate extraction
```

LLM 负责：

- mention discovery
- typing
- canonical proposal
- role inference
- claim candidate extraction

system 负责：

- canonical registry
- alias persistence
- unresolved review
- lineage update
- normalized scope validation

### 4.2 Cold-Start Identity Policy

冷启动不允许所有 unresolved 都进入 blocking review。

固定策略：

- 使用 seed registry 初始化：
  - A-share listed companies
  - base industry taxonomy
  - high-frequency concepts
  - common company groups
- 允许 `provisional entity`
- routing 依赖 registry coverage，不只依赖 confidence

`provisional entity` 最少字段：

```json
{
  "provisional_entity_id": "pe_000001",
  "proposed_type": "company_group",
  "surface_forms": ["北美云厂商"],
  "status": "needs_review",
  "first_seen_chunk_id": "chk_20260410_001"
}
```

### 4.3 Assertion Extraction Contract

LLM 输出必须包含：

- `claim_key proposal`
- `asserted_value`
- `source_kind`
- `epistemic_mode_at_source`
- `supporting_chunk_ids`
- `resolution warnings`

最少 contract：

```json
{
  "chunk_id": "chk_20260410_001",
  "claim_candidates": [
    {
      "subject_entity_id": "company:zhongji-xuchuang",
      "predicate": "demand_signal",
      "normalized_scope": {
        "product": "concept:800g-optical-module"
      },
      "normalized_time_scope": null,
      "schema_ref": "fact_family:demand_signal:v1",
      "asserted_value": {
        "raw_text": "偏积极",
        "parsed_candidate": "positive"
      },
      "source_kind": "management_conversation",
      "epistemic_mode_at_source": "reported_claim",
      "supporting_chunk_ids": ["chk_20260410_001"]
    }
  ],
  "warnings": []
}
```

### 4.4 Adjudication Policy

`adjudication_policy` 是版本化 truth aggregation policy。  
每个 `fact_family` 绑定一个 policy family，可版本升级。

固定流程：

```text
assertion ingestion
  -> reliability gating
  -> eligible assertion set
  -> weighted additive scoring
  -> value bucket aggregation
  -> fact_state transition
```

#### 4.4.1 Reliability Gating

`extraction_confidence` 不再直接进入 assertion score。  
它只决定 assertion 是否有资格参与 adjudication。

固定默认规则：

- `parse_integrity_status = failed`
  - `eligibility_status = excluded`
- `extraction_confidence < 0.40`
  - `eligibility_status = review_required`
  - 不参与 adjudication
- `0.40 <= extraction_confidence < 0.70`
  - `eligibility_status = provisional_only`
  - 可进入 support set，但不能单独推动 `stable`
- `>= 0.70`
  - `eligibility_status = eligible`

#### 4.4.2 Weighted Additive Scoring

固定默认模型：

```text
assertion_score
  = w_source * source_score
  + w_epistemic * epistemic_score
  + w_recency * recency_score
  + w_corroboration * corroboration_score
```

默认权重：

- `w_source = 0.35`
- `w_epistemic = 0.30`
- `w_recency = 0.20`
- `w_corroboration = 0.15`

说明：

- `source_score`
  - source_kind 权重
- `epistemic_score`
  - source epistemic ceiling 权重
- `recency_score`
  - 按 fact family 的衰减函数
- `corroboration_score`
  - 独立来源支持强度

#### 4.4.3 Fact State Transition

按 normalized value 聚合：

```text
value_bucket_score(value_i)
  = sum(assertion_score for assertions supporting value_i)
```

默认状态判定：

- `stable`
  - top bucket >= `stable_min_score`
  - 且 `(top - second) >= stable_margin`
  - 且没有 blocking conflict
- `disputed`
  - 至少两个 bucket >= `dispute_min_score`
  - 且差值 < `dispute_margin`
- `provisional`
  - 有候选 bucket，但不满足 `stable`
  - 或主要支撑来自 `provisional_only`
- `superseded`
  - 被后续更高优先级 state 替代
- `retracted`
  - 上游 assertion 撤销或 policy 判 invalid

#### 4.4.4 Policy Contract

```json
{
  "policy_ref": "demand_signal_v1",
  "fact_family": "demand_signal",
  "policy_version": 1,
  "eligibility_rules": {
    "exclude_on_parse_failure": true,
    "min_extraction_confidence_for_eligible": 0.70,
    "min_extraction_confidence_for_provisional_only": 0.40
  },
  "scoring_model": {
    "type": "weighted_additive",
    "weights": {
      "source": 0.35,
      "epistemic": 0.30,
      "recency": 0.20,
      "corroboration": 0.15
    }
  },
  "state_thresholds": {
    "stable_min_score": 0.80,
    "stable_margin": 0.20,
    "dispute_min_score": 0.45,
    "dispute_margin": 0.10
  },
  "provisional_participation": {
    "allow_in_support_set": true,
    "allow_to_drive_stable": false
  }
}
```

### 4.5 Stable Truth Promotion

truth promotion 固定为：

```text
assertions
  -> policy adjudication
  -> fact_state(provisional/stable/disputed)
  -> later transition
```

约束：

- LLM 不能直接决定最终 `fact_state`
- `fact_state` 必须可回放
- 每次 transition 必须记录 `policy_ref` 和输入集合

### 4.6 Risk Routing and Review Governance

review routing 采用风险模型，而不是静态 confidence 单阈值。

固定输入因子：

- `resolution_confidence`
- `registry_coverage`
- `entity_type`
- `source_kind`
- `fact_family`
- `materiality`
- `merge_split_flag`
- `taxonomy_change_flag`

固定输出 tier：

- `level_1_auto_commit`
- `level_2_reviewable_non_blocking`
- `level_3_approval_required`

典型规则：

- `merge/split`
  - 直接 `level_3`
- `taxonomy_change`
  - 直接 `level_3`
- `high_materiality + disputed`
  - 至少 `level_2`
- `cold_start unresolved group`
  - 默认 `level_2`

### 4.7 End-to-End Non-Happy-Path Flows

#### 4.7.1 Manual Correction Propagation

correctable objects：

- `entity_registry`
- `claim_key` binding
- `assertion_record`
- `fact_state` override

```text
manual correction
  -> human_corrections persisted
  -> affected entity / claim_key / assertion / fact_state identified
  -> dependent profile_view_sections located
  -> impacted profile_views marked stale
  -> rebuild jobs enqueued
  -> new profile_views materialized
  -> publish / approve
```

固定语义：

- correction 不直接手改 old `fact_state`
- correction 先改 truth-layer inputs 或 binding
- stale marking 必须可追溯到 `human_corrections.correction_id`

#### 4.7.2 Unresolved Entity Review Flow

```text
chunk
  -> entity understanding
  -> provisional entity or unresolved binding
  -> review_item created
  -> human resolves canonical entity
  -> claim/assertion rebinding
  -> fact_state recomputation
  -> affected profile_views rebuilt
```

固定语义：

- unresolved entity resolution 默认不阻塞 ingest
- 但 high-materiality unresolved binding 可升级到 approval required
- review 完成后必须触发 downstream rebinding，不允许只更新 registry

#### 4.7.3 Merge/Split Rebase Flow

```text
entity lineage change
  -> identity_topology_version increment
  -> affected claim_keys located
  -> fact_states marked rebase_required
  -> profile_views marked stale or obsolete
  -> current reasoning snapshots rebuilt
  -> historical snapshots retained for replay
```

固定语义：

- historical replay 不自动改写 old snapshot
- current reasoning 不得继续消费 obsolete topology

#### 4.7.4 Bundle Pending / Delta Flow

```text
new assertions ingested
  -> claim normalization incomplete
  -> bundle request arrives
  -> readiness_mode evaluated
  -> latest_complete returns stale_complete
     or strict_snapshot returns pending
     or best_effort_latest returns ready_with_deltas
```

固定语义：

- agent 不自己猜 pending 行为
- 系统通过 `bundle_status` 和 `reasoning_guardrail` 明确约束

## 5. Read Models

### 5.1 Profile Projections

`profile_view` 不是 source of truth，而是 read projection。

固定三类：

- `structured_view`
- `narrative_view`
- `change_view`

#### 5.1.1 Structured View

给 agent / tool / downstream program 使用。

最少字段：

```json
{
  "profile_view_id": "pv_000001",
  "profile_type": "company_profile",
  "projection_type": "structured_view",
  "target_entity_id": "company:zhongji-xuchuang",
  "snapshot_token": "snap_20260411_0001",
  "sections": [
    {
      "section_key": "operating_signals",
      "fact_state_ids": ["fs_000001"],
      "summary": "公司近期对 800G 光模块需求判断偏积极。"
    }
  ]
}
```

#### 5.1.2 Narrative View

给 analyst 直接阅读。

最少字段：

```json
{
  "profile_view_id": "pv_000002",
  "profile_type": "company_profile",
  "projection_type": "narrative_view",
  "target_entity_id": "company:zhongji-xuchuang",
  "snapshot_token": "snap_20260411_0001",
  "compiled_summary": "公司近期对 800G 光模块需求判断偏积极，但需求兑现节奏存在不确定性。",
  "sections": [
    {
      "section_key": "risks_and_debates",
      "text": "北美云厂商 capex 节奏扰动可能影响需求兑现节奏。"
    }
  ]
}
```

#### 5.1.3 Change View

给 diff / explain / publish review。

最少字段：

```json
{
  "profile_view_id": "pv_000003",
  "profile_type": "company_profile",
  "projection_type": "change_view",
  "target_entity_id": "company:zhongji-xuchuang",
  "snapshot_token": "snap_20260411_0001",
  "from_version": 12,
  "to_version": 13,
  "changed_sections": [
    {
      "section_key": "recent_changes",
      "added_fact_state_ids": ["fs_000001"]
    }
  ]
}
```

### 5.2 Fact Quality and View Quality

quality flags 固定分成两组，不能混用。

#### 5.2.1 Fact Quality

最少字段：

```json
{
  "provenance_tier": "stable",
  "epistemic_ceiling": "reported_claim",
  "conflict_status": "clean",
  "support_density": "medium",
  "resolution_basis": "policy_adjudicated"
}
```

#### 5.2.2 View Quality

最少字段：

```json
{
  "freshness": "current",
  "snapshot_consistency": "single_snapshot",
  "completeness": "complete",
  "rebase_status": "not_required",
  "unresolved_dependency_count": 0,
  "contains_editorial_override": false
}
```

### 5.3 Summary Derivation

`compiled_summary` 必须是派生字段，不是独立维护 truth。

固定规则：

- summary 从 sections 派生
- section refresh 触发 summary recompute
- narrative view 不允许独立编辑 summary truth

### 5.4 Editorial Overlay

`editorial_overlay` 只存在于 view layer。  
它绝不能改写 `fact_state`。

最少字段：

```json
{
  "overlay_id": "ov_000001",
  "profile_view_id": "pv_000002",
  "section_key": "risks_and_debates",
  "bound_claim_key_ids": ["ck_000001"],
  "overlay_type": "override_until_superseded",
  "precedence_rule": "override_until_superseded",
  "base_snapshot_token": "snap_20260411_0001",
  "author": "analyst_a",
  "reason": "manual clarification",
  "content": "当前阶段更应理解为节奏扰动，而非需求方向反转。",
  "status": "active",
  "created_at": "2026-04-11T00:00:00Z",
  "expires_at": null,
  "superseded_by_fact_state_id": null
}
```

固定类型：

- `supplement`
- `override_until_superseded`
- `permanent_override`

固定优先级：

```text
1. active permanent_override
2. active override_until_superseded
3. fact_state-derived synthesized content
4. supplement
```

固定语义：

- `supplement`
  - 只能补充，不能覆盖 truth-derived content
- `override_until_superseded`
  - 覆盖当前展示层内容
  - 新 stable fact state 出现并覆盖同 scope 时自动失效
- `permanent_override`
  - 永久覆盖，需人工撤销

### 5.5 Understanding Bundle

`understanding_bundle` 是对齐 snapshot 的 read contract，不是“尽量帮你凑最新”的黑盒接口。

bundle ready 条件：

- required components 已 materialized
- required components 共享同一 `snapshot_token`
- 没有跨 snapshot 混用

`readiness_mode` 固定三种：

- `latest_complete`
- `strict_snapshot`
- `best_effort_latest`

`bundle_status` 固定四种：

- `ready_complete`
- `stale_complete`
- `pending`
- `ready_with_deltas`

`reasoning_guardrail` 固定四种：

- `allow_normal_reasoning`
- `allow_reasoning_with_staleness_notice`
- `allow_delta_aware_reasoning_only`
- `do_not_reason`

最少 contract：

```json
{
  "target_id": "company:zhongji-xuchuang",
  "snapshot_token": "snap_20260411_0001",
  "bundle_status": "ready_complete",
  "readiness_mode": "latest_complete",
  "profile_view": {
    "profile_view_id": "pv_000002"
  },
  "fact_states": ["fs_000001", "fs_000002"],
  "supporting_evidence_refs": ["chk_20260410_001"],
  "view_quality": {
    "freshness": "current",
    "snapshot_consistency": "single_snapshot",
    "completeness": "complete",
    "rebase_status": "not_required",
    "unresolved_dependency_count": 0,
    "contains_editorial_override": false
  },
  "fact_quality_summary": {
    "stable_count": 8,
    "disputed_count": 1
  },
  "component_readiness": {
    "profile_view": "ready",
    "fact_states": "ready",
    "evidence_refs": "ready"
  },
  "delta_since_bundle": null,
  "incremental_deltas": [],
  "reasoning_guardrail": "allow_normal_reasoning"
}
```

## 6. Deferred Interface and Query Semantics

这一章保留的是 future-compatible interface contract，不是当前阶段主交付。

当前阶段：

- 主目标是 compilation outputs
- 不要求完整落地通用 truth/query serving surface
- 如需实现，可先以 internal CLI / batch export 形式存在

因此，本章内容的定位是：

- future-compatible contract design
- not current-phase blocking scope

### 6.1 Query Planning Layer

`iBase` 对 agent 不只暴露执行接口，也暴露 planning contract。  
`query_plan` 的输出是执行计划，不是答案。

planning pipeline：

```text
question
  -> intent classification
  -> target resolution
  -> snapshot strategy selection
  -> tool step planning
  -> context bundle spec
  -> execution guardrails
```

### 6.2 Query Plan Request

最少 contract：

```json
{
  "question": "中际旭创的核心风险是什么？",
  "target_hints": {
    "entity_ids": ["company:zhongji-xuchuang"],
    "entity_names": ["中际旭创"]
  },
  "consumer_type": "agent",
  "reasoning_mode": "answer_question",
  "freshness_requirement": "recent",
  "traceability_requirement": "full",
  "snapshot_preference": "latest_complete"
}
```

字段固定枚举：

- `consumer_type`
  - `agent | analyst | report_generator | auditor`
- `reasoning_mode`
  - `answer_question | compare_entities | explain_change | investigate_conflict | build_report_context`
- `freshness_requirement`
  - `realtime | recent | historical`
- `traceability_requirement`
  - `full | summary | none`
- `snapshot_preference`
  - `latest_complete | strict_snapshot | best_effort_latest`

### 6.3 Query Plan Response

最少 contract：

```json
{
  "plan_id": "qp_20260411_0001",
  "intent_class": "risk_assessment",
  "resolved_targets": [
    {
      "entity_id": "company:zhongji-xuchuang",
      "confidence": 0.99
    }
  ],
  "snapshot_strategy": {
    "readiness_mode": "latest_complete",
    "pin_snapshot_before_execution": true,
    "snapshot_token": null
  },
  "resolved_steps": [
    {
      "step_id": "s1",
      "tool": "get_understanding_bundle",
      "params": {
        "target_id": "company:zhongji-xuchuang",
        "readiness_mode": "latest_complete"
      },
      "depends_on": [],
      "rationale": "先获取同一 snapshot 下对齐的 bundle"
    },
    {
      "step_id": "s2",
      "tool": "list_fact_conflicts",
      "params": {
        "target_id": "company:zhongji-xuchuang",
        "snapshot_binding": "from:s1"
      },
      "depends_on": ["s1"],
      "rationale": "检查风险相关判断是否 disputed"
    },
    {
      "step_id": "s3",
      "tool": "get_profile_timeline",
      "params": {
        "profile_id": "company_profile:zhongji-xuchuang",
        "snapshot_binding": "from:s1",
        "limit": 20
      },
      "depends_on": ["s1"],
      "rationale": "补充近期变化语境"
    }
  ],
  "context_bundle_spec": {
    "include_profile_sections": [
      "risks_and_debates",
      "recent_changes",
      "operating_signals"
    ],
    "include_fact_states": true,
    "include_conflicts": true,
    "include_supporting_evidence_refs": true,
    "include_quality_flags": true,
    "include_timeline": true
  },
  "execution_guardrails": {
    "must_use_single_snapshot": true,
    "allow_best_effort_deltas": false,
    "require_traceability_in_answer": true
  }
}
```

强约束：

- 每个 step 必须包含：
  - `tool`
  - `params`
  - `depends_on`
  - `rationale`
- planner 必须显式决定 snapshot strategy
- planner 必须返回 final synthesis context spec
- planner 必须返回 execution guardrails

### 6.4 Planner Policy

planner 可以由 LLM 提议，但不能直接执行。

固定流程：

```text
LLM proposes plan
  -> planner policy validates / normalizes / rejects
  -> executable query_plan
```

最少 policy contract：

```json
{
  "intent_class": "risk_assessment",
  "required_tools": ["get_understanding_bundle"],
  "optional_tools": [
    "list_fact_conflicts",
    "get_profile_timeline",
    "search_evidence"
  ],
  "must_pin_snapshot": true,
  "forbid_cross_snapshot_execution": true,
  "default_traceability_requirement": "full"
}
```

### 6.5 Atomic Execution Tools

执行层工具至少包括：

- `search_evidence`
- `get_chunk`
- `get_understanding_bundle`
- `get_company_profile`
- `get_industry_profile`
- `get_profile_timeline`
- `list_fact_conflicts`
- `explain_profile_change`
- `refresh_profile`
- `resolve_entity_review_item`

约束：

- 原子工具不负责 query planning
- planner 负责多步编排
- execution layer 必须服从 snapshot binding

## 7. Observability and Health

可观测性不是运维附录，而是该系统的运行 contract。

### 7.1 Core System Metrics

建议至少跟踪：

- ingest success rate
- chunk extraction latency
- entity understanding latency
- unresolved review queue size
- review item age percentile

### 7.2 Fact Layer Metrics

建议至少跟踪：

- `fact_state` status distribution
  - `provisional / stable / disputed / superseded / retracted`
- adjudication policy execution latency by `fact_family`
- policy rejection / no-decision rate
- assertion gating distribution
  - `eligible / provisional_only / review_required / excluded`
- conflict count by `fact_family`

### 7.3 Read Model Metrics

建议至少跟踪：

- profile rebuild latency
- stale profile count by type
- summary recompute latency
- editorial overlay active count by type
- overlay superseded rate

### 7.4 Bundle and Query Metrics

建议至少跟踪：

- `understanding_bundle` readiness latency by mode
- bundle status distribution
  - `ready_complete / stale_complete / pending / ready_with_deltas`
- reasoning guardrail distribution
- `query_plan` success rate
- `query_plan` rejection rate
- average tool steps per intent class
- cross-snapshot execution violation count

### 7.5 Quality Alarms

建议最少报警条件：

- disputed ratio 突然异常上升
- `pending` bundles 长时间堆积
- review queue age 超阈值
- stale profile count 超阈值
- planner rejection rate 异常上升

## 8. State Machines

### 8.1 Fact State Machine

```text
assertion set
  -> provisional
  -> stable
  -> disputed
  -> superseded
  -> retracted
```

允许转移：

- `provisional -> stable`
- `provisional -> disputed`
- `stable -> disputed`
- `stable -> superseded`
- `disputed -> stable`
- `any -> retracted`

### 8.2 Profile View State Machine

```text
(new)
  -> draft_ready(v=1)
  -> published(v=1)
  -> stale(v=1)
  -> rebuilding(v=n+1)
  -> draft_ready(v=n+1)
  -> published(v=n+1)
```

### 8.3 Bundle Readiness State Machine

```text
pending
  -> ready_complete
  -> stale_complete
  -> ready_with_deltas
```

## 9. Worked Example

输入：

```text
今天和中际旭创管理层聊了，感觉他们对 800G 光模块的需求判断还是偏积极，
但北美云厂商 capex 节奏有点扰动。
```

write path：

```text
chunk
  -> entity understanding
  -> claim_key(demand_signal / product=800G / customer_group=hyperscalers-na?)
  -> assertion_record(source_kind=management_conversation)
  -> reliability gating
  -> adjudication_policy(demand_signal_v1)
  -> fact_state(provisional or stable)
```

read path：

```text
fact_state
  -> structured_view.operating_signals
  -> narrative_view.recent_changes
  -> understanding_bundle(snapshot_token=S)
```

query path：

```text
question: 中际旭创的核心风险是什么
  -> query_plan(risk_assessment)
  -> get_understanding_bundle
  -> list_fact_conflicts
  -> get_profile_timeline
  -> answer with traceability
```

## 10. Migration Plan

迁移目标不是一次性替换，而是在保持现有 ingest / retrieval 可用的前提下逐步切换主语义。

### 10.1 Phase 1: Identity Foundation

交付物：

- `entity_registry`
- `entity_aliases`
- `entity_lineage_events`
- seed registry import
- provisional entity flow

兼容要求：

- 现有 `entities` 继续保留
- old readers 不受影响

完成标志：

- canonical entity lookup 可由新 registry 提供
- unresolved review queue 可运行

### 10.2 Phase 2: Claim and Assertion Layer

交付物：

- `claim_keys`
- `claim_relations`
- `assertion_records`
- assertion extraction contract

兼容要求：

- chunk ingest 不变
- `entities` / `entity_relations` 仍可作为 legacy extraction output

完成标志：

- 新 evidence 可生成 claim/assertion truth
- 至少一个高价值 fact family 可走新写路径

### 10.3 Phase 3: Fact State and Policy Layer

交付物：

- `adjudication_policies`
- `fact_states`
- `fact_state_supports`
- `fact_state_conflicts`
- reliability gating

兼容要求：

- old retrieval 不依赖 `fact_states`
- adjudication failure 不影响 ingest durability

完成标志：

- 至少一个 fact family 能稳定产出 `fact_state`
- dispute / provisional / stable 状态可观测

### 10.4 Phase 4: Read Models and Correction Propagation

交付物：

- `snapshot_tokens`
- `profile_views`
- `profile_view_sections`
- `editorial_overlays`
- stale marking / rebuild pipeline
- human correction propagation

兼容要求：

- 旧 profile consumers 如存在，可继续读取 legacy output
- 新 profile view 以 opt-in 方式开放

完成标志：

- profile rebuild 可运行
- manual correction 可触发 stale -> rebuild

### 10.5 Phase 5: Compilation Hardening and Review Operations

交付物：

- compilation observability hardening
- review operations playbook
- profile export / internal delivery path
- stale rebuild stability improvements

兼容要求：

- 不要求开放完整 query/serving interface
- 当前 compilation path 继续保持 internal-first

完成标志：

- profile build / rebuild / review path 稳定
- correction propagation 和 review operations 可运行

### 10.6 Phase 6: Deferred Interface Surface

交付物：

- `understanding_bundle`
- `query_plans`
- `query_plan_steps`
- planner policy validation
- external serving surface if needed

兼容要求：

- 当前 compilation outputs 继续可独立运行
- serving surface 只能建立在稳定 compilation path 之上

完成标志：

- 至少一个 deferred interface contract 可稳定落地
- snapshot pinning 和 guardrails 生效

## 11. Deferred Decisions and Open Questions

final 文档不再删除未决问题，而是显式登记其状态。

### 11.1 Decided in This Version

本版已拍板：

- 五层对象模型
- `fact_state` state machine
- `snapshot_token` 语义版本化
- `editorial_overlay` precedence
- current-phase compilation-first scope

### 11.2 Deferred But Explicit

以下问题仍是 deferred decision，不应被误读为已解决：

- `company_group` 是否始终作为一级 canonical entity type
  - 当前状态：`deferred`
  - 当前处理：允许作为正式 type 使用，但 taxonomy 层级是否永久一级保留，后续再定
- `industry` 与 `concept` 的边界治理
  - 当前状态：`deferred`
  - 当前处理：先允许两类并存，由 taxonomy governance 单独维护边界规则
- high-value publish-gated pool 的范围
  - 当前状态：`deferred`
  - 当前处理：先由运营配置维护，不写死在架构层
- concept / product / supply-chain-role 的层级细则
  - 当前状态：`deferred`
  - 当前处理：另建 taxonomy spec 文档

### 11.3 Required Follow-On Specs

以下内容应在后续独立规格中定义：

- taxonomy governance spec
- fact family catalog
- planner intent catalog
- review operations playbook
- atomic tool contract spec

## 12. Final Freeze

### 12.1 Current-Phase Frozen Contracts

当前阶段冻结以下 contracts：

- `entity`
- `claim_key`
- `claim_relation`
- `assertion_record`
- `fact_state`
- `adjudication_policy`
- `editorial_overlay`
- `snapshot_token`
- `profile_view`

### 12.2 Future-Facing Contracts

以下 contract 保留为 future-compatible design，但不属于当前阶段主交付：

- `understanding_bundle`
- `query_plan`

从本版本开始，后续变更若不触碰以下问题，不再视为架构级变更：

- object boundary
- state machine
- snapshot consistency
- contract failure semantics

后续允许作为 policy tuning 的内容：

- 各 `fact_family` 的默认权重
- gating thresholds
- planner intent class 扩展
- review routing 参数
- source_kind 细分
