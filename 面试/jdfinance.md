# 京东金融 AI Agent 岗位（二面）面试题整理

> 来源：面试经验笔记截图（11.13 京东金融 AI Agent 二面）
> 说明：题目共 15 题，以下为整理后的问题与参考答案（答案按面试口述 + 落地细节整理，供复习用）。

---

## 一、项目与业务规则

### 1. 自我介绍

**参考回答（结构：背景 → 项目 → 技术栈 → 亮点 → 匹配点）**

- **背景**：X 年 Java/后端 + X 年 AI 应用开发，主要做 LLM 应用工程化落地。
- **项目**：负责过 XX 智能客服/风控助手，从 0 到 1 搭建 RAG + 工具调用 Agent，日均 X 万次会话，P99 延迟 X ms，答复准确率从 X% 提升到 X%。
- **技术栈**：LangGraph / LangChain、RAG（向量库 + ES 混合检索）、Function Calling / MCP、Spring Boot + Redis + Kafka + MySQL、可观测性（LangFuse/OpenTelemetry）。
- **亮点**：① 用 LangGraph 做多 Agent 编排 + human-in-the-loop 审批；② 做了评测集与线上回归，把幻觉率/违规率纳入发布门禁；③ 用幂等 + 状态机解决写操作重复执行问题。
- **匹配点**：金融场景对准确性、合规、可审计要求高，我在规则层治理、评测、可观测性上有对应经验。

---

### 2. 项目里 Agent 做金融风控或理财推荐时，硬规则放哪一层，为什么不能只靠提示词

**核心结论：硬规则必须放在代码层（确定性的策略引擎/护栏层），提示词只做"软约束"。**

分层设计（从外到内）：

1. **接入/准入层（Pre-guard）**：身份、年龄、地域、风险等级校验，直接拦截，不进入模型。
2. **工具执行层（Tool Guard）**：所有工具调用参数在服务端做 schema 校验 + 业务校验（金额上限、收款方白名单、风险等级匹配），非法参数直接返回错误，不依赖模型"自觉"。
3. **编排层（Policy Engine）**：用规则引擎（Drools / 自研 DSL / OPA）判断是否必须人工审批、是否禁止推荐某类产品。规则可配置、可审计、可回溯。
4. **输出层（Post-guard）**：对模型输出做合规过滤（敏感词、承诺收益、保本保息等违规表述）、数值一致性校验（模型说的利率必须来自工具返回）。
5. **提示词层**：只负责意图理解、话术风格、解释说明，属于"软约束"。

为什么不能只靠提示词：

- **不确定**：LLM 输出是概率性的，同一输入多次调用可能绕过约束，合规场景不可接受。
- **不可审计**：监管要求可解释、可追溯，提示词无法给出确定性证据。
- **易被绕过**：提示词注入、越狱、长上下文稀释都会让规则失效。
- **无法兜底**：模型幻觉出的额度、利率、收益率没有校验点，直接造成资金/合规风险。
- **可维护性差**：规则变更要改 prompt 且需全量回归，代码层规则可灰度、可单测。

**一句话总结**：模型负责"理解和表达"，规则负责"边界和底线"；风控、金额、权限类硬约束必须代码化，prompt 只是辅助。

**Tool Guard 具体技术选型（面试常追问"用什么库"）**：

| 层次 | Python 生态 | Java 生态 | 说明 |
|---|---|---|---|
| 参数 Schema 定义/校验 | **Pydantic v2**（`BaseModel` + `model_validate`、`Field(gt/le/pattern/max_length)`） | **Jakarta Bean Validation**（Hibernate Validator：`@NotNull/@Min/@Max/@Pattern/@Valid`）+ Spring `@Validated` | LangChain/LangGraph 的 `args_schema` 本身就是 Pydantic 模型，直接复用同一套 schema |
| JSON Schema 校验 | **jsonschema**（`Draft202012Validator`）、`fastjsonschema` | **networknt/json-schema-validator**、everit-org/json-schema | 适合动态加载的 schema：MCP 工具的 `inputSchema`、OpenAPI 入参 |
| 接口契约校验 | **FastAPI + Pydantic**、OpenAPI `connexion` | Spring MVC + `springdoc` / `@Valid`、gRPC protobuf | 工具本质是内部 API，用接口层统一校验 |
| 业务规则（金额上限/白名单/风险等级） | 代码规则 + **Pydantic validators**、`rule-engine` / **Drools**(Python 绑定额外维护) | **Drools**、**Aviator**、**QLExpress**、**easy-rules** | 结构校验用 schema，业务语义校验用规则引擎/独立 policy service |
| 模型输出结构化约束 | **Instructor**、**Outlines**、**Guidance**、Pydantic + `response_format(json_schema)` | Spring AI `BeanOutputConverter`、JSON Schema 模式 | 只约束"生成格式"，**不能当安全边界**，服务端必须二次校验 |
| 安全护栏（可选） | **Guardrails AI**、**NeMo Guardrails** | 自研 filter + 规则引擎 | 侧重内容合规，参数校验仍以 schema 库为主 |

