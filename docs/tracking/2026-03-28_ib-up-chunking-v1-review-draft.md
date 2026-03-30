# IB-UP Chunking v1 Review Draft

日期：2026-03-28  
状态：待 Claude review  
模块：`IB-UP`  
目的：单独冻结 `IB-UP` 如何从 `artifact_extraction manifest` 生成稳定、可回溯、可重建的 `chunk_record[]`

## 1. 文档定位

这份文档只讨论一件事：

- `IB-UP` 如何做 chunking

它不回答：

- `IB-GW` 如何落库
- `IB-PG` schema 如何设计
- `IB-QD` collection 如何建
- `IB-JR` 如何异步刷 Qdrant

职责边界先写清楚：

- `IB-UP`
  - 负责 `manifest -> chunk_record[]`
  - 负责边界判定、chunk 组装、`chunk_type` 判定、`chunk_id` 生成
- `IB-GW`
  - 不负责“怎么切”
  - 只负责一致性校验、幂等 upsert、`citation_anchor` 重生成与落库
- `IB-PG`
  - 只保存正式 `chunk` 事实
- `IB-JR`
  - 只把正式 `chunk` 投影到 Qdrant

一句话：

- chunking 的主职责属于 `IB-UP`
- `IB-GW` 不应偷偷内置一套自己的切块逻辑

## 2. 设计基线

这版 `IB-UP` chunking v1 直接按当前最佳实践组合实现：

- Unstructured 官方 chunking
  - `by_title` 强调 section boundary 优先
  - `Table` 单独处理
  - 同时使用 soft / hard character limit
  - 参考：<https://docs.unstructured.io/open-source/core-functionality/chunking>
- LangChain 官方 text splitters
  - `MarkdownHeaderTextSplitter` / `MarkdownTextSplitter` 强调标题边界
  - `RecursiveCharacterTextSplitter` 作为长度兜底
  - 参考：<https://api.python.langchain.com/en/latest/markdown/langchain_text_splitters.markdown.MarkdownHeaderTextSplitter.html>
  - 参考：<https://api.python.langchain.com/en/latest/text_splitters/character/langchain_text_splitters.character.RecursiveCharacterTextSplitter.html>
- LlamaIndex 官方 node parsers
  - `SentenceSplitter` 强调不要切碎句子
  - `SemanticSplitterNodeParser` 强调语义分段
  - 参考：<https://docs.llamaindex.ai/en/v0.9.48/api/llama_index.node_parser.SentenceSplitter.html>
  - 参考：<https://docs.llamaindex.ai/en/v0.12.15/api_reference/node_parsers/semantic_splitter/>
- Chonkie
  - 面向 RAG 的轻量 chunking 库
  - 提供 token-aware / sentence / semantic / SDPM 等多种 chunking 策略
  - 对我们当前最有价值的是 token-aware 长度控制与轻量实现
  - 参考：<https://github.com/bhavnicksm/chonkie>

但 `iBase` 不直接采用这些库的默认“整篇文本 splitter 输出”作为正式事实层，原因是：

- 我们的 `chunk` 不是临时 LLM context，而是正式 evidence object
- `chunk_id` 必须稳定
- `citation_anchor` 必须稳定回到 `unit ordinal range`
- 语义 splitter 往往依赖 embedding / sentence boundary，结果不够稳定，不适合作为正式身份生成规则

因此 `IB-UP` 当前冻结方案是：

- 正式身份生成采用 deterministic structural chunking
- 长度控制当前就采用 token-aware 方案
- 结构边界优先于长度边界
- `chunk_id` 的正式身份生成仍以结构边界为主，而不是以 embedding-driven semantic boundary 为主
- Chonkie 是当前推荐的 token-aware 实现基线，除非实现中验证存在明显问题，否则不再退回字符数主导方案

## 3. 当前必须冻结的五条原则

1. `chunk` 只能由连续 `unit_ordinal` range 构成
2. `chunk` 不允许切 `unit` 内部
3. `table` 默认单独成块
4. 不跨 `section_path` 合并
5. 长度规则只是兜底，不能凌驾于结构边界之上

尤其第 2 条必须写死：

- 当前正式引用锚点是：
  - `extraction_id`
  - `unit_start_ordinal`
  - `unit_end_ordinal`
- 如果 chunking 阶段切 `unit` 内部，但 citation model 又没有 `char_start/char_end` 一类更细锚点，正式 chunk 将不再可稳定回溯

因此当前明确规定：

- `IB-UP` 只能组合 whole units
- 不做 unit 内部字符串级切分
- 如果单个 unit 过长，应回到 extraction 层细化 unit，而不是在 chunking 层硬切

