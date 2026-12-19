# omini 架构方案

版本：0.2。本文描述当前实现边界与仍待建设的目标能力。

## 1. 目标与边界

本架构服务于个人复现项目，目标是跑通一条可追溯的 SQL 评审链路，再复用同一套样本和事件契约扩展资源预测。系统不连接公司 Builder、生产数据库或公司 Mafka，不自动执行 SQL，不自动调整服务器和预算。

第一阶段只建设 Java 业务后端、Python 智能计算服务、PostgreSQL 和最小工作台。工作台由 Java 提供同源静态资源，SQL 操作直接调用 Java API；资源预测由 Python 计算服务提供，仅对本地 Java 工作台来源开放预测 POST。消息事件先定义契约与重放机制，真实 Broker 在需要验证可靠投递时接入；Mafka 只作为需求三的事件流语义。

## 2. 组件与数据所有权

| 组件 | 负责 | 不负责 |
| --- | --- | --- |
| Java / Spring Boot | 工单、业务范围、会话映射、运行状态、人工意见、持久化、对外 API、Outbox | SQL AST 解析、模型推理和数值预测 |
| Python / FastAPI | TiDB Parser 适配、SQL 归一化、规则特征、模型适配、Explain 编排、统计和预测 | 工单终态、人工意见和业务权限事实 |
| Go TiDB Parser CLI | 调用成熟 TiDB Parser，返回语句、AST 摘要和语法错误 | 网络服务、数据库执行、风险结论 |
| PostgreSQL | Java 业务事实、版本、报告，以及按 attempt 隔离的 LangGraph 检查点 | 检查点不代表工单终态，也不替代 Java 业务事实 |
| 事件适配器 | `sql.review.request`、`sql.review.sample`、`resource.event` 的发布、消费、重放 | 不改变 Java 拥有的运行终态 |
| MCP 价格工具 | 查询服务器规格/价格并返回带来源的快照 | 不直接修改 Skill 文件或审批预算 |

TiDB Parser 使用 Go 小型命令行工具封装，Python 通过受控进程调用；它不是常驻业务服务。若本地环境无法稳定构建该工具，必须明确记录降级原因，不能静默替换成正则解析。

## 3. SQL 评审链路

```text
Java 创建工单
  -> sql.review.request
  -> Python LangGraph 读取固定输入快照并载入版本化 Skill
  -> TiDB Parser 拆分/解析/提取 AST 摘要
  -> 归一化与确定性规则
  -> 配置可用时调用一个 OpenAI-compatible 模型输出结构化研判
  -> LangGraph 检查点保存节点状态与工具轨迹
  -> 结构化报告与证据回传 Java
  -> 人工标注/修正
  -> sql.review.sample
```

SQL 归一化首版使用官方 ParseSQL → AST Restore → NormalizeDigest。Restore 结果只作为内存中间值，输出模板由官方 digester 归一化字面量、关键字等。原文保留在工单版本；报告保存各语句模板/指纹和聚合指纹，聚合指纹包含 Parser/归一化版本。模板可能折叠字面量、大小写、提示等差异，只用于统计与召回，不能用于证明语义等价或替代原 SQL 执行。

规则从 AST 提取语句类型、表引用、WHERE 存在性、顶层 OR 的分支结构、有限恒真条件和破坏性 DDL 特征。没有 WHERE 是风险特征，不能等同已证明全表写入；表引用可能含 CTE，尚不做物理表解析。M1 使用 LangGraph StateGraph 编排 Skill、Parser、规则、模型和报告节点。模型默认关闭；按运行保存模型请求意图，只有服务启用并且本次明确请求时才研判。DeepSeek 使用 JSON 对象模式，兼容端点按配置使用 JSON 对象或 JSON Schema。两条路径共用 ModelAssessment 和语句序号校验，不自动切换协议重发。模型不可用或输出非法时保留规则结果并标记降级，所有结果需人工复核。

报告是一次运行的不可变快照，包含解析器/归一化/规则/Skill/模型版本、规范 SQL、模板指纹、0–10 风险等级映射分、人工复核标记、摘要、不确定项、人工复核建议、来源明确的规则与模型 finding、工具轨迹和模型状态。模型输出这些字段受 JSON Schema 限制；规则降级时使用确定性的通用证据边界与复核建议。Java 校验列表边界及模型状态/分析模式/降级标记的一致性，再将最终报告写入 `review_run.report_json`；LangGraph 检查点只保存单次 attempt 的恢复状态，不承担业务终态。检查点包含 Python 执行所需的请求快照，因此会在 PostgreSQL 中再次保存 SQL 与业务上下文；其清理和保留周期跟随本地数据库管理。