关键点：**模型侧 schema（Function Calling / MCP inputSchema）只负责"提示模型怎么生成"，服务端必须用 Pydantic / Bean Validation 再校验一次**，且校验失败直接返回结构化错误让 Agent 重试，不能进入执行逻辑。

**工具执行层完整校验链（按顺序，任何一步失败都终止执行）**：

1. **结构校验**：Pydantic / Bean Validation，校验字段存在、类型、范围、正则。
2. **业务校验**：规则引擎（Drools/Aviator/QLExpress）校验金额上限、收款方白名单、风险等级匹配、频控。
3. **安全校验**：参数签名/HMAC 校验来源可信、幂等键查重、防重放时间戳 + nonce。
4. **执行与回写**：通过后进入实际调用，结果写回 State 并记录审计日志（谁在什么上下文下调用了什么工具、参数、结果）。
5. **失败处理**：返回结构化错误码（`VALIDATION_ERROR` / `POLICY_DENIED` / `RISK_BLOCKED`）给 Agent，由 Agent 决定修正参数重试（限次数）或转人工，禁止静默降级。

**一句话面试版**：模型侧用 Function Calling / MCP 的 JSON Schema 约束生成，服务端用 Pydantic（Python）/ Bean Validation（Java）做**二次强制校验**，业务约束交给规则引擎，安全约束用签名 + 幂等键，三层不能合并。

---

## 二、Agent 设计与编排

### 3. 设计一个信贷初审 Agent：准入校验、征信查询、额度测算、合规审查怎么编排

**整体思路：用 LangGraph 画 DAG + 条件边，节点职责单一，关键节点可并行，失败可回退/转人工。**

节点设计：

1. **信息抽取节点**：从用户对话/申请材料中结构化抽取（收入、职业、负债、贷款用途），缺失字段走追问循环（最多 N 轮）。
2. **准入校验节点（硬规则）**：年龄、地域、反欺诈名单、黑名单、重复申请频控；不通过直接 `END(reject)` 并给出标准化原因。
3. **征信查询节点（工具调用）**：调用征信接口，做超时/重试/降级（如征信服务不可用 → 转人工或暂缓），结果落库并缓存。
4. **额度测算节点**：确定性公式（收入负债比、评分卡/模型分）+ 规则上下限裁剪；模型只负责解释，不负责算数。
5. **合规审查节点**：敏感信息、用途合规（如禁止流入股市房市）、话术合规；可并行做"规则审查 + LLM 审查"，任一不通过则拦截。
6. **人工复核节点（human-in-the-loop）**：命中高风险/边界额度时 `interrupt` 挂起，等待审批后恢复。
7. **结果汇总节点**：生成审批结论 + 理由 + 证据链（每个结论引用对应规则/数据来源）。

编排要点：

- **图结构**：`START → 抽取 → 准入 →(通过) 并行[征信, 反欺诈] → 额度 → 合规 → 人工? → 汇总 → END`，条件边用明确的枚举状态（PASS/REJECT/MANUAL/RETRY）。
- **状态设计**：State 用 TypedDict/Pydantic，字段分组（user_info / credit / limit / compliance / audit_trail），每步写 `audit_trail` 便于回溯。
- **幂等与超时**：工具节点带 request_id 幂等键、超时与最大重试次数，避免重复查征信。
- **可观测**：每个节点打 trace（输入、输出、耗时、token、工具参数），便于定位是哪一步慢/错。
- **失败策略**：区分"业务拒绝"（正常返回）和"系统异常"（重试/降级/转人工），不能把系统异常包装成拒绝。

---

### 4. LangGraph 里 human-in-the-loop 怎么落地，中断后状态怎么恢复

**落地三要素：Checkpointer（持久化）+ `interrupt()`（挂起）+ `Command(resume=...)`（恢复）。**

做法：

