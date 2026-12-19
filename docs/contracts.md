# omini P0 契约

版本 0.3。本文定义本地演示版本的接口与数据边界。

## 1. 本地身份和边界

Java 监听 `127.0.0.1:8080`，业务固定为 `demo`，操作者固定为 `local-demo`。服务端决定身份，不接受请求通过业务或操作者字段切换范围；响应包含 `X-Omini-Identity-Mode: local-demo`。这是单业务本地演示，尚未完成多业务鉴权验收。

SQL 保存在不可变版本中，最大 100000 字符；`businessContext` 必须显式提供，允许空字符串，最多 4000 字符。方言固定 `tidb`，目标环境固定 `isolated`。未知请求字段报错。对外 Java API 使用 camelCase，Python 内部接口使用 snake_case，后续适配器负责明确映射。

## 2. 已编码的 Java API

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| POST | `/api/review-tickets` | 幂等创建工单及首个版本，返回工单 |
| GET | `/api/review-tickets` | 工单列表 |
| GET | `/api/review-tickets/{ticketId}` | 工单及当前版本 ID |
| POST | `/api/review-tickets/{ticketId}/revisions` | 保存新版本并取消旧版本活动运行 |
| GET | `/api/review-tickets/{ticketId}/revisions` | 版本历史 |
| GET | `/api/review-tickets/{ticketId}/revisions/{revisionId}` | 原 SQL、业务上下文和版本信息 |
| POST | `/api/review-tickets/{ticketId}/runs` | 持久化待执行评审，HTTP 202 |
| GET | `/api/review-tickets/{ticketId}/runs` | 评审历史 |
| GET | `/api/review-runs/{runId}` | 运行状态及取消原因 |
| POST | `/api/review-runs/{runId}/cancel` | 幂等取消活动运行 |

列表统一使用 `limit`（默认 20，范围 1–100）和 `offset`（默认 0，非负），按时间或版本倒序。查询不存在或不在当前范围内的记录返回 404。

创建、修改版本和启动评审要求 `Idempotency-Key`，长度 1–128，只允许不含空白的可打印 ASCII 字符。创建工单返回 HTTP 200；重放创建请求返回该工单的当前信息。版本修改返回新建或重放的版本。取消返回 HTTP 200。

创建示例：

```json
{"sqlText":"UPDATE orders SET status = 'paid' WHERE id = 1","businessContext":"合成订单样本"}
```

修改示例（UUID 用实际返回值替换）：

```json
{
  "expectedRevisionId":"11111111-1111-4111-8111-111111111111",
  "sqlText":"UPDATE orders SET status = 'paid' WHERE id = 2",
  "businessContext":"合成订单样本"
}
```

启动评审请求为 `{"revisionId":"实际版本 UUID","useModel":false}`。省略 useModel 等同 false。仅 true 时在同一事务写入 review_model_request，领取时还须服务配置启用。版本或模型选择变化后复用同一运行键返回 409。`runId`、`ticketId`、`revisionId`、`traceId` 都使用 UUID。执行器领取前状态保持 `QUEUED`；领取后进入 `RUNNING`，或因用户取消/版本替换进入 `CANCELLED`。`QUEUED` 只表示任务已落库，不能解释为模型正在执行。

## 3. 幂等、并发与历史

- 工单创建键按业务、操作者作用域唯一；摘要包含原 SQL 和业务上下文，字节不同视为不同内容。
- 版本键按工单唯一；首个版本使用创建键，后续修改使用新键。同键重放须匹配原 SQL、上下文和预期基线版本。
- 运行键按工单唯一；同键重放返回原运行，即使它已取消。重新评审使用新键；一个版本只允许一个活动运行。
- 修改版本、启动、取消先锁工单行，写入在同一个数据库事务内完成；旧版本运行保留，活动状态改为 `CANCELLED / REVISION_REPLACED`。
- Session 和 Conversation 为每个工单分配稳定 ID；目前只保存关联，尚无多轮 Agent 对话。
- 工单当前版本通过延迟外键检查，数据库禁止它引用其他工单或业务的版本。

HTTP 409 的业务错误包括 `IDEMPOTENCY_CONFLICT`、`STALE_REVISION`、`ACTIVE_RUN_EXISTS`、`RUN_ALREADY_FINISHED`。无效输入 HTTP 400，数据库操作失败 HTTP 503。错误返回 `code`、`message`、`errorId`，不回显 SQL 或数据库驱动异常正文。

## 4. Python 评审边界

Python 监听 `127.0.0.1:8001`。`POST /v1/review` 接收 Java 固定输入快照，拒绝未知字段、空白 SQL、无时区时间、不合法 UUID、非正整数尝试编号。当前支持规则版本 `rules_05`、Skill 版本 `sql-risk-review-v1`，模型 profile 为 `disabled` 或 `openai-compatible`。模型默认关闭。

