# 共享 Oracle 下的车贷 Agent 数据服务设计

2026-12-16　·　历史架构讨论归档

> 2026-12-17 范围更新。以下设计仅供面试追问时查阅，独立服务、模拟业务建表及上线计划均已移出个人项目开发范围。当前以 [Data Hub 面试一页纸](DataHub面试一页纸.md) 为准。

**建议给三个 Agent 提供一个统一的 Data Hub 服务。** 现有业务系统继续使用共享 Oracle。第二版个人项目规划使用一个 PostgreSQL 实例、一个 Java Spring Boot Data Hub、一个 Python FastAPI 编排服务和一个演示前端。Data Hub 管理业务数据和证据，Agent 服务管理工具调用、工作流、人工复核与评测。原双 Python 服务设想的调整依据见[深圳岗位与技术选型](深圳Agent岗位与车贷技术选型.md)。

## 1. 现状与设计依据

| 依据 | 对设计的影响 |
|---|---|
| 开发者确认展业、小贷、风控、车务共用 Oracle | 可以在原有数据上定义受控查询和关联关系，无需先复制一套完整仓库。实际 schema、授权和部署拓扑尚未连接生产库核实 |
| [SP0004 历史视图](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES2/oracle/risk/view/VIEW_SCORE_CARD_MODEL_SP0004.sql#L91) 关联项目、评分卡、还款能力和车辆评估 | 可以按业务问题封装跨表查询。历史模型参数需绑定版本，不能直接当作线上规则 |
| [审核详情入口](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/controller/RiskAuditController.java#L726) 在部分来源下会执行 saveMaxPercent 和 saveOperationInstruction | 查询详情可能改变业务数据。Agent 读取已落库的结果或快照，避免重复触发计算、写入或外部查询 |
| [现有 Hub](../loan-agent-lab/lab.py#L24) 使用 SQLite 的 cases、events、evidence、reviews | 已有合成证据、按阶段限制工具和人工复核记录。可保留接口，逐步把证据读取替换为 HTTP 客户端 |

独立服务是推荐的部署方式。开发初期可以先使用现有 Python Hub 作为测试替身，按同一份契约接入独立的 Java 数据服务。独立部署的主要收益是隔离数据库权限、统一三个角色的指标口径，以及允许替换底层数据源。

## 2. 服务边界

```mermaid
flowchart LR
    UI[审核工作台] --> AS[Agent 服务]
    AS --> G[LangGraph 工作流]
    G --> S[电销客服]
    G --> R[风控复核]
    G --> P[贷后服务]
    S & R & P --> T[受控工具]
    T -->|HTTP| H[Data Hub]
    H -->|按环境选择| B[(模拟 PostgreSQL 业务表)]
    H -.未来经授权只读接入.-> O[(共享 Oracle)]
    H --> D[(关联、指标、快照与访问日志)]
    AS --> A[(检查点、复核与评测)]
```

图中的模拟业务表、中台表和 Agent 运行表可放在同一 PostgreSQL 实例的不同 schema。Oracle 是未来接入选项。个人项目仅使用合成数据。

| 组件 | 职责与权限 |
|---|---|
| 原有 Java 系统或业务模拟器 | 维护线索、申请、审核、车务及账务等业务事实。实际审批、放款、核销和外呼留在原流程 |
| Data Hub | 只读访问业务事实，维护自己的关联、指标版本、快照与访问日志。按当前用户、任务、角色和项目校验可见范围，返回脱敏证据 |
| Agent 服务 | 由可信任务上下文绑定本单，模型只能选择获准工具及参数。管理 LangGraph、检查点、人工中断、草稿、证据引用和评测 |
| 工作台 | 展示原始依据、待核事项和可编辑草稿。人工确认时校验任务和快照是否仍有效 |

## 3. 用一个模拟数据库还原业务关系

以下是个人项目的逻辑表名。第一版规划约 25～40 张核心表，可按场景逐步增加。

| Schema | 建议表 |
|---|---|
| promote | loan_clue、customer_follow、customer_contact |
| credit | project、project_customer、project_car_info、evaluate_car_info、project_operation、contract |
| risk | credit_report、credit_account、credit_query_record、external_risk_data、score_card、rule_run、rule_hit、amount_event |
| mmst | mortgage_order、release_order |
| postloan | repayment_plan、repayment_record |
| datahub | entity_relation、feature_definition、feature_snapshot、data_access_log |
| agent | agent_session、agent_task、tool_call_log、human_review、evaluation_record |

**关联规则**　一个客户可以有多条线索和多次申请。线索通过归属记录连接项目，项目连接当次征信请求、评分卡、规则执行和合同，合同再连接车务及还款记录。具体关联键见[展业分析](展业获客与进件.md)和[跨系统流程](车贷跨系统流程.md)。

例如同一客户有旧项目 P01 和新项目 P02。查询 P02 的征信必须定位 P02 对应的报告及请求号。查询历史履约时可以在权限范围内汇总 P01 的已知结果，但不能把 P01 的征信当成 P02 的本次报告。关联缺失或冲突时返回待核状态。

## 4. 第一版接口清单

以下均为拟定的只读查询。路径中的业务 ID 由服务端从已授权任务取得，Data Hub 再做对象级校验。模型不能直接指定其他客户或拼接 SQL。

| GET 路径 | 内容 | 可用角色 |
|---|---|---|
| `/customers/{id}/profile` | 客户基本资料，按岗位裁剪 | 客服、风控 |
| `/customers/{id}/history` | 历史申请摘要和允许查看的履约摘要 | 客服、风控，字段分级 |
| `/projects/{id}/overview` | 申请、产品、流程节点及资料状态 | 各岗位按权限 |
| `/projects/{id}/credit-report` | 本次征信摘要、时间窗、报告引用 | 风控 |
| `/projects/{id}/external-risk` | 已落库三方结果、调用状态及来源 | 风控 |
| `/projects/{id}/scorecards` | 卡分、版本、输入及结果引用 | 风控 |
| `/projects/{id}/rule-hits` | 规则运行完整性、命中明细、成数变化 | 风控 |
| `/projects/{id}/amount-trace` | 申请、估值、审批、授信及签约金额变化 | 风控 |
| `/projects/{id}/vehicle` | 车辆、估价或抵押相关字段 | 风控、贷后，字段分级 |
| `/contracts/{id}/repayment` | 还款计划、流水和核销状态 | 贷后 |
| `/contracts/{id}/mortgage` | 抵押、证明归档及解押状态 | 贷后及获授权的车务复核岗 |

## 5. 指标中心与证据格式

每个指标定义保留编码、业务名称、适用主体、时间窗口、单位、值类型、来源、计算版本及缺失处理方式。以下编码用于模拟项目。

| 编码 | 指标 | 主要来源 |
|---|---|---|
| CR001 / CR002 | 近 3 月贷款审批查询次数 / 近 12 月逾期次数 | 征信报告，查询原因按原始字典核实 |
| CR003 / CR004 | 当前逾期金额 / 未结清贷款管理机构数 | 征信报告 |
| BR001 / TD001 | 近 3 月非银申请机构数 / 同盾反欺诈相关评分 | 三方已落库结果 |
| CAR001 / CAR002 | 车辆评估金额 / 一年内过户次数 | 车评和车辆资料，金额附估值类型 |
| HIS001 / HIS002 | 平台历史逾期次数 / 已结清贷款笔数 | 小贷履约记录 |

工具示例为 `get_risk_features(feature_codes=["CR002"])`。任务上下文限定项目、角色和审核快照。下面是合成返回值。

```json
{
  "project_id": "P02",
  "snapshot_id": "SNAP_001",
  "as_of": "2026-12-01T10:00:00+08:00",
  "features": [
    {
      "code": "CR002",
      "name": "近12个月逾期次数",
      "value": 0,
      "unit": "次",
      "source": "credit_report",
      "status": "VALID",
      "definition_version": "demo-v1",
      "evidence_id": "EV_10021"
    }
  ]
}
```

有效零值、报告缺失、未执行、超时和过期需明确区分。缺少报告时不把指标补成零。区间型数据保留上下界。无权访问时在服务端拒绝，避免把完整报文交给模型过滤。

## 6. 快照与历史回放

1. 审核任务到达时，按项目、主体、授权和截止时间生成快照。保留数据发生时间和系统实际可用时间。只使用截止时已可见的数据。
2. 固化指标值、来源记录、模型及规则版本、估值口径、金额和取整方式。源记录若允许覆盖，快照需保留当时的最小必要值，仅引用最新行无法重现历史。
3. Agent 在一次复核中只引用同一快照。写入工具调用、证据编号、草稿、人工意见及版本。
4. 新报告或新估值到达后建立新快照。恢复人工任务前检查版本，更新受影响的结论，同时保留旧版供审计。

例如 12 月 1 日审核时查询 3 次、车价 120,000 元。12 月 15 日查询 8 次、车价 115,000 元。解释 12 月 1 日结果时应读取旧快照，比较变化时再读取两份快照。以上数值仅用于测试。

## 7. 开发顺序与验收

第二版技术选型采用 Spring Boot、Spring JDBC、FastAPI、PostgreSQL、LangChain、LangGraph 和 Docker Compose。先通过 HTTP 工具接入，再用两个只读工具验证 MCP。政策检索用 pgvector 和中文关键词检索对照。前端从静态演示逐步过渡至 Vue 3。Redis 按需引入。

| 阶段 | 交付内容 | 验收重点 |
|---|---|---|
| 1. 业务模拟 | 合成客户、旧项目和新项目，串联展业、风控、车务和还款 | 新项目不串入旧报告，历史履约仍可追溯 |
| 2. 数据服务 | 先实现项目概览、征信摘要、金额轨迹和快照读取 | 客服看不到风控明细，缺失与零值可区分，查证据不改变业务状态 |
| 3. 风控工具 | 把 [普通单演示](普通单审查演示.html) 和 [金额复算](risk_replay.py) 接到快照 | 区分历史与近一年逾期、页面试算与签约额，证据变化后旧草稿失效 |
| 4. Agent 协作 | 接入客服、审核、贷后及人工复核 | 以同一业务链交接，角色只取所需字段，人工恢复幂等 |
| 5. 评测 | 扩展合成案例，对比固定流程与模型工具调用 | 统计金额一致率、证据准确率、错误归因、越权拦截、工具次数与延迟 |

用于简历时区分多年参与的原业务系统、独立开发的 Agent 原型和拟实施的服务。仅列出实际完成和实测的结果。