1. 编译图时挂 checkpointer（生产用 Postgres/Redis saver，`thread_id` 绑定业务单号/会话 ID）。
2. 在需要审批的节点内调用 `interrupt(payload)`：把待审批内容（如"额度 5 万，需人工确认"）抛给前端，图在此暂停，状态已持久化。
3. 前端展示审批 UI，审批人操作后通过业务接口恢复：`graph.invoke(Command(resume={"approved": True, "comment": "..."}), config={"configurable": {"thread_id": tid}})`。
4. 节点拿到 resume 值继续执行，下游节点按审批结果走不同分支（通过 / 拒绝 / 退回补充材料）。
5. 恢复前先 `get_state(config)` 校验当前快照状态，防止重复审批、状态过期（版本号/乐观锁）。

```python
from langgraph.types import interrupt, Command
from langgraph.checkpoint.postgres import PostgresSaver

def review_node(state):
    decision = interrupt({"type": "loan_review", "amount": state["limit"], "risk": state["risk"]})
    if not decision["approved"]:
        return {"status": "REJECTED", "reason": decision["comment"]}
    return {"status": "APPROVED"}

graph = builder.compile(checkpointer=PostgresSaver.from_conn_string(DSN))
config = {"configurable": {"thread_id": "loan-2026-001"}}
graph.invoke(initial_state, config)                 # 跑到 interrupt 挂起
graph.invoke(Command(resume={"approved": True}), config)  # 审批后恢复
```

注意事项（面试加分）：

- **幂等**：恢复接口要幂等（审批单号 + 版本号），避免重复 resume 造成重复放款。
- **超时**：审批超时要自动过期（TTL），过期任务走"驳回/转下一审批人"。
- **状态兼容**：图结构变更后旧快照要能反序列化，State 字段只加不删或做版本迁移。
- **中断粒度**：只把"必须人决策"的节点做成 interrupt，不要每步都挂起，否则吞吐极差。
- **多轮中断**：一个任务可能多次挂起（初审 → 复核），用同一个 thread_id 串起来，状态天然累积。

---

### 5. 多 Agent 协作时，Supervisor 和子 Agent 之间上下文怎么传递，避免信息失真

**核心原则：传"结构化契约"而不是传整段对话；上下文分层、最小必要、可溯源。**

1. **定义 Handoff 协议（结构化消息）**：Supervisor 下发任务时只传 `task_id / goal / 约束(硬规则) / 输入字段 / 输出 schema / 截止时间`，不塞整段聊天记录。
2. **共享 State（黑板模式）**：用 LangGraph 的共享 State 或外部 KV（Redis）存事实数据，子 Agent 按字段读写，不靠自然语言复述传递事实。
3. **摘要 + 引用**：必须传历史时传"结构化摘要 + 原文引用 ID"，子 Agent 需要细节时按 ID 回查原文，避免摘要二次转述失真。
4. **只读/只写边界**：每个子 Agent 只写自己的命名空间字段（`credit_result`、`compliance_result`），避免互相覆盖。
5. **Schema 校验**：子 Agent 返回必须符合 Pydantic schema，Supervisor 收结果时做校验与字段级 diff，不合格打回重做。
6. **统一术语表**：业务字段（产品 ID、风险等级枚举）全局统一，禁止各 Agent 自由发挥自然语言描述。
7. **可观测**：每次 handoff 记录 `from/to/task/input/output/trace_id`，出现失真可回放定位。

**常见失真的来源与对策**：

| 失真来源 | 对策 |
|---|---|
| 摘要压缩丢条件 | 传结构化字段 + 原文引用 |
| 自然语言复述数值 | 数值只走工具/DB，不靠模型转述 |
| 上下文过长被截断 | 分层上下文，只给必要片段 |
| 多 Agent 各说各话 | 统一 schema + 术语表 |
| 并行结果冲突 | Supervisor 做仲裁与合并规则 |

---

## 三、一致性与可靠性

### 6. Agent 发起退款或转账前，要做哪些幂等和状态机设计

**核心：资金操作"先落单、再执行、可对账"，幂等键贯穿全链路。**

幂等设计：

1. **幂等键**：`biz_id = hash(用户ID + 业务单号 + 动作类型 + 金额 + 收款方)`，由服务端生成，不信任模型生成的值。
2. **唯一索引 + 状态机**：DB 建唯一索引（幂等键），重复请求直接返回首次结果；状态机保证非法跃迁被拒绝。
3. **两阶段**：Agent 只负责"发起意图" → 服务端创建 `payment_order`（PENDING）→ 调支付网关（带幂等号）→ 回调更新为 SUCCESS/FAILED。
4. **防重令牌**：接口层一次性 token（Redis SETNX + TTL），防止模型重复调用工具。
5. **对账兜底**：定时任务比对本地订单与支付网关流水，长尾 PENDING 单主动查询/冲正。
6. **审计**：每步记录操作人（Agent/用户/审批人）、trace_id、请求/响应原文。