```json
{
  "run_id":"11111111-1111-4111-8111-111111111111",
  "ticket_id":"22222222-2222-4222-8222-222222222222",
  "revision_id":"33333333-3333-4333-8333-333333333333",
  "trace_id":"44444444-4444-4444-8444-444444444444",
  "attempt_number":1,
  "attempt_token":"55555555-5555-4555-8555-555555555555",
  "business_id":"demo",
  "dialect":"tidb",
  "target_environment":"isolated",
  "sql_text":"UPDATE orders SET status = 'paid' WHERE id = 1",
  "business_context":"合成订单样本",
  "rule_version":"rules_05",
  "skill_version":"sql-risk-review-v1",
  "model_profile":"disabled",
  "deadline_at":"2026-10-23T10:00:00Z"
}
```

有效 SQL 经过真实 Parser 与规则后返回 HTTP 200。缺少 CLI 返回 501/PARSER_NOT_READY；超过截止时间返回 408/DEADLINE_EXCEEDED；语法错误返回 400/SQL_PARSE_ERROR。STATEMENT_LIMIT、PARSER_ERROR、PARSER_OUTPUT_LIMIT、UNSUPPORTED_CONFIGURATION 也返回 400。拒绝正文 status=REJECTED，携带全部尝试身份；Java 将其记为明确失败。输入字段校验失败为 422/INVALID_REQUEST，不回显 SQL。HTTP 超时或传输失败属于未知结果，不等同收到明确拒绝。

内部客户端固定 HTTP/1.1：当前 Uvicorn 不支持 h2c 升级，不能依赖 Java 默认 HTTP/2 优先协商。拒绝响应映射到 review_run.error_code/outcome_unknown；501 的 Parser 未就绪是明确失败。Python 校验日志只记录已知字段名与错误类型，不记录输入值。

HTTP 200 必须含 status=SUCCEEDED、全部尝试身份、parser_version、normalization_version、normalized_sql、template_fingerprint、risk_score、risk_level、needs_human_review、summary、uncertainties、recommendations、findings、tool_trace、statements、rule_version、skill_version、model_profile、model_name、analysis_mode、degraded、model_status、explain_status 和 warning_count。`uncertainties` 与 `recommendations` 各为 1–10 条、单条不超过 1000 字；规则降级报告提供固定的证据边界和人工复核建议。每条 finding 有 `source=RULE|MODEL`。每条 tool_trace 记录工具/模型名、版本、状态、耗时、错误码和可用的 Token 数，不记录 SQL 或密钥。每条 statement 包含连续序号、类型、顶层 WHERE 存在性（不适用为 null）、AST 特征 `feature`、表引用、规范模板和指纹。表引用包含 CTE 等语法节点，不是已验证的物理表清单。

模型成功时报告为 `analysis_mode=AGENT`、`degraded=false`、`model_status=SUCCEEDED`；模型关闭或未配置时为 `RULES_ONLY / true / NOT_CONFIGURED`。模型配置不完整、地址或模型名无效时不发送模型请求，记录 `FAILED` 并使用规则结果降级；已确认模型失败、非法结构和外部结果未知分别记录为 `FAILED`、`INVALID_OUTPUT`、`OUTCOME_UNKNOWN`，同样使用规则结果降级。Explain 当前始终为 `NOT_CONFIGURED`，所有结果都要求人工复核。Java 拒绝缺失字段、非法分数、证据序号错误、身份/版本不匹配、状态与模式矛盾及超限响应，不以 HTTP 200 直接认定成功。报告保存到 `review_run.report_json`，对外暂以 `reportJson` 字符串提供快照；运行成功只表示报告生成完成。

`thread_id` 固定使用 `attempt_token`。Python 通过 PostgreSQL `AsyncPostgresSaver` 保存 LangGraph 节点状态；同一 token 重放时先比较完整请求快照，已有报告直接返回，未完成图从 checkpoint 续跑，快照不一致返回 HTTP 409 / `ATTEMPT_CONFLICT`。Java 的 attempt 终态仍由 `review_run` 和 `review_attempt` 决定，checkpoint 不能改写业务终态。checkpoint 保存恢复所需的请求快照，其中包含 SQL 与业务上下文；目前随本地 PostgreSQL 数据保留。

