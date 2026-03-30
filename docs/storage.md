# iBase Storage Design

日期：2026-03-28  
状态：初稿  
依赖文档：

- [architecture.md](/home/yh/.openclaw/workspace/projects/ibase/docs/architecture.md)
- [domain-model.md](/home/yh/.openclaw/workspace/projects/ibase/docs/domain-model.md)
- [contracts.md](/home/yh/.openclaw/workspace/projects/ibase/docs/contracts.md)

目标：明确 `iBase` 中不同对象应该存放在哪里、为什么这样分层、各层分别承担什么职责，以及在缺失或升级场景下如何保持系统可重建、可查询、可审计

## 1. 文档定位

这份文档回答的是存储分工问题，而不是具体选型教程。

重点不是“用 sqlite 还是用 pgvector”，而是：

- 哪类数据应留在文件系统
- 哪类数据应进入结构化库
- 哪类数据应进入稀疏文本索引
- 哪类数据应进入向量索引
- 哪些对象是 source of truth
- 哪些对象只是 projection

如果这些分工不先定清楚，后面实现很容易走向两个极端：

- 什么都塞进一个数据库
- 什么都丢在文件系统里靠脚本扫描

这两种做法都会让 `iBase` 失去长期可维护性。

## 2. 设计结论先行

`iBase` 不应依赖单一存储承担全部职责。

建议采用四层协作存储：

1. 文件系统层
   - 存 raw source 和大体积 artifact。
2. 结构化元数据层
   - 存 document、artifact、chunk、entity_relation 等可审计对象。
3. 稀疏文本检索层
   - 存适合关键词、FTS、BM25 的 chunk 文本投影。
4. 向量检索层
   - 存 chunk embedding 投影。

一句话概括：

- 文件系统负责“保真”
- 结构化库负责“准”
- 稀疏索引负责“可解释”
- 向量索引负责“广”

## 3. 为什么不能只用单一存储

### 3.1 不能只用文件系统

如果只靠文件系统，会出现：

- 无法高效按 symbol / 时间 / source type 过滤
- 无法稳定表达 relation 和版本
- 无法高效做去重和审计
- 无法为上层输出统一 bundle

### 3.2 不能只用结构化库

如果只靠结构化库做精确过滤，会出现：

- 对正文语义召回能力不足
- 别称、简称、弱提及难以覆盖
- 长文局部提及难以高质量命中

### 3.3 不能只用向量库

如果只靠向量库，会出现：

- 审计和回溯能力弱
- 精确过滤能力弱
- 去重治理成本高
- 引用锚点和版本治理不清晰

### 3.4 不能只用 FTS

如果只靠稀疏检索，会出现：

- 语义改写和隐性提及召回弱
- 口语表达、近义表达覆盖不稳

因此，`iBase` 的正确方向不是单一选型，而是多层协作。

## 4. source of truth 在哪里

这点必须先定死。

### 4.1 原始 truth

以下对象的最底层 truth 在文件系统：

- raw source 文件
- 原始 sidecar 目录
- 大体积 artifact 内容

例如：

- `onepage-stock` markdown
- `paperless` 原始 `pdf/docx/xlsx`
- MinerU `full.md`
- MinerU `content_list.json`
- MinerU `layout.json`
- 原始情报 `json`

### 4.2 系统 truth

以下对象的系统 truth 应在结构化元数据层：

- `document`
- `artifact`
- `extraction_unit` 元信息
- `chunk`
- `entity`
- `entity_relation`

注意：

- 这里说的是“系统里的身份和关系 truth”
- 不是说结构化库要重复保存所有全文内容

### 4.3 projection，不是 truth

以下对象不应被当作事实本体：

- FTS 文本索引
- 向量 embedding
- retrieval hit
- retrieval bundle

它们都可以重建。

## 5. 文件系统层

### 5.1 职责

文件系统层负责存放：

- raw source
- 解析产物 artifact
- 大文本和大文件
- image 等二进制内容

### 5.2 为什么原文应留在文件系统

原因包括：

- 体积大
- 格式异构
- 需要原样保真
- 经常需要回到原文件做重解析
- 不值得把所有大文本原样复制进结构化库

### 5.3 文件系统层的最小要求

至少需要满足：