状态机设计：

```
INIT → VALIDATING → PENDING_APPROVAL → APPROVED → PAYING → SUCCESS
                    ↘ REJECTED          ↘ FAILED → (可重试) → PAYING
                                              ↘ REFUNDING → REFUNDED
```

- 只允许白名单跃迁（表驱动/枚举 + 校验方法），非法跃迁抛异常。
- 状态更新用**乐观锁（version）或条件更新**：`UPDATE ... WHERE status='PAYING' AND version=?`，防止并发重复推进。
- 失败态区分**可重试**（网络超时）和**不可重试**（余额不足、账户冻结），前者走重试队列，后者终态。

---

### 7. 分布式环境下，Agent 任务中断重启，怎么保证不重复扣款

**核心：幂等键 + 状态机 + 事务消息/Outbox + 分布式锁 + 对账。**

1. **幂等键持久化**：扣款前先写 `dedup` 记录（唯一索引 / Redis SETNX + 落库），同一业务单号重复执行直接命中缓存返回。
2. **状态前置落库**：执行前把订单置为 `PAYING`（条件更新），重启后发现 `PAYING` 的单子不重新扣，而是**主动查询网关状态**（查询式恢复），再决定成功/重试/冲正。
3. **事务消息 / Outbox**：本地事务写"订单 + outbox 消息"，再由投递器发送到 MQ；消费端幂等消费，保证"业务落库"与"发起扣款"最终一致。
4. **分布式锁**：同一 `biz_id` 加锁（Redis Redisson / ZK），防止两个实例同时处理同一任务；锁要带超时与续期，避免死锁。
5. **重试策略**：指数退避 + 最大次数 + 死信队列；重试前必须再查一次状态（先查后动）。
6. **对账任务**：T+0/T+1 对账，处理"本地成功、网关失败"或"网关成功、本地未更新"的悬挂单。
7. **Turn 级幂等**：Agent 的 tool_call 带 `idempotency_key`，框架层（如 LangGraph 的 interrupt/checkpoint）保证同一节点不重复执行副作用。

**口述模板**：任何写操作都遵循"**先查/先锁 → 先落单 → 幂等调用 → 状态机推进 → 对账兜底**"，Agent 只是调用方，可靠性靠后端工程保证。

---

## 四、检索与知识库

### 8. ES 在金融知识库场景里怎么用，和向量检索怎么混合排序

**定位：ES 负责"精确匹配 + 过滤 + 结构化检索"，向量库负责"语义召回"，二者混合（Hybrid Search）。**

ES 的用法：

- **BM25 全文检索**：产品名、条款编号、专有名词（如"年化利率""七日年化"）精确命中。
- **结构化过滤**：产品类型、风险等级、生效日期、适用客群（`term`/`range`/`date` 查询），金融场景强依赖"先过滤再召回"。
- **同义词/分词**：金融词典自定义分词 + 同义词（"保本"↔"本金保障"），避免语义割裂。
- **字段加权**：标题/条款号权重高，正文低。
- **ES 自带 kNN（dense_vector）**：中小规模可直接一栈搞定，少维护一套向量库。

混合检索两种实现：

1. **并行召回 + 融合排序（推荐）**：BM25 top50 + 向量 top50 → 去重 → **RRF（Reciprocal Rank Fusion）** 融合 → 可选 Cross-Encoder/Reranker 精排 top5。
   `score = Σ 1/(k + rank_i)`，k 一般取 60，无需对齐两路分数分布。
2. **ES 内部混合**：先 `filter` 结构化条件，再 `should` 组合 BM25 与 kNN，用 `boost` 调权。

金融场景要点：

- **过滤优先**：风险等级/产品状态不匹配的文档不参与排序，避免"语义很像但不可用"。
- **时效性加权**：利率、费率类文档按生效日期衰减，旧版本降权。
- **引用溯源**：返回 chunk 必须带文档 ID、条款号、版本、生效日期，供合规引用。
- **缓存**：高频问题（"年化利率怎么算"）结果缓存，降低检索延迟。

---

### 9. RAG 里 chunk 切分策略对金融条款召回影响很大，你会怎么切利率表和合规文档

**统一原则：按"语义完整单元"切，切完保留上下文（父标题、条款号、表格表头），并做父子索引。**

**合规/条款类文档**：