模型 profile 为 `openai-compatible` 时，Python 从 `OMINI_LLM_BASE_URL`、`OMINI_LLM_API_KEY`、`OMINI_LLM_MODEL` 读取配置；模型名还必须符合 `Identifier` 约束。Java 以 `OMINI_REVIEW_MODEL_PROFILE` 限制可用 profile，默认 `disabled`。`OMINI_LLM_MODE` 可选 deepseek、json_mode、json_schema，默认 json_schema。`OMINI_LLM_REQUEST_LIMIT` 是单个 Python 进程的请求上限，默认 3。启动 Python 还需要 Java 使用的 `OMINI_DATABASE_PASSWORD` 及相同数据库连接环境变量。规则租约 30 秒，模型租约 100 秒。模型 HTTP 超时最多 90 秒，受剩余时间限制，图节点上限 93 秒。LangGraph 只对 HTTP 429 做一次有限重试；超时、断连和 5xx 不自动再次调用模型，因为请求可能已被服务端处理。当前报告为模型节点保留一条最终轨迹，记录最终状态与总耗时，不单独展开框架内部的每次尝试和退避。checkpoint 能恢复本地节点状态，但外部模型调用不保证 exactly-once。

无 WHERE 或命中恒真特征的 UPDATE/DELETE 为 HIGH/8。其余写入语句中，顶层 OR 有 AND 分支时记录 OR_WITH_AND 并给出 WRITE_OR_BRANCH 提醒，等级为 MEDIUM/5。该特征不能证明实际越界。删库、删表、清空表、删列为 CRITICAL/10，其他 DDL 为 MEDIUM/5。模型与各语句证据取最高风险。LOW 对应 2，UNKNOWN 不评分。分数未经校准。恒真只覆盖非零有符号整数、相同整数、同字符集及排序规则下内容相同的字符串等值判断，以及可据此证明恒真的括号和 AND/OR 组合。复杂表达式、实际受影响行数和锁影响均需复核。

Go CLI 仅通过 stdin/stdout 交换 JSON，无网络和 SQL 执行能力。最多 100000 字符、50 条语句、每条 100 个表引用；子进程最长 5 秒且受总截止时间约束。CLI/HTTP 输出上限为 1 MiB，超限明确拒绝；Java 完整响应读取受时间和大小双重限制。工单版本和检查点请求快照均可能含 SQL 原文，语法错误不回显 Parser 的异常正文。

## 5. 复核和样本

- `POST /api/review-runs/{runId}/labels` 要求 Idempotency-Key。请求示例为 `{"riskLevel":"HIGH","reason":"业务要求限制到单个订单"}`。等级可取 UNKNOWN、LOW、MEDIUM、HIGH、CRITICAL。理由非空，最多 2000 字符。
- 成功运行可追加意见，在工单锁内校验当前版本。旧版本新意见返回 409 STALE_REVISION，未成功运行返回 409 REPORT_UNAVAILABLE。同一运行、审核人、提交键下，同内容重放原记录，异内容返回 409 IDEMPOTENCY_CONFLICT。原始报告保持不变。复核不批准执行。
- `GET /api/review-runs/{runId}/labels` 按 labelId 倒序分页。`GET /api/review-templates` 按模板指纹、规则、Skill、模型配置和模型名分组。reviews 统计成功运行，highRisk 统计 HIGH 与 CRITICAL，reviewed 统计有意见的运行，disagreements 按最新人工等级与原报告比较。合成演示也会生成本地记录，不能当作真实专家标注。
- 运行状态和工具证据分别取自 review_run 和不可变报告，人工意见由 review_label 通过 run_id 关联。离线评测标签只在脚本进程中使用。

## 6. 资源预测

`POST /v1/resources/forecast` 为本机 Python 计算接口。完整样例见[合成事件文件](../scripts/business/fixtures/resources.json)。请求使用 resource-v1、business_id、as_of 和 1 至 5000 个事件。日期按业务自然日，截止日包含当日。

| kind | 业务含义 |
| --- | --- |
| load | required_nodes 为当日峰值等效服务器台数 |
| capacity | active_nodes 为已上线台数快照 |
| request | target 日的 minimum_nodes 为申请下限 |
| campaign | target 日的 peak_percent 为峰值倍率百分数 |
| policy | reserve_percent 为热备比例，daily_budget_cents 为整池每日预算，人民币分 |
| price | daily_node_cents 为每日单台价格，人民币分 |

先按业务及接收日筛选。相同事件 ID 的同内容重放取最早接收日，内容冲突返回 422。相同日期及内容的不同 ID 计入相似事件，保留独立来源。日快照按发生日、接收日、事件 ID 升序取最后一条，同类申请和活动针对同一目标日只取最新快照。调用者提供整批数据，接口无跨请求累积状态或多租户鉴权。

预测要求连续七天负载、容量和策略。使用七日均值加四倍每日回归斜率估计次日负载，下限为零。乘以当时已知的活动倍率并向上取整，与申请下限取较大值后再加向上取整的热备。缺少单价或单价超过七天时，成本和预算缺口留空。预算不足只预警，不下调容量。滚动回测最多 90 天，均按前一天已接收的数据预测，与截至本次回放可见的实测负载比较，排除热备与申请下限的干扰。
