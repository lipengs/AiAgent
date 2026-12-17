# 车贷运营 Agent 实验室

一个可复现的个人项目。以车贷业务为背景，研究三类运营人员如何跨系统取证、交接、复核。全部使用合成数据，项目内不包含生产连接、客户信息、原公司源码或内部地址。

[离线案例回放](baseline.html) · [评测原始记录](baseline.json) · [项目设计与求职路线](ROADMAP.md)

## 风控专项工作流

[设计与操作手册](RISK_AGENT.md) · [18 个场景的执行轨迹](risk_replay.html) · [LangGraph 工作流](risk_agent.py) · [证据工具](risk_tools.py) · [场景评测](risk_eval.py)

这是与下方三角色演示并列的独立风控原型。运行 `.\.venv\Scripts\python.exe risk_agent.py demo` 可离线查看。工作流按问题限制取数范围，区分时间与账户口径，核对页面试算与资方限制，异常时转人工。默认只使用合成数据和脚本规划器。

## 先演示最有价值的一个问题

客户说“我的车已经办完抵押，为什么还要我补资料？” 客服能看到质检通过，归档系统却没有匹配的证明。究竟是下载延迟、派单机构已经变更，还是客户确实缺件？

回放 `reassigned` 和 `missing_file`。两笔案例的车务质检结果相同，下一步不同。前者需要核实改派后的申请和原机构回传，后者需要核实下载任务。两者都没有足够证据直接要求客户重交材料。模型模式允许补查归档日志，最终只有内部建议，任何模式都不会发消息、审批贷款或更改账务。

## 快速运行

本工作区已创建 Python 3.12 虚拟环境。新机器先在项目目录执行以下两行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

默认离线运行。每次演示使用新的案例编号。已经建好的 demo01 留在预审节点，可直接用 show 查看。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py lab.py interview01 start --scenario reassigned
& $py lab.py interview01 accept --event interview01:0
& $py lab.py interview01 show
& $py lab.py interview01 accept --event interview01:1
& $py lab.py interview01 reject --event interview01:2
```

- `start` 创建合成案例，运行到第一处人工复核。返回工具轨迹、建议代码、证据和事件 ID。
- `accept` 认可这份内部建议，回放下一份预置的系统快照。它没有发起任何实际业务操作。若结论为 escalate，认可后停止，交给人工。
- `reject` 拒绝建议并结束本次回放。此处拒绝的是 Agent 输出，与拒绝借款申请无关。
- `show` 从 SQLite 检查点读取未完成任务，重启进程仍可查看。重复确认过期事件会报错。
- 想展示全流程可选择 `closed`，想演示贷后对账可选择 `paid_pending`。完整列表见 domain.py 的 GOLD。

## 两种执行模式

**离线基线。** Baseline 按 playbook 返回下一步操作，运行与模型相同的 LangGraph、证据校验及人工复核流程。适合开发和回归测试。因为基线和校验器共享规则，通过率只能说明这些场景按预设执行，不能作为独立智能评测。

**模型模式。** Model 使用 LangChain ChatOpenAI 和 Pydantic 结构化工具调用。必须显式传入 `--model`，并在进程环境中提供 `OPENAI_API_KEY` 和 `LOAN_MODEL`。使用兼容服务时配置 `OPENAI_BASE_URL`。仅使用合成数据与虚构案例编号，调用外部模型可能产生费用。不要将密钥写入代码。未设置真实模型时可以先运行本地协议测试。

```powershell
& $py lab.py model01 start --scenario paid_pending --model
& $py lab.py model01 accept --event model01:0 --model
# 同模式依次复核后续事件。批量模型评测会产生多次推理调用。
& $py evaluate.py --model
```

- 模型每步选择 read 或 finish。必查工具顺序由策略约束，可根据上下文补查历史沟通、前次规则、附件日志或客服工单，并生成交接摘要。
- 三类角色共用一张图和模型适配器。当前以事件类型路由角色，客户经理进件、预审、办抵、贷后服务共四种任务。每次推理只传角色目标、前序复核结论和本次已取证据。
- 服务端固定案例、事件和可用工具。非法工具、重复读取、错误结论、伪造证据 ID、超步数、模型异常均转人工。模型输出文本仍需人工复核，代码只校验结构、动作和证据 ID，不能证明摘要语义正确。
- 业务事件由模拟器预先生成，图不会自行生成审批、放款或结清事实。checkpoints 与 reviews 分库，事件 ID 防止相同确认重复写入，冲突重放会报错。当前是单机单操作者原型，没有实现多租户鉴权、生产级消息投递或跨库事务。

## 评测和代码导航

```powershell
& $py -m unittest -v
& $py evaluate.py
```

评测使用临时库，自动模拟人工确认，按每个案例的完整结论序列与 GOLD 比较。默认输出 baseline.json、baseline.html，模型模式单独输出 model.json、model.html。测试含本地 HTTP 模拟服务，可验证 LangChain 的请求和结构化解析链路，不依赖真实模型或网络供应商。

| 文件 | 读代码时重点看 |
|---|---|
| [domain.py](domain.py) | ROLES 职责、playbook 必查证据、optional_tool 补查条件、timeline 快照和 GOLD 期望 |
| [lab.py](lab.py) | Hub 受限读取、Model 模型适配器、build 图和 interrupt、resume、commit |
| [evaluate.py](evaluate.py) | 12 个合成场景、逐步回放、HTML 证据展示 |
| [test_lab.py](test_lab.py) | 跨进程恢复、过期复核、重复写入、隔离、异常输入、模型协议 |
| data/hub.sqlite | cases、events、evidence、reviews。仅本地交互运行产生 |
| data/checkpoints.sqlite | LangGraph 恢复用，thread_id 对应合成案例编号 |

本地项目从零编写。对外展示时可只复制源码、测试、文档、离线报告和依赖清单，排除虚拟环境、本地数据库、模型日志与任何真实业务资料。