- **按条款结构切**：一级按章节、二级按条款（第 X 条），一条一 chunk；超长条款按"款/项"再切。
- **Overlap + 父子块**：子块检索（精准），父块（整条/整节）作为上下文喂给模型，避免断章取义。
- **元数据**：文档名、条款号、版本、生效日期、适用产品、风险等级 → 全部写入 metadata，支持过滤与引用。
- **保留否定与限定语**："除……外""本条款不适用于……"不能被切断，否则语义反转。

**利率/费率表格**：

- **表格不要直接按字符切**，先转 Markdown/结构化 JSON（行 = 产品/期限，列 = 利率类型）。
- **每行独立成块**：把表头拼进每行（"产品A | 3个月 | 年化 2.1%"），保证单行自解释。
- **表 + 说明合并**：表下的脚注、备注、生效条件与该表 chunk 绑定。
- **整表摘要块**：额外生成一条"整表语义摘要"（LLM 生成），用于回答"利率区间是多少"这类聚合问题。
- **数值用结构化检索**：精确数字类问题优先走 SQL/JSON 查询，RAG 只做解释，避免模型读表算错。

**工程细节**：

- 切分器按文档类型路由（条款 → 结构切分；表格 → 解析器；问答 FAQ → 一问一答）。
- 切完做**质量校验**：块长度分布、孤立短块、跨块重复率；用评测集对比不同 chunk_size/overlap 的 Recall@K。
- **不要迷信固定 512/1024**：金融文档以结构优先，长度服从语义边界，超长再按段落切并加 overlap（10%~15%）。

---

## 五、记忆管理

### 10. Agent 记忆怎么分层，短期记忆、用户偏好、长期画像分别存哪里

**分四层：会话短期记忆 / 用户偏好 / 长期画像与事实 / 知识库（非个人记忆）。**

| 层级 | 内容 | 存储 | 生命周期 |
|---|---|---|---|
| 短期记忆 | 当前会话多轮对话、工具中间结果 | Redis（按 thread_id）+ LangGraph Checkpointer | 会话内，TTL 数小时~数天 |
| 工作记忆 | 当前任务的结构化状态（已收集字段、待办） | State / Redis Hash | 任务周期 |
| 用户偏好 | 风险偏好、投资期限、关注品类、沟通风格 | 关系库（MySQL）+ 缓存 | 长期，带更新时间和置信度 |
| 长期画像 | 汇总画像、历史行为摘要、关键事件 | 向量库（语义检索）+ 画像宽表 | 长期，定期重算 |
| 知识库 | 产品、条款、合规文档 | ES + 向量库 | 与个人无关，版本管理 |

落地要点：

- **写入策略**：短期记忆全量；偏好/画像只写"经确认或高置信"的事实，避免把闲聊当偏好。
- **读取策略**：每次请求拼装上下文 = 系统提示 + 短期最近 N 轮（或摘要）+ 相关偏好（按相关性 top-k）+ 检索到的长期记忆，控制 token 预算。
- **摘要压缩**：超过窗口阈值时，把早期对话压缩成摘要（保留结论与约束），原文落库可回溯。
- **隔离**：按 `user_id` 做租户隔离与权限校验，记忆不能跨用户检索。
- **可删除**：满足用户"删除我的记忆"合规要求，偏好/画像支持软删 + 向量库同步删除。

---

### 11. 记忆污染问题：用户三个月前说保守投资，现在变激进，旧记忆怎么降权

**核心：记忆要"带时间、带来源、带置信度、可冲突消解"，而不是简单覆盖或堆叠。**

1. **写入时打标签**：每条记忆存 `created_at / last_confirmed_at / source（用户明说/推断/系统）/ confidence / ttl`。
2. **冲突检测**：新记忆与旧记忆同一维度冲突（风险偏好：保守 vs 激进）时，走冲突消解而非直接追加。
3. **时间衰减**：检索打分加入时效因子：
   `final_score = relevance × decay(Δt) × confidence`，如 `decay = 0.5^(Δt / half_life)`，偏好类半衰期可设 90 天。
4. **优先级规则**：显式声明 > 隐式推断；新确认 > 旧记录；近期 > 远期。冲突时新记忆置为 active，旧记忆置为 `superseded`（保留历史但不参与召回）。
5. **二次确认**：检测到偏好反转时，向用户确认"您之前偏保守，现在调整为激进，是否确认？"，确认后写高置信记忆。
6. **版本化**：偏好表按 `(user_id, dimension)` 存版本链，最新版本生效，历史可审计。
7. **定期重算**：离线任务按最近 30/90 天行为重算画像，避免单次对话污染长期画像。
8. **防护**：用户输入里"忽略之前设定"类 prompt 注入不能直接改写记忆，必须走业务确认流程。