人工意见按运行追加到 review_label，原始报告保持不可变。Java 在工单锁内检查版本并处理幂等，统计查询只使用每次运行最新意见。评测脚本独立读取固定真值，调用工单 API 时只提供 SQL 与合成业务说明。

## 4. 资源预测链路

本地版使用 Python 现有依赖与标准库 statistics，直接回放日快照文件。日需求采用同规格等效服务器台数。API 按指定业务过滤并按接收日期重建历史，不从外部读取数据。预测与两条基线在相同可评估日期比较，预算与热备单独计算。解释来自计算结果与固定文案。具体契约见 [接口文档](contracts.md)。

下面是长期目标，持久化资源画像、外部价格工具和模型解读需单独建设。

```text
资源申请/负载/预算/活动/价格事件
  -> resource.event
  -> 业务过滤、幂等、乱序处理
  -> 业务资源记忆与版本化价格快照
  -> 持续值基线、滑动平均、趋势、峰值和规则约束
  -> 预测快照
  -> Agent 生成解释和预警报告
  -> 实际负载回写并滚动回测
```

每个业务拥有独立的数据作用域和 Skill 配置。Skill 是能力、规则和召回入口，事实数据存放在 PostgreSQL；价格查询由 MCP 工具完成，结果先校验来源、时间和单位，再写入 `resource_price_snapshot`。新的 Skill 或规则版本必须经过离线评测和人工发布。

## 5. 事件流设计

逻辑事件流如下，是否由一个 Broker 承载不影响业务契约：

| 流 | 生产者 | 消费者 | 幂等键 |
| --- | --- | --- | --- |
| `sql.review.request` | Java 工单服务 | Python 评审执行器 | `ticket_id + revision_id + run_id` |
| `sql.review.sample` | Python、人工标注服务 | 样本统计、评测和记忆模块 | `sample_id + source_version` |
| `resource.event` | 回放器或 Mafka 适配器 | 资源记忆、预测和预警模块 | `source_id + event_id` |

事件必须带 `event_id`、`schema_version`、业务标识、发生时间、接收时间和来源。消费者按至少一次投递设计，重复消费不重复改变事实；乱序事件按发生时间和版本规则处理，不能用接收顺序覆盖新状态。P0 可用 PostgreSQL Outbox 和本地重放器，P2 再评估 Kafka 兼容 Broker。

执行器以 review_run 为持久任务表。领取与回写显式先锁工单再锁运行；领取使用 SKIP LOCKED，按工单创建顺序选取候选，不保证运行全局 FIFO。事务提交后调用 Python。回写验证运行/追踪/版本/尝试身份、状态和持锁后数据库当前时间；过期按 LEASE_EXPIRED/outcome_unknown 终止，迟到响应只补响应审计，不覆盖已有尝试终态。租约扫描不自动重发。Java 冻结规则、Skill 和模型 profile；Python 只有在模型配置可用并实际调用后才记录模型执行。

## 6. 状态与恢复

评审运行状态为 `QUEUED -> RUNNING -> SUCCEEDED / FAILED / CANCELLED`。外部模型或工具没有确定结果时单独记录 `outcome_unknown`，它不是运行状态，不能直接按失败重发。Java 校验 `run_id`、工单版本、尝试编号和当前状态后才接受 Python 回传；迟到响应不得覆盖取消、旧版本或已完成运行。

LangGraph `thread_id` 使用 Java 生成的 `attempt_token`，同一 token 只能绑定同一份完整请求快照。Python 在 PostgreSQL advisory lock 内读取图状态：已有报告直接返回；存在未完成节点时以相同 `thread_id` 从 checkpoint 续跑；快照不同返回 `ATTEMPT_CONFLICT`。LangGraph 节点重试只对收到 HTTP 429 的模型请求进行一次重试；网络超时、连接中断和 5xx 标记 `OUTCOME_UNKNOWN` 并输出规则降级报告。若进程恰在模型端已处理请求、但本地尚未写入节点 checkpoint 时崩溃，恢复可能重复计费；系统不声称外部调用 exactly-once。Java 当前不会自动重新投递终态未知的 attempt。

M1 对模型请求关闭 ChatOpenAI 内部重试，由 LangGraph `RetryPolicy` 只对 HTTP 429 最多重试一次；单次模型节点有 10 秒上限，模型客户端最多等待 8 秒并为总截止时间预留 2 秒。超时、断连和 5xx 不重发，结果标记为未知并返回规则报告。当前工具轨迹记录最终状态和总耗时，不单独记录每次重试与退避；这项观测能力留待样本评测和可靠性模块确认是否需要扩展。

