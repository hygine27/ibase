# iBase Retrieval Design

日期：2026-03-28  
状态：建议定版  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)
- [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)
- [storage.md](/home/yh/.openclaw/workspace/projects/ibase/docs/storage.md)

目标：定义 `iBase` 中 retrieval 的职责、查询对象、混合召回流程、去重与重排逻辑，以及面向上层应用输出 `retrieval_bundle` 的标准方式

## 1. 文档定位

这份文档回答的是：

- `iBase` 到底检索什么
- 检索时先做什么，后做什么
- 为什么要 hybrid retrieval
- 如何把召回结果组织成可直接给上层消费的 bundle

它不回答：

- 最终 writer prompt 怎么写
- 公司卡章节如何组织
- 最终业务结论如何成文

这些都属于上层应用。

## 2. retrieval 的职责边界

`iBase retrieval` 的职责是：

- 接收标准化查询
- 在 `chunk` 层做过滤、召回、去重、重排
- 输出带引用锚点和召回解释的 `retrieval_bundle`

`iBase retrieval` 不负责：

- 生成 summary 代替证据层
- 直接产出最终公司卡文案
- 替上层做最终业务判断

一句话说，retrieval 负责“找对证据并组织好”，不负责“替业务下结论”。

## 3. retrieval 的基本判断

### 3.1 正式检索对象永远是 chunk

`iBase` 的正式检索对象必须是 `chunk`，而不是：

- raw 文档全文
- preview summary
- generated note
- 某个上层应用的私有中间产物

原因是：

- `chunk` 是唯一同时具备可引用、可过滤、可排序、可投影、可回溯特性的对象

### 3.2 retrieval 不等于向量搜索

retrieval 不是“查一下向量库然后返回 top k”。

完整 retrieval 至少应包括：

- query normalization
- structured filtering
- sparse retrieval
- vector retrieval
- candidate merge
- dedupe
- rerank
- bundle assembly

### 3.3 retrieval 输出不是命中列表，而是 bundle

如果 retrieval 只返回一串 chunk 列表，上层应用还得自己做：

- 去重
- 分组
- 代表证据挑选
- facts 汇总
- 召回解释整理

这会导致上层应用重新长出一套 retrieval 逻辑。

因此 `iBase` 的标准输出应是 `retrieval_bundle`。

## 4. retrieval 输入：retrieval_query

### 4.1 查询不应只是文本字符串

对 `iBase` 来说，查询不能只是一句自然语言。

更合理的做法是将其标准化为 `retrieval_query`，至少支持以下维度：

- `query_id`
- `caller_id`
- `session_id`
- `bundle_type`
- target entities
- canonical symbols
- keywords
- source types
- time range
- top k
- rerank policy

### 4.2 推荐的查询类型

初始建议至少支持：

- `company_profile`
- `theme_research`
- `event_review`
- `document_lookup`
- `ad_hoc_search`

### 4.3 查询标准化的目标

查询标准化至少要解决三件事：

- 把目标实体归一化
- 把过滤条件显式化
- 把召回目标从“找文档”转换成“找 chunk”

## 5. retrieval 主链

建议 retrieval 主链按以下顺序执行：

1. query normalization
2. payload filtering + hybrid retrieval
3. PG authority backfill
4. optional memory sidecar enrichment
5. candidate merge
6. dedupe
7. rerank
8. bundle assembly + audit write

这个顺序的核心逻辑是：

- 先缩小候选空间
- 再扩大召回覆盖
- 最后压缩成高质量证据包

### 5.1 当前冻结的默认在线路径

第一阶段默认在线路径固定为：

1. `IB-GW` 接收标准化 `retrieval_query`
2. `IB-GW` 调 `IB-QD` 做 `Qdrant-first` payload filtering + hybrid retrieval
3. `IB-QD` 返回候选 `chunk_id` 与检索分数信号
4. `IB-GW` 回 `IB-PG` 按 `chunk_id` 补权威元数据与 citation
5. `IB-GW` 按需要查询 `IB-MEM`
6. `IB-GW` 组装 `retrieval_bundle`

冻结边界：

- 所有在线 evidence 查询默认强制附带 `is_active = true`
- `IB-MEM` 只是可选 sidecar enrichment，不是 evidence authority
- `IB-MEM` 不可用时，不得改变 evidence 主链成功语义
- `PG-first` 只作为例外策略保留，不作为默认在线路径

## 6. 第一步：query normalization

### 6.1 输入

输入可能来自：

- symbol
- 公司名
- 概念名
- 行业 ID
- 关键词
- 时间窗
- source type 限定

### 6.2 输出

输出应是标准化 `retrieval_query`，其中尽量明确：

- `target_entity_ids`
- `canonical_symbols`
- `keywords`
- `time_range`
- `source_types`
- `bundle_type`

### 6.3 为什么这一步不能跳过

如果直接拿上层原始输入进检索层，会导致：

- 别称和简称处理不统一
- 不同上层应用传同样语义却走出不同检索路径
- 日志和回放不可解释