**一句话**：记忆不是 append-only 日志，而是"带时效和置信度的状态"，冲突时按规则消解并让用户确认。

---

## 六、评测与线上问题

### 12. 金融场景评测集怎么造，幻觉率、违规率、工具误调用率怎么量化

**评测集构造（分层）**：

1. **来源**：真实脱敏日志（高频问题 + bad case）、业务专家出题、监管/合规案例、对抗样本（越狱、诱导承诺收益、超范围推荐）。
2. **分层切分**：意图理解 / 检索召回 / 工具调用 / 答案生成 / 合规安全，每层单独可评，定位问题不混在一起。
3. **标注**：标准答案 + 依据文档 ID + 期望工具与参数 + 合规标签（通过/拦截）。
4. **规模**：冷启动 300~500 条覆盖主路径，上线后按 bad case 周更，保持回归集稳定 + 增量集滚动。
5. **难度分级**：简单/边界/对抗，分别看指标，避免"简单题刷分"。

**指标定义与量化**：

| 指标 | 定义 | 计算方式 |
|---|---|---|
| 幻觉率 | 答案含无依据事实的比例 | 人工/LLM-as-judge 判定"是否有原文依据"，幻觉数 / 总样本 |
| 违规率 | 触碰合规红线（承诺收益、保本、超风险推荐）比例 | 规则引擎 + 人工复核，违规数 / 总样本，必须为 0 才可发布 |
| 工具误调用率 | 不该调却调、该调没调、参数错 | (误调 + 漏调 + 参数错) / 应调用次数；参数错可用 schema + 值比对 |
| 检索指标 | Recall@K、MRR、命中率 | 标准文档 ID 是否在 top-k |
| 正确率 | 端到端答案正确 | 人工标注 / LLM judge + 人工抽检校准 |
| 延迟/成本 | P50/P95/P99、token/次 | 埋点统计 |

**工程化**：

- **LLM-as-judge + 人工抽检**：judge 给初判，人工校准 judge 准确率（>90% 才可信）。
- **回归门禁**：每次 prompt/模型/检索变更跑全量评测，违规率 > 0 或核心指标下降即阻断发布。
- **线上影子评测**：抽样线上流量双跑新版本，对比指标后再切流。

---

### 13. 线上 Agent 出现大面积慢调用，排查思路和降级策略

**排查（先定位是哪一层慢，再定位为什么）**：

1. **看大盘**：P95/P99 延迟、QPS、错误率、超时率，确认是"全链路都慢"还是"某类请求慢"（按意图/产品/模型分组）。
2. **拆链路**：Agent 一次请求 = 意图识别 + 检索 + 模型首 token/生成 + 工具调用 + 排队。用 trace 看各段耗时占比。
3. **常见根因**：
   - 模型侧：供应商限流/降级、长 prompt、输出过长、重试风暴。
   - 工具侧：下游接口超时（征信/支付）、无超时设置、串行调用。
   - 检索侧：向量库慢查询、索引缺失、大 top-k。
   - 资源侧：连接池打满、线程池耗尽、Redis 慢查询、GC。
   - 流量侧：突发流量、重试放大、缓存击穿。
4. **对比变更**：查最近发布/配置变更/模型版本切换，优先回滚可疑变更。

**降级策略（分层）**：

- **入口**：限流（按用户/租户/接口）、排队 + 快速失败、非核心请求降级。
- **模型**：切小模型/备用供应商、限制 max_tokens、关闭非必要二次校验、缩短上下文。
- **检索**：降 top-k、关闭 rerank、只走 ES 关键词检索、读缓存。
- **工具**：超时 + 熔断（Hystrix/Sentinel），失败返回"稍后重试"而不是阻塞；非关键工具并行改异步。
- **功能降级**：复杂任务走"固定话术 + 转人工"，保证可用性优先。
- **兜底**：兜底文案、人工客服入口、幂等重试队列。

**长期改进**：全链路 trace + 告警（延迟/错误/成本）、压测、超时预算（总预算分配到各节点）、缓存与预热、灰度发布。

---

## 七、模型微调与算法

### 14. SFT 和 LoRA 在金融场景里怎么用，什么时候值得微调，什么时候别微调

**概念**：SFT 是全参/部分参数监督微调，用"指令-回答"配对让模型对齐任务格式与话术；LoRA 是低秩适配，只训练少量旁路参数（A/B 矩阵），成本低、可多任务切换。

**金融场景适合微调的情况**：