## 4. 输入 Contract

`IB-UP` chunking 的输入对象是：

- 一个已发布的 `artifact_extraction`
- 对应的 manifest 文件
- manifest 中按 `unit_ordinal asc` 排序的 `unit[]`

每个 unit 至少必须包含：

- `unit_ordinal`
- `unit_type`
- `section_path`
- `text`
- `page_start`
- `page_end`
- `char_count`
- `token_estimate`
- `content_hash`

并且：

- `unit_ordinal` 必须从 `0` 开始连续
- 一个 chunk 只允许引用一个 `extraction_id`
- `IB-UP` 必须按 `unit_ordinal` 顺序遍历，不允许乱序拼块
- 进入状态机前必须校验本次输入只对应一个 `extraction_id`
  - 若调用方把不同 `extraction_id` 的 unit 混在一起传入，按 hard failure 处理
  - 不允许降级继续切块

## 5. 输出 Contract

`IB-UP` 输出的是标准化 `chunk_record[]`，至少包含：

- `chunk_id`
- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_type`
- `chunk_version`
- `extraction_version`
- `source_type`
- `title`
- `section_path`
- `text`
- `text_short`
- `page_start`
- `page_end`
- `order_index`
- `unit_start_ordinal`
- `unit_end_ordinal`
- `content_hash`
- `char_count`
- `token_estimate`
- `published_at`
- `chunk_metadata`

其中：

- `citation_anchor` 不作为 `IB-UP` 的权威输入字段
- `IB-GW` 应根据结构列在落库事务内重生成 `citation_anchor`

## 6. 边界规则

当前方案不采用“整篇文本先做通用 token 滑窗，再回填 metadata”的思路。

正确顺序应是：

1. 先识别硬边界
2. 再识别软边界
3. 最后才用长度阈值兜底

### 6.1 硬边界

出现以下情况，必须收束当前 chunk：

- `section_path` 变化
- 当前 unit 为 `table`
- 当前 unit 为明确的新标题 / 新 section 起点
- 页码明显跳跃
  - 例如前一个 unit `page_end = 5`，下一个 `page_start = 8`

### 6.2 软边界

出现以下情况，优先考虑收束，但允许继续合并：

- 当前块已达到目标长度
- 当前块已经形成一个完整局部主题
- 下一 unit 虽仍在同 section，但明显进入新子话题

### 6.3 长度阈值

当前长度控制直接采用 token-aware 方案，字符数只保留为观测指标，不再作为主判定标准。

工程目标：

- 单个 chunk 常态长度：`512 ~ 768 tokens`
- 软下限：`~120 tokens`
- 软上限：`~900 tokens`
- 硬上限：`~1200 tokens`

含义如下：

- 少于 `~120 tokens` 的 prose block，通常太碎，优先与同 section 相邻 block 合并
- 超过 `~768 tokens` 后，优先在现有结构边界处收束
- 超过 `~900 tokens` 后，默认不再继续并入新的相邻 unit，优先在当前结构边界处收束
- 超过 `~1200 tokens` 后，视为硬超限：
  - 若当前 section 内存在更细的 unit 边界可供收束，则必须在最近可接受边界处拆开
  - 若超限来自单个 unit 本身，则仍不允许 unit 内切分，只能保留为单个超长 chunk，并在质量日志中打标
- 如果单个 unit 本身已经明显超长：
  - 当前方案不在 chunking 层硬切
  - 记为 extraction 粒度问题，回 extraction 层解决

实现要求：

- token 计算必须与当前选定的 embedding / rerank tokenizer 对齐
- 当前推荐优先采用 Chonkie 或等价 token-aware splitter 作为长度预算器
- 但 token-aware 只参与长度控制，不参与正式 identity 的语义边界判定
- 上述 token 阈值与当前 embedding / rerank 模型的最大输入长度强绑定
- 一旦更换 embedding 模型、rerank 模型或其 tokenizer，必须重新评估这组阈值，不能机械沿用

字符数只用于观测：

- 中文研报正文通常可粗略近似为 `1 token ≈ 1.5 ~ 2.5 字符`
- 表格、数字密集段落、英文混排段落偏差更大
- 因此日志中仍建议同时记录 `char_count` 与 `token_estimate`

## 7. `unit_type -> chunk_type` 判定

v1 采用下面的保守映射：

- `section`
  - 一个 section / subsection 内的完整局部语义块
- `paragraph_group`
  - 普通正文段落组合
- `bullet_list`
  - 列表型内容，保留原子性
- `table`
  - 表格块，默认单独成块
- `caption`
  - 独立存在且有检索意义的图表说明
- `mixed`
  - 为满足最小长度而合并的异构小块，作为兜底类型

默认优先级：

- `table`
- `bullet_list`
- `section` / `paragraph_group`
- `caption`
- `mixed`

`mixed` 不是常态类型，只能作为兜底。

多 unit 合并时，必须补一个正式规则，否则 `chunk_type` 会漂：

- 若一个 chunk 只包含单一语义主类型：
  - `table` chunk 保持 `table`
  - 纯 prose chunk 保持 `section` 或 `paragraph_group`
  - 纯列表 chunk 保持 `bullet_list`
  - 独立 caption chunk 保持 `caption`
- 若一个 chunk 合并了两种及以上不同主类型：
  - 一律标记为 `mixed`

这里的“主类型”按以下方式判断：

- `caption` 并入 `table` 后，不额外引入第二主类型
  - 也就是说：`table + caption` 仍记为 `table`
- `metadata_block` 进入 metadata 时，不参与 `chunk_type` 判定
- `paragraph_group + bullet_list`
  - 视为两种主类型
  - 合并后统一记为 `mixed`

这条规则冻结后，`chunk_type` 才能作为稳定的 `chunk_id` 输入。

## 8. 特殊 Unit 处理规则

### 8.1 `table`

- 总是先收束当前 prose chunk
- table 单独成 `table` chunk
- 不与大段正文直接混合

### 8.2 `caption`

- 若 caption 紧邻 `table` 且明显是表 / 图说明：
  - 优先并入该 `table` chunk
- 若 caption 独立存在且文本本身有检索意义：
  - 单独作为 `caption` chunk
- 若 caption 只是“图 1”“表 2”这类弱语义文本：
  - 不单独成正式 chunk
  - 进入相邻 chunk 的 metadata

当前对“有检索意义”的判定先给出可操作标准，避免实现漂移：

- caption 满足以下条件之一，可视为“有检索意义”，允许突破软下限单独成块：
  - 中文 / CJK 为主的 caption：
    - 文本长度 `>= 30` 字
    - 且满足以下之一：
      - 包含数字
      - 命中实体 mention
      - 包含结论性提示词
    - 中文结论性提示词示例：
      - `同比`、`环比`、`增长`、`下降`、`提升`、`承压`、`恢复`、`盈利`、`销量`
  - 英文或英文混排 caption：
    - `token_estimate >= 20`
    - 且满足以下之一：
      - 包含数字
      - 命中实体 mention
  - 英文路径当前不依赖中文结论性提示词列表
  - 若后续需要英文 conclusion cue，可单独维护英文 cue list，但不影响当前冻结规则
- 若不满足上述条件，则默认不单独成正式 chunk，而是并入相邻结构块或进入 metadata

### 8.3 `bullet_list`

- 尽量保留原子性
- 不拆散同一列表
- 过短时允许和同 section 的引导段合并

### 8.4 `metadata_block`

- 默认不进入正式 evidence 主链
- 如果只是来源、作者、发布日期、标签：
  - 进入文档 metadata 或 chunk metadata
- 只有当它本身包含 substantive 正文内容时，才允许进入正式 chunk

## 9. `IB-UP` Chunking 状态机

当前方案推荐实现为 deterministic 状态机，而不是纯函数式“全文切一遍”。

维护的运行状态至少包括：

- `current_chunk_units`
- `current_token_count`
- `current_char_count`
- `current_section_path`
- `current_page_start`
- `current_page_end`

推荐流程：

1. 先校验输入 `unit[]` 的 `extraction_id` 一致
   - 若存在多个 `extraction_id`，立即 hard fail
2. 按 `unit_ordinal asc` 遍历 units
3. 若当前 unit 自身的 `token_estimate` 已超过硬上限：
   - 若当前块非空，先收束当前块
   - 不允许 unit 内切分
   - 直接把该 unit 作为单个超长 chunk 输出
   - 记录质量标记
   - 继续处理下一个 unit
4. 若 unit 为空白、纯装饰或只含弱语义占位：
   - 跳过，或只进入 metadata
5. 若 unit 为 `table`：
   - 先收束当前 chunk
   - 输出一个独立 `table` chunk
   - 再继续
6. 若 `section_path` 变化：
   - 收束当前 chunk
   - 以新 section 开始累计
7. 若当前块为空：
   - 直接把 unit 放入当前块
8. 若加入当前 unit 后 `current_token_count + unit.token_estimate` 仍处于目标长度内：
   - 继续累计
9. 若加入后超过目标长度、但尚未超过软上限：
   - 直接按第 6.2 节的软边界条件判断
   - 若当前 unit 的加入已经触发任意一条软边界条件：
     - 优先收束当前块
     - 当前 unit 作为新块起点
   - 若尚未触发第 6.2 节的软边界条件：
     - 允许继续累计，直到后续某个 unit 触发软边界或当前块触发软上限
10. 若加入后超过软上限：
    - 先收束当前块
    - 当前 unit 作为新块起点
11. 遍历结束后：
    - 收束最后一个 chunk

长度判定的权威字段明确为：

- 主判定：`current_token_count`
- 辅助观测：`current_char_count`

也就是说：

- 第 8、9 步的目标区间 / 过渡区判断以 token 数为准
- 第 10 步的软上限处理也以 token 数为准
- `char_count` 只用于日志、调参和质量观测，不参与正式边界决定

这套状态机的目标不是“块尽量大”，而是：

- 边界稳定
- 引用稳定
- 重跑稳定

## 10. 按 Source Type 的预设策略

`IB-UP` 不能完全 source-agnostic，必须在统一框架下做 source-aware 策略。

### 10.1 `onepage_stock` / `onepage_industry`

- 以 markdown heading 为主边界
- section 适中则整段输出 `section`
- 过长再拆成 `paragraph_group`
- 列表保留为 `bullet_list`
- 表格独立为 `table`

### 10.2 `market_intelligence`

- 不要切太碎
- 整条正文较短时，允许整条成为一个 chunk
- 较长时再按段落组切
- 时间、来源等头部信息优先进 metadata，不单独成 chunk

这里补一个明确例外：

- `market_intelligence` 允许“整条成块”突破一般软下限
- 也就是说：
  - 不受一般软下限约束
  - 不受一般软上限约束
  - 但仍受 `~1200 tokens` 的硬上限约束
- 原因是这类资料大量存在 `100 ~ 300` 字的完整短快讯，强行按一般软下限过滤会错误地丢掉完整语义单元
- 若单条 `market_intelligence` 已超过硬上限：
  - 不再视为“整条成块”
  - 改按段落组或显式结构边界切开

### 10.3 `paperless`

- 严格依赖 MinerU 恢复的 `section_path`
- 不跨 section 合并
- prose 在 subsection 内累计成 `section` 或 `paragraph_group`
- table 独立
- caption 优先并入 table
- 若单个 prose unit 超长，回 extraction 层而不是在 chunking 层硬切

### 10.4 `reference`

- 采用 onepage 系列的保守规则
- 偏背景资料，优先稳定性，不追求过细颗粒度

## 11. `chunk_id` 生成规则

`chunk_id` 必须绑定结构身份，而不是只绑定正文 hash。

推荐输入：

- `source_type`
- `doc_id`
- `artifact_id`
- `extraction_id`
- `chunk_version`
- `unit_start_ordinal`
- `unit_end_ordinal`
- `chunk_type`

建议规则：

```text
chunk_id = stable_hash(
  source_type,
  doc_id,
  artifact_id,
  extraction_id,
  chunk_version,
  unit_start_ordinal,
  unit_end_ordinal,
  chunk_type
)
```

这样可以保证：

- `source_type` 作为 namespace 前缀，提升可调试性和运维可读性
- 同一 unit range 在同一 `chunk_version` 下重跑幂等
- chunking 规则升级时，通过变更 `chunk_version` 生成新身份
- 不会因为轻微文本清洗差异导致 ID 漂移

## 12. 当前明确不做什么

`IB-UP` chunking 当前明确不做：

- 不做 semantic splitter 驱动的正式 chunk 身份生成
- 不做 unit 内字符串切分
- 不做跨 section 合并以追求更大 chunk
- 不为了单一消费者重写 chunk 规则
- 不让 preview summary 反向决定正式 chunk 边界

## 13. Review 重点

这份设计提交 Claude review 时，建议重点审以下问题：

1. `chunk` 是否应该允许 unit 内切分
2. `table/caption/metadata_block` 的处理是否足够稳定
3. `512~768 tokens / soft 120 / soft 900` 这组阈值是否过于保守或激进
4. `market_intelligence` 的整条成块例外是否足够清晰
5. `chunk_id` 已纳入 `source_type` namespace 后，结构身份是否足够稳定

当前判断：

- 这版足够进入 review
- 但还不应直接并入最终 `contracts.md`
- 应先由 Claude 做一轮严格 review，再决定是否 freeze