- 路径稳定
- 可计算 `content_hash`
- 可被结构化元数据引用
- 允许保留多类 artifact 共存

### 5.4 不建议做法

- 把 artifact 全文重复塞进关系库主表
- 让上层应用直接拼接文件路径并自行解析
- 把 preview 文件和主文本 artifact 混成同一角色

## 6. 结构化元数据层

### 6.1 职责

结构化元数据层是 `iBase` 的系统账本。

它负责保存：

- 对象身份
- 对象关系
- 状态
- 版本
- 质量特征
- 审计字段

### 6.2 应存哪些对象

建议至少包括：

- `document`
- `artifact`
- `extraction_unit` 元信息
- `chunk`
- `entity`
- `entity_relation`
- index build status
- ingestion / parsing / chunking job status

### 6.3 extraction_unit 要不要全文入库

建议分情况：

- `extraction_unit` 的身份、结构信息、页码、section path、hash 应入结构化库
- `extraction_unit.text` 是否全文入库，可以按实现阶段分层处理

当前更稳妥的建议是：

- 结构化库至少保留 `text_short` 或摘要片段
- 全量正文优先仍以 artifact 和 chunk 为主

原因：

- unit 层数量可能很大
- unit 是中间层，不一定需要作为主要全文查询对象

### 6.4 chunk 应存哪些内容

`chunk` 在结构化库中应至少保存：

- 身份字段
- 来源字段
- unit 范围
- citation anchor
- 关键结构字段
- 质量特征
- 关系引用

关于 `chunk.text`：

- 推荐保留
- 因为 chunk 是正式检索和引用资产
- 结构化层保留 chunk 文本有利于审计、调试和小规模回放

### 6.5 结构化层的关键价值

没有这一层，系统将失去：

- 身份稳定性
- 版本治理
- 审计能力
- 去重治理
- 精确过滤
- 查询可解释性

## 7. 稀疏文本检索层

### 7.1 职责

这一层负责 chunk 的关键词与 BM25 类检索。

### 7.2 为什么需要独立稀疏层

因为它擅长：

- 精确词项匹配
- 标题命中
- 缩写和别名命中
- 高可解释检索

很多情况下，稀疏召回比向量召回更容易调试和解释。

### 7.3 建议存什么

建议每个 `chunk` 投影至少包括：

- `chunk_id`
- 主文本
- 标题
- `section_path`
- 可选别名展开文本
- source type
- 可过滤元数据

### 7.4 稀疏层不是 source of truth

需要明确：

- 文本索引是 projection
- 可随时重建
- 索引损坏不应影响原始身份层

### 7.5 降级语义

如果稀疏层暂时不可用：

- 系统仍可依赖结构化过滤和向量查询工作
- 但应视为检索质量退化，不应视为理想状态

## 8. 向量检索层

### 8.1 职责

这一层负责：

- 语义召回
- 同义表达召回
- 弱提及召回
- 长文局部语义匹配

### 8.2 应存什么

每个向量 projection 至少应关联：

- `chunk_id`
- embedding vector
- embedding model / version
- `content_hash`

推荐附带：

- `doc_id`
- source type
- 时效性标签

### 8.3 为什么 embedding 不能替代 chunk

因为 embedding：

- 不可直接审计
- 不可直接引用
- 不表达 chunk 边界来源
- 会随模型升级反复变化

所以 embedding 只是 `chunk` 的索引投影，不是独立事实对象。

### 8.4 降级语义

如果向量层不可用：

- 系统仍应能依赖结构化过滤和稀疏检索工作
- 但对弱提及和语义近邻的召回会显著下降

## 9. retrieval_bundle 层是否持久化

### 9.1 设计建议

默认把 `retrieval_bundle` 视为查询结果视图，而不是长期事实层。

因此建议：

- 可以短期缓存
- 可以保存查询日志
- 不应把 bundle 当成长期唯一真相

### 9.2 为什么不应把 bundle 当真相

因为 bundle 会随着以下因素变化：

- 检索策略升级
- rerank 策略升级
- entity relation 升级
- embedding 模型升级
- 新文档增量入库

如果把 bundle 当真相，系统会迅速累积过时结果。

## 10. 推荐的对象落点

这一节给出明确建议。

### 10.1 document

主 truth：

- 结构化元数据层

关联内容：