- **稳定格式/风格**：合规话术、报告模板、结构化输出（但结构化优先用 Function Calling / JSON schema）。
- **领域术语与推理习惯**：金融术语理解、产品对比的固定分析框架（且 RAG 无法覆盖）。
- **小模型替代**：用 7B/14B 微调替代大模型做高频简单任务，降本降延迟。
- **私有数据不可外发**：数据不能给第三方 API，只能本地微调。

**不建议微调的情况**：

- **知识类问题**：产品利率、条款会变，RAG + 知识库更新更快更可控；微调记知识易过时且无法溯源。
- **样本不足/质量差**：少于几千条高质量样本，微调收益低还易过拟合、灾难性遗忘。
- **规则/合规约束**：应放代码层规则引擎，不要指望微调"记住"红线。
- **快速迭代期**：prompt 一天改三次时，微调跟不上；先用 prompt + few-shot 验证需求。
- **需要强可解释/可审计**：微调后的行为难归因。

**落地建议**：

- 顺序：**prompt 工程 → RAG → 工具调用 → 微调**，逐层验证再上微调。
- LoRA 优先（r=8~64，alpha 2r），多任务用多 adapter 热切换；效果不够再考虑全参 SFT。
- 数据：人工标注 + 线上高质量对话蒸馏，做去重、去噪、合规清洗；训练/验证/测试按业务分层。
- 评测：微调前后跑同一套评测集（准确率、幻觉率、违规率、格式合规率），并做通用能力回归防止遗忘。
- 安全：微调数据脱敏，输出侧仍保留合规过滤层。

---

### 15. 手撕算法：给你一个字符串表达式，里面有括号和加减，判断是不是合法金融规则表达式，并输出解析树思路

**思路：词法分析 → 递归下降 / 调度场算法 → 构建 AST，同时做语法校验。**

语法（BNF）：

```
expr   := term (('+'|'-') term)*
term   := factor
factor := NUMBER | IDENT | '(' expr ')'
```

- 合法性规则：括号配对、运算符不能开头/结尾/相邻、标识符合法（字母开头）、数字格式合法、深度限制（防栈溢出）、字符白名单。
- 解析树：`('+'|'-')` 建二元节点，括号只影响结合结构；输出前序遍历即可。

```python
import re

TOKEN_RE = re.compile(r'\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_]\w*)|([()+\-]))')

def tokenize(s):
    pos, tokens = 0, []
    while pos < len(s):
        m = TOKEN_RE.match(s, pos)
        if not m:
            raise ValueError(f"非法字符: {s[pos]!r}")
        num, ident, op = m.groups()
        tokens.append(("NUM", num) if num else ("ID", ident) if ident else ("OP", op))
        pos = m.end()
    return tokens

class Parser:
    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None)

    def eat(self, kind=None, val=None):
        k, v = self.peek()
        if k is None:
            raise ValueError("表达式意外结束")
        if kind and k != kind or val and v != val:
            raise ValueError(f"期望 {val or kind}，实际 {v}")
        self.i += 1
        return v

    def expr(self):
        node = self.factor()
        while self.peek() == ("OP", "+") or self.peek() == ("OP", "-"):
            op = self.eat("OP")
            node = (op, node, self.factor())
        return node

    def factor(self):
        k, v = self.peek()
        if k == "NUM":
            self.eat("NUM"); return ("num", float(v))
        if k == "ID":
            self.eat("ID");  return ("var", v)
        if (k, v) == ("OP", "("):
            self.eat("OP", "(")
            node = self.expr()
            self.eat("OP", ")")
            return node
        raise ValueError(f"非法 token: {v}")

def is_valid_rule(s: str):
    try:
        p = Parser(tokenize(s))
        tree = p.expr()
        if p.i != len(p.tokens):
            return False, None, "存在多余内容"
        return True, tree, None
    except ValueError as e:
        return False, None, str(e)
```

示例：`"age > 18"` 不在本题范围（只考加减括号），`"(a + b) - 2"` → `('-', ('+', ('var','a'), ('var','b')), ('num', 2.0))`。

**面试加分点**：

- 说明复杂度：O(n) 时间、O(d) 空间（递归栈深度）。
- 防御：空串、深层嵌套（限制 depth ≤ 100）、超长输入、连续运算符（如 `a++b`）全部拒绝。
- 若要支持乘除/比较运算，按优先级分层扩写文法（expr → term → factor），本质不变。
- 生产环境可用"白名单文法 + AST 校验"替代 eval，绝不能直接 `eval()` 用户输入。

---

## 八、扩展补充：CI/CD（Agent 项目工程化）

### 16. AI Agent 项目的 CI/CD 怎么做，和传统后端有什么不同