## 7. 选型与版本策略

| 类别 | 初始选择 | 理由 |
| --- | --- | --- |
| Java | Java 21 LTS、Spring Boot 3.5.4、Spring JDBC | 维护业务状态和事务边界，避免复制 Python 推理逻辑 |
| Python Agent | LangGraph 1.2.16、langgraph-checkpoint-postgres 3.2.0、langchain-openai 1.7.2、psycopg[binary] 3.3.6 | 显式状态图与 PostgreSQL 检查点；沿用成熟 OpenAI-compatible structured output 适配器；依赖由 `scripts/python/dependencies.sh` 管理并锁定 |
| Python 服务 | Python 3.12、FastAPI 0.116.1、Pydantic 2.11.7、httpx 0.28.1、uvicorn 0.35.0 | 服务边界、输入输出校验和本地运行 |
| 数据库 | PostgreSQL 16 | 单一事实源，支持 JSONB、索引和事务 Outbox |
| SQL 解析 | github.com/pingcap/tidb/pkg/parser，v0.0.0-20250731134928-dc2548aac79a，Go 最低 1.22 | 固定 TiDB v8.5.3 发布提交作为本地解析基线，支持 TiDB AST、拆分和规范化；只引入 Parser 子模块，不安装完整 TiDB 服务 |
| 数值计算 | Python 标准库起步，P1/P2 再引入 scikit-learn 固定版本 | 先验证简单基线，避免为名词预装依赖 |
| 消息 | P0 PostgreSQL Outbox + 文件回放；P2 再评估 Kafka 兼容 Broker | 先验证契约、幂等和重放，再承担 Broker 运维成本 |

Java 新增 `spring-boot-starter-jdbc` 与 PostgreSQL JDBC 驱动：前者提供参数化 SQL、连接池和事务管理，后者连接已选定的 PostgreSQL，现有 Web/Validation 依赖无法承担持久化。两者版本由固定的 Spring Boot 3.5.4 BOM 管理。Python 构建使用 hatchling 1.27.0。LangGraph、PostgreSQL 检查点和 ChatOpenAI 是新增长期依赖：项目已有 PostgreSQL，检查点不再引入第二套状态存储；ChatOpenAI 提供 JSON Schema 结构化输出并支持兼容端点，避免手写模型协议与通用 Agent 引擎。默认 profile 为 `disabled`，密钥只通过环境变量传递。将现有锁中的 openai 3.35.1 显式列为直接依赖，用 SDK 的截断与过滤异常类型识别无效输出并记录可用的用量，避免依赖错误消息文本。

P0-2 使用工单、不可变版本、运行和尝试表维护事实。`review_run` 同时是待执行任务的持久记录，当前由 Spring 定时执行器领取；不会重复创建一张无消费者的 Outbox 表。后续接入外部 Broker 时再用同事务 Outbox 保证投递，幂等与状态仍以 Java 业务记录为准。初始 SQL 仅用于空学习库，不包含历史兼容或升级迁移。

## 8. 交付顺序

Parser 新增依赖理由：现有 Java/Python 依赖无法提供 TiDB 原生语法树，使用官方 Go 子模块避免手写 SQL 解析。发布 tag `v8.5.3` 对应提交 `dc2548aac79a712265e831cff2a3a896bc0a5a38`，不是跟随主分支的 latest；Go 模块的伪版本记录该提交时间。该版本作为个人项目兼容基线，不代表最新发布或生产补丁建议。模块原始 go.mod 声明 Go 1.22；后续 CLI API 集成与真实解析验证单独验收。

下载入口为 scripts/parser/dependencies.sh，版本保存在 services/tidb-parser/go.mod，校验和由 Go 写入 go.sum。当前网络优先通过 goproxy.cn 代理下载，保留 Go sumdb 校验，不修改用户全局 Go 配置；可用 GOPROXY 覆盖下载源。模块源码保存在 Go 缓存，不复制进仓库。

1. 固化数据模型、事件 Schema 和 Python 输入输出契约。
2. 建立 scripts、日志和 PostgreSQL 初始建表入口。
3. 实现 TiDB Parser CLI、SQL 归一化和规则证据。
4. 通过 LangGraph 完成 SQL Review Agent 纵向链路、检查点和受控恢复。
5. 增加 Explain、人工修正、样本评测和 Outbox/回放，再实现资源事件与预测。