- `source_path` 指向文件系统

### 10.2 artifact

主 truth：

- 结构化元数据层

原始内容：

- 文件系统层

### 10.3 extraction_unit

主 truth：

- 结构化元数据层中的身份、顺序、页码、section path、hash

正文内容：

- 可选入结构化层
- 但不建议把它当主要检索文本层

### 10.4 chunk

主 truth：

- 结构化元数据层

检索投影：

- 稀疏文本层
- 向量层

### 10.5 entity / entity_relation

主 truth：

- 结构化元数据层

### 10.6 retrieval_query / retrieval_bundle

主 truth：

- 可记录在结构化层或日志层

查询命中：

- 可缓存
- 不要求长期持久化为事实真相

## 11. 存储分层与查询路径

标准查询路径建议如下：

1. 结构化层先做过滤
   - symbol、entity、时间窗、source type、质量阈值。
2. 在候选 chunk 上做稀疏检索和向量召回
3. 对召回结果回到结构化层做去重、关系补全、审计字段补全
4. 输出 bundle

关键点：

- 结构化层不直接替代全文检索
- 稀疏层和向量层不直接替代审计账本

## 12. 对不同资料类型的存储影响

### 12.1 onepage-stock

特点：

- 文档较短
- markdown 结构较清晰

建议：

- raw markdown 保留在文件系统
- `document/artifact/chunk` 元数据入结构化层
- chunk 文本同时投影到稀疏层和向量层

### 12.2 market-intelligence

特点：

- 数量多
- 粒度碎
- 时效性强

建议：

- 强依赖结构化层中的时间、来源、entity relation
- 短文本 chunk 非常适合同时做稀疏和向量索引

### 12.3 paperless

特点：

- 文件大
- 结构复杂
- sidecar 多

建议：

- 原始文件和 sidecar 均保留在文件系统
- 结构化层重点存 artifact 清单、chunk 元数据、页码、section path、quality 特征
- 检索层只吃 chunk，不直接吃整篇 `full.md`

这是最关键的一点：

- 不要让 retrieval 直接扫描大文档文件
- retrieval 只面向 chunk

## 13. 升级与重建策略

### 13.1 哪些内容应支持重建

- `extraction_unit`
- `chunk`
- sparse projection
- vector projection
- `entity_relation`

### 13.2 哪些内容不应轻易重写

- `document.doc_id`
- `artifact.artifact_id`
- 原始文件路径与 hash 记录

### 13.3 重建时的基本原则

- 重建不能破坏 raw source
- 重建不能抹掉旧版本的审计能力
- projection 可以先并行生成，再切换读取侧

## 14. 缺失与降级策略

### 14.1 文件系统完整，索引部分缺失

可以接受，系统应进入降级可用状态：

- 仅结构化过滤
- 部分关键词检索
- 暂无向量召回

### 14.2 文件系统缺失，但结构化层还在

不应视为健康状态。

因为这意味着：

- chunk 虽然还在
- 但原文和 artifact 可能无法回溯
- 审计和重建主链被破坏

### 14.3 向量层缺失

允许降级，但应明确告警。

### 14.4 结构化层缺失

不应继续对外提供正式服务。

原因：

- 无法稳定过滤
- 无法审计
- 无法表达 relation
- 无法确认对象身份

## 15. 当前阶段最值得优先冻结的存储决策

如果后面进入实现，建议先冻结以下决策：

1. raw source 与 artifact 原文保留在文件系统
2. `document/artifact/chunk/entity_relation` 的身份层保留在结构化库
3. `chunk` 是唯一进入检索层的正式文本对象
4. `extraction_unit` 是中间层，不直接作为主要对外查询对象
5. 稀疏索引和向量索引都是 `chunk` 的 projection
6. `retrieval_bundle` 是视图，不是事实层

只要这六条稳定，后面具体用 sqlite、postgres、tantivy、elasticsearch、faiss、pgvector，都会是可替换的实现问题，而不是架构分层问题。

## 16. 一句话结论

`iBase` 的存储设计应坚持“文件系统保真、结构化层控身份和审计、稀疏层做可解释召回、向量层做语义召回”的四层协作模型；其中真正的正式检索对象只有 `chunk`，其余层不是 source of truth，就是为 `chunk` 服务的 projection。