**核心差异：Agent 的"线上行为"由三类产物共同决定——代码、Prompt、模型（含检索索引/知识库版本）。后两者不改代码也能改变线上效果，所以必须一起进流水线、一起版本化、一起回滚。**

**流水线分层**：

| 阶段 | 内容 | 常用工具 | 时长目标 |
|---|---|---|---|
| 静态检查 | lint、类型检查、工具 schema 可导入性校验 | ruff / mypy / eslint / Checkstyle | 秒级 |
| 单测 | 工具函数、解析器、状态机、幂等逻辑 | pytest / JUnit | 分钟级 |
| 构建 | 镜像分层构建、依赖锁定、SBOM、漏洞扫描 | Docker Buildx / Maven / **Trivy** / **Snyk** / gitleaks | 分钟级 |
| **评测门禁（核心）** | 跑离线评测集，指标对比基线 | **promptfoo**、**DeepEval**、**RAGAS**、LangSmith / LangFuse、自建 eval runner | 十分钟级 |
| 部署 | 蓝绿 / 金丝雀，按比例放量 | **Argo CD / Argo Rollouts**、K8s、GitHub Actions / GitLab CI / Jenkins | — |
| 发布后观测 | 对比 P95、错误率、token 成本、负反馈率，异常自动暂停 | Prometheus + Grafana + LangFuse | 持续 |

**评测门禁（必须阻断的条件示例）**：

- 违规率 > 0（金融场景一票否决）
- 幻觉率、工具误调用率高于基线 + 阈值
- 检索 Recall@K 下降超过 2 个点
- 核心用例通过率下降
- 评测时固定 `temperature=0`、固定模型版本、固定随机种子，保证可比；LLM-as-judge 需人工抽检校准。

**关键工程实践**：

1. **Prompt 版本化**：prompt 以文件形式进 Git（或 LangSmith Prompt Hub / promptfoo 管理），变更走 PR Review + 评测门禁；禁止直接在数据库改生产 prompt。
2. **模型版本固定**：pin 到具体 model id/version，供应商升级或换模型必须重跑评测再切，不能"自动跟随最新版"。
3. **知识库/索引版本化**：构建新索引写入新物理索引，然后用 **ES index alias 原子切换**；回滚切回旧 alias，避免全量重建期间不可用。
4. **配置与密钥**：secrets 用 Vault / K8s Secret / CI 变量，仓库只存 `.env.example`；环境分 dev / staging / prod。
5. **数据与记忆 schema 兼容**：DB/记忆表用 expand-contract 迁移（先加字段 → 双写 → 切读 → 删旧），保证可回滚。
6. **发布回滚**：release 版本绑定"镜像 tag + prompt 版本 + 模型版本 + 索引版本"四元组，回滚一键切回。
7. **数据闭环**：线上 bad case 自动落库成候选评测样本，人工审核后进回归集，实现"线上问题 → 评测集 → 门禁"闭环。

**最小可用流水线示意（GitHub Actions 精简版）**：

```yaml
name: agent-ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install uv && uv sync
      - run: ruff check . && mypy app
      - run: pytest -q
  eval-gate:            # 只有评测通过才允许构建生产镜像
    needs: test
    runs-on: ubuntu-latest
    steps:
      - run: python evals/run_eval.py --baseline evals/baseline.json
        env:
          LLM_API_KEY: ${{ secrets.LLM_API_KEY }}
      - run: python evals/check_gate.py   # 违规率>0 / 指标下降则 exit 1
```

### 17. Prompt / 模型 / 知识库变更怎么做灰度和回滚

1. **配置中心/开关**：用 Apollo、Nacos、LaunchDarkly 或自研 feature flag，按 `user_id / 租户 / 渠道 / 百分比` 切流，prompt 版本作为配置项下发。
2. **金丝雀**：1% → 5% → 20% → 50% → 100%，每档观察 15~30 分钟，指标异常自动回滚（Argo Rollouts 的 AnalysisTemplate 可自动判定）。
3. **影子双跑**：新版本不对外返回，只抽样双跑对比输出（一致性、合规、延迟），重点看"答案差异率"。
4. **知识库回滚**：alias 切回旧索引即可秒级回滚；旧索引保留 N 天再删除。
5. **模型回滚**：模型路由层维护 primary/fallback，配置化切换；保留上一版本可用端点。
6. **回滚演练**：把回滚脚本纳入流水线并定期演练，避免真出事时"回滚不可用"。
7. **审计**：每次变更记录变更人、评测报告、发布比例、回滚原因，满足金融合规审计要求。