## 7. 第二步：candidate scope building

### 7.1 目的

在真正召回前，先用结构化层建立 payload filter 与候选范围。

### 7.2 结构化过滤建议

建议优先利用以下维度过滤：

- entity relation
- source type
- 时间窗
- 文档状态
- chunk 状态
- 质量阈值

### 7.3 为什么先做 scope

因为不先缩小候选空间，会出现：

- 噪音太大
- 召回成本高
- 长文局部弱提及把大量无关 chunk 带进来

### 7.4 scope building 的输出

输出不是最终结果，而是：

- 用于 `IB-QD` 的 payload filter
- 候选 `chunk_id` 集合
- 候选文档集合
- 用于后续 sparse / vector retrieval 的过滤上下文

## 8. 第三步：sparse retrieval

### 8.1 作用

稀疏检索负责：

- 精确命中
- 标题命中
- 关键词命中
- 高可解释候选召回

### 8.2 典型有效场景

- 用户给了明确公司名或 symbol
- 原文正文直接提及目标实体
- 标题和 section path 本身就有很强信息量

### 8.3 稀疏检索的价值

它最大的价值不是“总是最强”，而是：

- 可解释
- 可调试
- 对精确词项很稳

## 9. 第四步：vector retrieval

### 9.1 作用

向量检索负责补充：

- 近义表达
- 弱提及
- 别称改写
- 长文中局部相关但词面不强的 chunk

### 9.2 典型有效场景

- 研报中没有直接写全称，只写了产品、客户、细分环节
- market-intel 中使用简称、口语化表达
- onepage 中出现表述改写而非查询原词

### 9.3 向量检索的边界

向量检索不应单独决定最终结果，因为：

- 它不够可解释
- 容易带入语义近但业务上不相关的噪音

因此它应作为 hybrid retrieval 的一部分，而不是唯一入口。

## 10. 第五步：candidate merge

### 10.1 为什么要单独 merge

sparse 和 vector 检索会召回不同类型的候选。

如果不单独 merge，会出现：

- 同一 chunk 重复出现
- 只保留一边得分，丢掉另一边信号
- 难以做后续统一 rerank

### 10.2 merge 后的候选对象建议包含

- `chunk_id`
- sparse score
- vector score
- structured prior
- match reasons
- source type
- entity relation signals

### 10.3 merge 的核心原则

- 以 `chunk_id` 为主键合并
- 保留不同召回通道的得分和原因
- 不在 merge 阶段直接做最终裁决

## 11. 第六步：dedupe

### 11.1 为什么 dedupe 是独立步骤

在投资研究资料里，重复内容非常常见：

- 同一段观点被多份快讯重复转写
- 同一研报不同版本高度相似
- 同一 onepage 在相邻版本中大段重复

如果不单独做 dedupe，会导致：

- top k 被重复证据占满
- bundle 看起来“证据很多”，其实只是重复抄写

### 11.2 dedupe 的对象

建议主要在 chunk 层 dedupe，而不是在文档层粗暴 dedupe。

因为：

- 同一文档中的不同 chunk 可能都有效
- 不同文档中的某些 chunk 可能是重复，而其他 chunk 不是

### 11.3 dedupe 信号

建议至少考虑：

- exact fingerprint
- near duplicate fingerprint
- 相同 citation 区域
- 相同来源不同版本
- 文本相似度

### 11.4 dedupe 输出

dedupe 后建议保留：

- dedupe group
- representative chunk
- 被折叠 chunk 列表

这样上层仍可追踪被折叠证据，而不是完全丢失。

## 12. 第七步：rerank

### 12.1 rerank 的目标

rerank 不只是按召回分数重新排序，而是要排序“对当前查询最有用的证据”。

### 12.2 rerank 应考虑的信号

建议至少考虑：

- structured prior
  - 是否强相关 entity、是否主资料源、是否处于时间窗内。
- sparse score
- vector score
- source quality
- freshness
- entity density
- numeric density
- 标题和 section 权重
- OCR 噪音惩罚
- dedupe 代表性

### 12.3 不建议的做法

- 只按向量分数排序
- 只按最新时间排序
- 只按 source 优先级排序

这些单一排序都不够稳。

### 12.4 rerank 的目标结果

理想输出不是“全局最像的 chunk”，而是：

- 强相关
- 信息密度高
- 引用清晰
- 彼此互补
- 噪音低

## 13. 第八步：bundle assembly

### 13.1 为什么最后一步必须是 assembly

因为上层真正需要的不是原始排名列表，而是一个可直接消费的证据包。

### 13.2 bundle 应至少包含什么

建议至少包含：

- `query_id`
- `bundle_type`
- `query_snapshot`
- `hits`
- `representative_chunks`
- 每个代表 chunk 的 citation anchor
- `linked_facts`
- `coverage_summary`
- `warnings`
- `generated_at`
- `generator_version`

### 13.3 representative_chunks 的意义

`hits` 可以完整保留排名信息。

但上层通常还需要一组“最值得送给 writer 的代表证据”。

