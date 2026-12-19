# omini

**SQL 风险评审与服务器容量预测的本地工程原型。** Java 管理工单、运行记录和人工复核，Python 编排 SQL 分析与资源预测，PostgreSQL 保存业务状态和 Agent 检查点。

[![许可证：MIT](https://img.shields.io/badge/License-MIT-white.svg)](LICENSE)
[![Java 21](https://img.shields.io/badge/Java-21-437291.svg)](#技术架构)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](#技术架构)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1.svg)](#快速开始)

[产品截图](#产品预览) · [核心功能](#核心功能) · [架构](#技术架构) · [快速开始](#快速开始) · [限制](#边界与限制)

## 产品预览

当前提供本地 SQL 评审和资源预测工作台。界面使用本地演示身份，不包含账号注册、登录或生产级鉴权。

| SQL 风险评审 | 资源需求预测 |
| --- | --- |
| ![SQL 风险评审工作台](assets/screenshots/sql-review.png) | ![资源需求预测工作台](assets/screenshots/capacity-planning.png) |

截图由项目使用者提供，展示本地演示界面。当前没有提供演示视频。

## 核心功能

| 场景 | 能力 | 结果边界 |
| --- | --- | --- |
| SQL 变更评审 | TiDB Parser 解析、确定性规则与可选模型研判 | 输出风险、证据、不确定项和复核建议，不执行提交的 SQL |
| 评审过程追踪 | 保存工单版本、运行状态、工具轨迹和模型请求状态 | Java 是工单与运行终态的唯一事实源 |
| 人工复核 | 审核意见与模型报告分开保存，可回看差异 | 模型不能自动批准或覆盖人工意见 |
| 规则样本评测 | 固定合成集统计误报、漏报、未知和耗时 | 结果只适用于该数据集，不能代表生产准确率 |
| 容量预测 | 重放资源事件，结合趋势、预算与热备约束计算建议 | 只提供决策参考，不扩缩容或审批预算 |
| 负载回测 | 对齐历史请求样本，比较趋势、前一天和上周同期基线 | 台数结果依赖明确的容量假设 |

## 技术架构

```mermaid
flowchart LR
    U["本地使用者"] --> UI["工作台<br/>Java 同源静态页面"]
    UI --> API["Java / Spring Boot<br/>工单、运行、人工意见"]
    API --> DB[("PostgreSQL<br/>业务记录与 Agent 检查点")]
    API --> PY["Python / FastAPI<br/>SQL Agent 与资源计算"]
    PY --> PARSER["Go CLI<br/>TiDB Parser"]
    PY -. "可选" .-> LLM["OpenAI-compatible 模型服务"]
    PY --> DB
    EV["资源事件与负载样本"] --> PY
    PY --> OUT["评审报告、预测与回测"]
    OUT --> API
```

**必需组件**为 Java 21、Python 3.12、uv、Go 1.22、Docker 与 PostgreSQL 16。模型服务是可选配置，默认关闭。SQL Agent 使用 LangGraph 组织单次评审，解析由 TiDB Parser 完成，确定性规则与模型意见分别记录。模型无法访问数据库执行语句。Python 的资源预测由数值逻辑计算，模型不改变预测数值。

## 快速开始

以下命令适用于 Windows Git Bash。需要 Java 21、Python 3.12、uv、Go 1.22、Docker Desktop 与 Git Bash。首次依赖安装需要网络。

```bash
git clone https://github.com/Yukibei/omini.git
cd omini

# 只供本地学习环境使用，请改为自己的随机口令
export OMINI_DATABASE_PASSWORD='replace-with-a-local-password'

bash scripts/check-env.sh
bash scripts/python/dependencies.sh
bash scripts/parser/dependencies.sh download
bash scripts/parser/build.sh
bash scripts/start-postgres.sh
bash scripts/init-db.sh
bash scripts/local.sh start
```

打开 <http://127.0.0.1:8080/>。服务状态可在 <http://127.0.0.1:8080/actuator/health> 查看。首次初始化仅用于新建的本地学习数据库。不要对已有数据目录执行清库或覆盖操作。脚本会将运行日志写入 `logs/`。

模型默认关闭，工作台可以用规则模式运行。配置模型前，请先确认服务商、模型、数据处理条款及费用，只发送合成或获准脱敏的数据。密钥不要提交到仓库。Windows Git Bash 可通过项目提供的 `bash scripts/ai/configure.sh deepseek` 或 `bash scripts/ai/configure.sh relay` 交互配置，配置保存在当前 Windows 用户的加密存储中。

运行合成演示：

```bash
bash scripts/business/run.sh demo
```

停止 Java 和 Python 服务：

```bash
bash scripts/local.sh stop
bash scripts/stop-postgres.sh
```

PostgreSQL 数据卷默认保留。若要删除或重置本地容器数据，请自行先备份并确认目标卷。

## 项目结构

| 路径 | 职责 |
| --- | --- |
| `services/java-api/` | Spring Boot API、工单状态、持久化与静态工作台 |
| `services/python-review/` | SQL Agent、模型适配、规则证据和资源预测 |
| `services/tidb-parser/` | 基于 TiDB Parser 的 Go 命令行解析器 |
| `scripts/` | 环境检查、数据库初始化、依赖准备、服务管理和业务演示入口 |
| `docs/` | 接口契约、架构、验收与运行说明 |
| `assets/screenshots/` | 项目使用者提供的产品截图 |

## 边界与限制

- 这是个人学习与技术交流项目，不连接公司内部系统或生产数据库。
- 当前没有真实账号、登录和多用户权限体系，`LOCAL DEMO` 是固定的本地演示身份。
- SQL 风险规则覆盖有限。未命中规则不代表安全，所有报告都需要审核人结合环境、数据量、索引和回滚方案确认。
- 不执行提交的 DML/DDL。Explain 仅作为后续受控能力，不能替代实际变更验证。
- 容量结果使用合成事件或公开负载样本，并依赖吞吐量、热备和价格等输入假设。系统不会修改服务器或预算。
- 合成评测集规模有限，规则版本间的对照仅用于回归，不代表泛化准确率。
- 外部模型的兼容接口连通不等于特定供应商官方模型的身份背书。

## 文档与贡献

- [架构说明](docs/architecture.md)
- [接口与数据契约](docs/contracts.md)
- [验收说明](docs/acceptance.md)
- [本地运行说明](docs/运行说明.md)
- [贡献指南](CONTRIBUTING.md)
- [MIT 许可证](LICENSE)

欢迎提交 Issue 或 Pull Request。贡献前请阅读贡献指南，并确保示例和评测数据不含真实 SQL、凭据或个人数据。