因此 bundle 中应显式区分：

- 全量命中列表
- 代表证据列表

### 13.4 coverage_summary 的作用

它不是业务结论，而是帮助上层理解当前证据分布，例如：

- 来自哪些 source type
- 覆盖了哪些时间范围
- 是否偏向某单一来源
- 是否缺少深度资料或缺少近期资料

第一阶段最小结构冻结为：

- `source_type_counts`
- `time_range_covered`
- `result_count`

空结果时：

- `source_type_counts = {}`
- `time_range_covered.min_published_at = null`
- `time_range_covered.max_published_at = null`
- `result_count = 0`

### 13.5 assembly 后的 audit 写入

`retrieval_bundle` 成功组装后，`IB-GW` 必须写入查询审计。

冻结规则：

- 查询开始时先写一条 `retrieval_queries`
  - `status = 'failed'`
  - `hit_count = 0`
  - `completed_at = null`
- 查询成功后：
  - 在同一个 audit transaction 内
  - 同时更新 `retrieval_queries`
  - 并 upsert `retrieval_hits`
- 成功终态写入：
  - `status = 'succeeded'` 或 `status = 'empty'`
  - `hit_count`
  - `coverage_summary`
  - `warnings`
  - `completed_at`
- 查询失败时：
  - 更新同一条 `retrieval_queries`
  - `status = 'failed'`
  - 写入 `warnings`
  - 写入 `completed_at`
  - 不写 `retrieval_hits`

## 14. 针对不同 bundle_type 的策略差异

### 14.1 company_profile

特点：

- 既需要稳定底座信息
- 又需要近期增量信息

建议：

- onepage-stock 权重较高
- paperless 中与目标公司强相关 chunk 权重较高
- market-intelligence 用于补近期变化

### 14.2 theme_research

特点：

- 更关注主题覆盖和多实体关联

建议：

- 适当放宽单一公司过滤
- 增强 concept / theme relation 权重
- 强调多来源覆盖

### 14.3 event_review

特点：

- 更强调时间窗和事件聚焦

建议：

- 时间过滤更强
- market-intelligence 和近期 paperless 权重提升
- 历史 onepage 作为背景资料而不是主证据

## 15. 质量控制与告警

### 15.1 retrieval 不是只有“有结果”或“没结果”

还应区分：

- 结果足够好
- 结果勉强可用
- 结果明显偏斜

### 15.2 第一阶段冻结的告警信号

- `qdrant_unavailable`
  - `IB-QD` 请求超时、报错，或明确进入降级路径
- `no_active_chunks`
  - 强制 `is_active = true` 过滤后，最终命中集为空
- `low_quality_results`
  - 最终命中集非空
  - 且参与计算的命中里，所有 `quality_score < 0.40`
  - `quality_score = null` 视为未知质量，不纳入计算
- `single_source_dominance`
  - 最终命中集数量 `>= 5`
  - 且同一 `source_type` 占比 `>= 0.80`

### 15.3 为什么 warnings 要进入 bundle

因为上层应用需要知道：

- 是“证据本来就少”
- 还是“检索质量当前退化”

否则上层会把系统缺陷误当成事实缺失。

## 16. 空结果语义

空结果不应被视为异常。

标准空结果 bundle 应至少包含：

- 合法 `query_snapshot`
- 空 `hits`
- 空 `coverage_summary`
- 空 `representative_chunks`
- 解释性 `warnings`

例如：

- 未命中目标公司相关 chunk
- 时间窗过窄
- 指定 source type 下无可用文档

## 17. 评估视角

后续 retrieval 评估至少可以从四个角度做：

- 覆盖率
  - 目标资料是否被召回。
- 纯度
  - 前几条是否被噪音和重复占满。
- 可解释性
  - 能否说明为什么召回。
- 可引用性
  - 命中结果是否都能回到稳定 citation anchor。

这也解释了为什么 retrieval 设计不能只盯着 recall 或 embedding。

## 18. 当前阶段最值得优先冻结的 retrieval 决策

建议先冻结以下决策：

1. 正式检索对象是 `chunk`
2. 默认在线路径是 `Qdrant-first + PG authority backfill`
3. evidence 查询强制附带 `is_active = true`
4. retrieval 采用 sparse + vector 的 hybrid 模式
5. dedupe 是独立步骤，不合并到 rerank 里含糊处理
6. 标准输出是 `retrieval_bundle`，不是原始命中列表
7. bundle 必须带权威 citation、coverage_summary、warnings
7. 空结果 bundle 也是成功结果

只要这几条稳定，后续 rerank 算法、embedding 模型、索引组件都可以持续迭代，而不会破坏上层接口。

## 19. 一句话结论

`iBase retrieval` 的本质不是“查一下向量库”，而是围绕 `chunk` 做“结构化过滤 + 稀疏召回 + 向量召回 + 去重 + 重排 + bundle 输出”的完整证据组织流程；只有这样，上层应用拿到的才不是一堆松散命中，而是一份真正可消费、可解释、可引用的 evidence bundle。
