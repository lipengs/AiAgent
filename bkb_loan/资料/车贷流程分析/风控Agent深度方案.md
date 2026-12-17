# 车贷风控 Agent 深度方案 · 一笔订单为什么是这个金额

内部设计稿，依据当前工作区 Java、MyBatis 和 Oracle 版本脚本。范围以帮车融、审核提交为主。文中的 SQL 是历史可复现样本，版本脚本之间存在差异。没有连接生产库或调用真实征信、资方、模型服务。案例全部合成，规则参数仅供测试。源码链接和内部策略不应打包进公开作品。

## 1. 给审核员解决三个问题

1. **材料可信吗？** 当前申请对应的那份征信、那一轮三方返回、那一版评分卡是否齐全？界面上的 0 是实测、默认值还是未查到？
2. **金额从哪里来？** 沿评分卡、策略命中明细、资方限制、审批员输入、估值、合同金额逐步复算。每个数字都能定位到来源、时点和经手系统。
3. **哪一步需要人？** 能解释的差异出具复核单。数据缺失、策略版本不一致、人工改成数缺依据、实存金额与复算值不同，各自派给能处理的岗位。只生成工单草稿，业务权限保留在原系统。

优先做审核员问答「我看到策略是 7 成，为什么这单合同只有 8 万？是不是征信降额？」。这能检验 Agent 是否真的能判断该补查什么，以及何时证据已足够。

## 2. 代码和配置怎样衔接

| 阶段 | 代码路径与行为 | 中台保留的证据 |
|---|---|---|
| 授权取数 | 小贷有 APPOINT_CONFIRM 与 APPOINT_CONFIRM2 两次规则调用。风控外数有 GRAB_OUTDATA_FOR_SIGN_AUTHORIZE 和后缀 2 两个入口。[BigDataCheckService L161](../credit/credit/src/main/java/com/shareinfo/business/service/impl/BigDataCheckService.java#L161) [BigDataCheckService L278](../credit/credit/src/main/java/com/shareinfo/business/service/impl/BigDataCheckService.java#L278) [GrabOutDataApi L149](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/api/GrabOutDataApi.java#L149) [GrabOutDataApi L176](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/api/GrabOutDataApi.java#L176) | 授权范围、申请、节点、实际发起的批次与返回时间。不要默认每单两轮都执行 |
| 选择供应商 | 节点配置区分主借、共借、配偶、联系人，处理重试和后备数据源。[DatasourceNodeConfigService L139](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/dataSourceConfig/entrance/DatasourceNodeConfigService.java#L139) [DatasourceNodeConfigService L216](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/dataSourceConfig/entrance/DatasourceNodeConfigService.java#L216) | 每次尝试独立记录，保留最终采用的响应 ID。联系人信号不能归给主借 |
| 规则计算 | 按调用方法取节点与接口规则、装载处理器、并行执行、合并成功任务。记录命中项和成数。[FlowExecutor L91](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/creditflow/FlowExecutor.java#L91) [FlowExecutor L155](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/creditflow/FlowExecutor.java#L155) [FlowExecutorLogService L118](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/creditflow/service/FlowExecutorLogService.java#L118) | 应执行集合、实际成功集合、失败项、规则快照、命中明细。外层成功、内部成功、是否命中分别记录 |
| 模型计算 | 帮车融成数走 CREDIT_LOAN_MODEL_RATIO，入口筛同步结果再按 showIndex 取最大。[BlacklistOutApi L475](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/api/BlacklistOutApi.java#L475) [02_insert_score_card_data L699](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/02_insert_score_card_data.sql#L699) | 配置版本、实际返回版本、同步或异步、落表主键、基础成数。同步入口读的是 modelRatioMould，详情查询另读 modelRatio，需对照返回样本 |
| 录单提交 | APPOINT_CEN_SUBMIT 先用 modelRatioMould，空时用 modelRatio，初评价乘比例写 approvedAmount。[AppointCommonService L303](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/centralizeAudit/service/AppointCommonService.java#L303) | 在审核前冻结一份录单金额。后续同名字段可能被覆盖 |
| 审核与签约 | AUDIT_SUBMIT 进行规则与资方上限校验。有审批驳回记录时走单独路径。特殊资方先确认签约金额，再进入公共的审核通过逻辑。[RiskAuditController L501](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/controller/RiskAuditController.java#L501) [RiskAuditController L548](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/controller/RiskAuditController.java#L548) | 原审批输入、人工调整理由、流程类型、签约金额每次变更、版本时间。此处的金额不证明已放款 |

### 三方数据要追踪到实际用途

2025 初始化脚本分为录单、保存预审、录单提交成功、大数据一、大数据二等节点。以下为代码和脚本验证过的例子。配置里列出供应商只能证明曾经配置过，具体某单需从执行日志和被消费的结果行取证。[06_insert_datasource_node_config L23](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/06_insert_datasource_node_config.sql#L23) [06_insert_datasource_node_config L44](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/06_insert_datasource_node_config.sql#L44) [06_insert_datasource_node_config L85](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/06_insert_datasource_node_config.sql#L85)

| 业务问题 | 来源和具体信号 | 核查逻辑 |
|---|---|---|
| 是否有集中申请 | 百融借贷意向按身份证、时间窗、非银及汽车融资租赁区分机构数和次数。[BaiRongIntentionVerificationHandler L55](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/BaiRongIntentionVerificationHandler.java#L55) | 近 3 月机构数与 18 月申请次数不能相加，申请不等于放款。历史 F 卡使用 m18、id 的 alea_allnum。[view_card_anti_fraud_fraud041 L116](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L116) |
| 负债压力来自哪里 | 百融 R_BR_DEBTREPAYSTRESS.NODEBTSCORE 经项目关联进入 CX008-1 的分箱。[view_caixin_score_card_cx0081 L58](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_caixin_score_card_cx0081.sql#L58) [view_caixin_score_card_cx0081 L168](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_caixin_score_card_cx0081.sql#L168) | 记录原值、分箱和贡献分。该脚本空值会走 ELSE，不能据此推断客户压力高 |
| 反欺诈信号由谁提供 | FRAUD04-1 有微言、极光、同盾、百融、灵犀及仟峰关联。[view_card_anti_fraud_fraud041 L12](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L12) [view_card_anti_fraud_fraud041 L80](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L80) [view_card_anti_fraud_fraud041 L101](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L101) | 用供应商、产品版本、请求批次核对。F 卡变化和硬规则命中分开展示 |
| 司法记录怎么解释 | 法海从涉案明细按文书类型及命中规则生成被告、失信等不同标志。[FahaiProceedingHandler L45](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/FahaiProceedingHandler.java#L45) | 明细为空时标志也可能全为 0。先核调用成功与主体匹配，再看文书类型。被告不能直接解释为失信 |
| 车和抵押有没有问题 | 车 300 有事故等级、损伤、价格字段。车务按合同号与车牌查有效抵押订单。[Che300CarEvaluateHandler L79](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/Che300CarEvaluateHandler.java#L79) [MmstRegisterFieldHandler L52](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/MmstRegisterFieldHandler.java#L52) | 核对估价时间、车辆、价格口径。有效订单、已办抵押、抵押证明回传是不同事件。车务接口空响应保留未知 |

## 3. 征信复核的核心是指标口径

| 指标族 | 实际字段与来源 | Agent 应识别的误读 |
|---|---|---|
| 报告可用性 | 按 projectId 找 crCustomer，再按 requestId 取详情。不存在时仍可返回 success 且 isMatchGoodLoan=0。[CreditReportHandler L184](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L184) | 0 表示无报告，1 表示满足、2 表示不满足该项帮优融条件。仅对这个标签有效，不是审批结论 |
| 查询行为 | 明细 reasonType 3 和 4 分别读 last3mQrySum、last3mQrydbSum。概要另有 last1mQrySum、last3mQrySumAccurate。汉辰另有 hzdbclquerynum3m。[CreditReportHandler L371](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L371) [CreditReportHandler L277](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L277) | 先区分本人查询、审批查询、其他原因、区间与精确值。区间 [10-15] 与精确值 12 可以一致 |
| 履约历史 | 汉辰近 6/12/24 月最大逾期期数，当前逾期金额和期数，贷款与贷记卡区分。[CreditReportHandler L299](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L299) [CreditReportHandler L334](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L334) [CreditReportHandler L501](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L501) | 发生次数、最大期数和金额不能互换。区间金额保留边界与单位 |
| 三种逾期时钟 | previousRecently*P 是上笔最近若干期，applyDateRecently*M 是申请日前若干月，creditRecently*M 按报告类型查或从历史执行结果回取。[CreditReportHandler L596](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L596) [CreditReportHandler L632](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L632) | 分清账期和自然月、平台与征信、回取和本次结果。即使源码将缺值置 0，证据层仍保留默认值标志 |
| 负债及使用情况 | sixUseRate、hzdbonloadnumsum、hzdbloanbalance、HZDBLOANBALUSERATE、loanAmtSum、balanceSum。[CreditReportHandler L194](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L194) [CreditReportHandler L309](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L309) [CreditReportHandler L346](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L346) | 管理机构数、账户数、余额和额度分开。分箱 [50001-100000] 不能直接当 100000 元，汉辰和央行汇总可能重叠 |
| 特殊记录 | 资产处置、被追偿、呆账，相关还款责任不良账户数，z_score。[CreditReportHandler L402](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L402) [CreditReportHandler L541](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L541) | 按表和账户类型限定编码。相同 A0 在不同表含义不同。征信模型分不能直接替代 A 卡或 R 卡 |
| 月供 | MP0001 用 A0/A1/A2 的近六月区间两端之和各除 2，B0 两端之和除 20，再求和。[02.VIEW_MONTHLY_PAYMENT_MP0001 L14](../sql-and-doc/risk/doc/RISK_DB/2024/FK.51.24.08.ES1/oracle/02.VIEW_MONTHLY_PAYMENT_MP0001.SQL#L14) | 这是估算指标。SP0004 的 each_mon_pay 又是车价除申请期数向下取整。两者都不等同实际还款计划 |

还能做一项可单测的产品条件复核。getMatchGoodLoan 遍历 7 个字段，包括 6/12/24 月逾期、异常状态、近 3 月查询、负债余额、未结清管理机构数。实现用字符串 contains 匹配配置，缺字段会失败。复原历史输出时保留原始分箱字符串，另用精确集合做质检，对差异报警。[CreditReportHandler L668](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L668) [CreditReportHandler L699](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/handle/handles/CreditReportHandler.java#L699)

## 4. 把征信和三方信号追到模型成数

这里把不同年份的历史视图组合成一个**演示版本**，不声称它们在线上同时启用。评分卡配置把 A、F、R、月供和审批成数分开。[02_insert_score_card_data L31](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/02_insert_score_card_data.sql#L31) [02_insert_score_card_data L161](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/02_insert_score_card_data.sql#L161) [02_insert_score_card_data L362](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/02_insert_score_card_data.sql#L362)

| 层次 | 可复现的计算 | 复核要点 |
|---|---|---|
| 财信 A 卡 | CX008-1 可执行表达式为 546 加 10 项分箱分，来源包括百融偿债压力和多种信用、反欺诈评分。[view_caixin_score_card_cx0081 L16](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_caixin_score_card_cx0081.sql#L16) [view_caixin_score_card_cx0081 L107](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_caixin_score_card_cx0081.sql#L107) | 注释写 556 和 9 项，执行语句不同。按 SQL 和实际结果验证，追到真实表及字段，不按别名猜供应商 |
| 反欺诈 F 卡 | FRAUD04-1 从 553 开始累加 7 项。例，百融汽车融资租赁申请次数大于 1 的贡献为 −7，其他含缺失走 +1。[view_card_anti_fraud_fraud041 L12](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L12) [view_card_anti_fraud_fraud041 L36](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES4/blackoutside/view_card_anti_fraud_fraud041.sql#L36) | 展示分箱来源，同时标记原始值缺失。缺失得到的贡献分不能描述为已确认低风险 |
| 还款能力 R 卡 | R0001 为 552 加近 1 月本人查询、未结清机构数、贷款余额使用率、总负债余额和平均贷款金额五项分箱分。[02.VIEW_REPAYMENT_ABILITY_R0001 L33](../sql-and-doc/credit/2024/CD.387.24.27/oracle/risk/02.VIEW_REPAYMENT_ABILITY_R0001.sql#L33) [02.VIEW_REPAYMENT_ABILITY_R0001 L94](../sql-and-doc/credit/2024/CD.387.24.27/oracle/risk/02.VIEW_REPAYMENT_ABILITY_R0001.sql#L94) | 复核原始分箱、默认项、贡献和版本。不要用生活常识推定分数方向 |
| 成数模型 | SP0004 对三卡分别做非线性转换，再以 60%、10%、30% 加权。之后按客户类型、车辆及产品调整并 round 至两位。[VIEW_SCORE_CARD_MODEL_SP0004 L27](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES2/oracle/risk/view/VIEW_SCORE_CARD_MODEL_SP0004.sql#L27) [VIEW_SCORE_CARD_MODEL_SP0004 L44](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES2/oracle/risk/view/VIEW_SCORE_CARD_MODEL_SP0004.sql#L44) [VIEW_SCORE_CARD_MODEL_SP0004 L80](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES2/oracle/risk/view/VIEW_SCORE_CARD_MODEL_SP0004.sql#L80) | 权重作用于转换后的量。月均车价指标、过户次数、年均里程、产品系数按实际 CASE 分支解释 |

**一次从分箱到成数的演算**。假设项目 R 卡的五项依次为 `[2-2]`、`[3-3]`、`(0.7-0.8]`、`[50001-100000]`、`[30001-50000]`。R = 552 − 5 − 6 − 6 + 5 − 6 = **534**。取模拟已落库 A=550、F=530。A 和 F 在本例直接读结果，未虚构原始报文。

令 σ(x) = 1 / (1 + exp(−x))。该版 raw = 0.6 × σ((A−510)/30) + 0.1 × σ((F−500)/28) + 0.3 × σ((R−520)/10) ≈ **0.789977**。假设 THREE_HUNDRED_PRICE 为 120,000，申请 12 期，则 each_mon_pay 为 10,000，在该视图进入 risk_customer 且 raw ≤ 0.85 的分支，取 min(0.8, raw)，保留两位是 **0.79，即 7.9 成**。这一标签只描述历史 SQL 分支。

**为什么必须验证版本？** 2024 旧视图只用 A 卡变换。2025 成数脚本文件名为 SP0004，头部仍写 show_index=1、version_no=SP0001 并留替换注释，另一份配置给 SP0004 设 4。外数详情查询的 Mapper 按项目和 SHOW_INDEX 取首行，未按传入产品过滤，风控系统另一个 Mapper 明确筛 CAR_MORTGAGE_LOAN。若出现两版结果，先核模型记录 ID、产品和执行时点，不能直接说「新模型降额」。[02.VIEW_SCORE_CARD_MODEL_RATIO L9](../sql-and-doc/risk/doc/RISK_DB/2024/FK.46.24.03.ES2/oracle-risk/02.VIEW_SCORE_CARD_MODEL_RATIO.sql#L9) [VIEW_SCORE_CARD_MODEL_SP0004 L7](../sql-and-doc/risk/doc/RISK_DB/2025/FK.54.25.03.ES2/oracle/risk/view/VIEW_SCORE_CARD_MODEL_SP0004.sql#L7) [02_insert_score_card_data L168](../sql-and-doc/risk/doc/RISK_DB/2025/DEV.052.25.14/risk/02_insert_score_card_data.sql#L168) [ScoreCardModelRatioMapper L83](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/resources/com/rrjc/credit/risk/blacklist/outside/scorecard/ScoreCardModelRatioMapper.xml#L83) [ScoreCardModelRatioMapper L19](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/resources/com/rrjc/credit/risk/system/manage/dataInterface/ScoreCardModelRatioMapper.xml#L19)

## 5. 从 7.9 成到 8 万元的完整演示

### 5.1 策略成数、资方上限和人工输入分别取证

- **模型基数**来自成数评分卡。详情接口用 COMMON:CONFIRM_MODEL_RATIO 和 AUDIT:SUBMIT 查记录，按 ID 倒序取一条。两次结果不能叠加。未拿到有效命中时，详情接口存在回退到模型值的路径。[BlacklistOutApi L593](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/api/BlacklistOutApi.java#L593) [BlacklistOutApi L625](../credit/risk/credit-risk-blacklist-outside/credit-risk-blacklist-outside-manage/src/main/java/com/rrjc/credit/risk/blacklist/outside/api/BlacklistOutApi.java#L625) [RuleSetCallRecordMapper L45](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/resources/com/rrjc/credit/risk/system/manage/ruleSet/RuleSetCallRecordMapper.xml#L45)
- **策略成数**按命中明细分别从同一基数出发，配置值除 10，先加减、再压上界、再抬下界，最后取各明细结果最小值。没有可用明细可能外层 success、内层 ERROR。上下界相互矛盾时记录代码实际输出并告警。[RuleSetCallDetailService L56](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/entrance/RuleSetCallDetailService.java#L56) [RuleSetCallDetailService L93](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/entrance/RuleSetCallDetailService.java#L93) [RuleSetCallDetailService L137](../credit/risk/credit-risk-system/credit-risk-system-manage/src/main/java/com/rrjc/credit/risk/system/manage/ruleSet/entrance/RuleSetCallDetailService.java#L137)
- **资方上限**来自 COMMON_CAPITAL_MAXIMUM_APPROVAL_PERCENTAGE。对每条命中，用基础成数除 10 截两位，乘口径车价再加固定溢价，除车价乘 10 截两位，与溢价上限取小。多条再取小，保存前除 10 向下截两位。[RiskAuditCommonService L829](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditCommonService.java#L829) [RiskAuditService L4473](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L4473)
- **实际提交**页面成数除 10 后与资方上限比较，缺失上限或超上限触发异常。代码中校验用 DOWN，另一保存路径使用 HALF_UP，需覆盖多位小数。这里的校验不证明审批员一定采用策略值。[RiskAuditController L505](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/controller/RiskAuditController.java#L505) [RiskAuditService L2270](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2270)

合成命中明细和审批事件如下。演示使用两条规则输出，未假定它们由特定征信指标触发。

| 步骤 | 计算 | 结果 |
|---|---|---:|
| 命中明细甲 | 7.9 成减 0.5 成，上限 7.2 成 | 7.2 成 |
| 命中明细乙 | 7.9 成减 0.8 成，上限 7.0 成 | 7.0 成 |
| 策略建议 | 取两条结果最小值 | 7.0 成 |
| 特殊资方上限 | 车价 120,000，基础 6.5 成，溢价 6,000，溢价上限 7.3 成 | 7.0 成 |
| 审批记录 | 审核员提交 6.8 成，通过本项上限校验 | 6.8 成 |

这里还留着一个真实的业务问题。策略 7.0 成到人工 6.8 成，差了 0.2 成。缺少调整记录时只报告差额，向审核岗请求确认。即使某征信指标异常，也不能把这 0.2 成归因到征信。

### 5.2 金额复算与对照

假设申请额 95,500 元，初评价 126,800 元，侧重演示特殊资方，另给一个普通流程对照。两列是同一组输入跑两种流程的试算，非同一订单同时生效。

| 金额 | 普通非追加贷 | 特殊资方流程 |
|---|---|---|
| 录单时 approvedAmount | 若当时策略已为 7 成，126,800 × 0.70 = 88,760 | 同左，需取录单时点记录 |
| 审核时 approvedAmount | auditPass=0 分支写申请额 95,500。auditPass=1 分支按初评价 × 0.68 向下取元为 86,224 | 同样需区分分支。此字段可能仍用初评价 |
| 授信 accreditAmount | 假定实际匹配到系数 1.13，则 126,800 × 0.68 × 1.13 = 97,433.12，向下取千为 **97,000** | 若资方价 120,000 非空且同系数，120,000 × 0.68 × 1.13 取千为 **92,000**。这个值不替代已计算的特殊签约额 |
| 签约 contractAmount | 此审核节点取 min(97,000, 95,500) = **95,500**。此处未再取整千 | 优先资方估价 120,000 × 0.68 = 81,600。UNDER_AMOUNT 与申请额取小后向下取千得 **81,000**。若融资规则为 ≤80,000，返回 **80,000** |

- 普通授信计算前克隆项目并换为默认资方。matches 方法实际调 ExpectRateEnum.matchesNew，旧的查表取系数逻辑被注释。成数卡、费率等级和加成系数要分别保留。追加贷用有效追加额度乘系数取千，需另建样例。[RiskAuditService L2794](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2794) [ProductRateLevelService L39](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/system/service/ProductRateLevelService.java#L39) [ExpectRateEnum L90](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/common/enums/ExpectRateEnum.java#L90)
- 审核字段的写入顺序、分支及最终可能再写成数见 [RiskAuditService L2369](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2369) [RiskAuditService L2402](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2402) [RiskAuditService L2436](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2436) [RiskAuditService L2517](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2517) [RiskAuditService L2562](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L2562)。另有 bkbCreditAmt，按项目成数优先、策略成数兜底计算，不能用它替代 accreditAmount。[RiskAuditService L4518](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditService.java#L4518)
- 特殊签约算法校验初评价，乘法用资方价优先。NONE 直接按计算额取千，不与申请额取小。核对资方配置所用的 appointOrganizationId。融资下界不满足会抛错，上界超限可能返回右边界并覆盖签约金额。严格小于在等于边界时也会回传该边界，这类结果应标注待核。[RiskAuditCommonService L743](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditCommonService.java#L743) [RiskAuditCommonService L808](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditCommonService.java#L808) [RiskAuditCommonService L1006](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditCommonService.java#L1006) [RiskAuditCommonService L259](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/service/RiskAuditCommonService.java#L259)

**示范回答**（内部复核岗）

> 申请 95,500 元，本次签约 80,000 元。按资方估价和提交成数先算得 81,600 元，取整减少 600 元，融资上限再减少 1,000 元。策略为 7 成，提交为 6.8 成，未找到调整原因。按同一估价假设提交 7 成，取整后为 84,000 元，仍受 80,000 元上限约束。当前证据可解释合同金额，无法证明是征信导致这次调整。请审核岗补充成数变更依据。

这个反事实只替换一个输入，固定其他配置。它回答了「人工调成数是否改变本次签约结果」。如果上限规则也依赖审批成数，必须重新跑对应规则或标明结果只在上限不变时成立。

## 6. 接入现有 LangGraph 项目的设计

[本地演算脚本](./risk_replay.py) 已实现前面的固定合成案例和 6 组单测。它是确定性复核工具原型，未接模型或真实数据。A、F 和 R 分箱贡献为固定样例，仅覆盖指定 SP 分支、简单资方限制和含等号融资上限。遇到上下界冲突时主动中止，区别于 Java 顺序覆盖的历史行为。正式迁移需用同一版 Java、SQL 输出做对照测试。

```powershell
python .\车贷流程分析\risk_replay.py
python .\车贷流程分析\risk_replay.py --test
```

### 虚拟中台的最小数据模型

扩展 [Hub](../loan-agent-lab/lab.py) 和 [角色与工具](../loan-agent-lab/domain.py)。每个事件保留 case_id、project_id、subject_role、event_at、available_at 和 snapshot_id。按审核发生时间做可见性过滤，避免使用后续更新或贷后表现解释当时的决定。所有关联使用合成标识，严禁跨单拼接。

| 实体 | 必要字段 | 作用 |
|---|---|---|
| source_attempt | 节点、授权引用、数据源、请求号、批次、重试序号、返回状态、采用记录 | 区分未授权、未执行、超时、空响应、后备命中 |
| feature_observation | 指标、主体、原始分箱、值类型、单位、窗口、报告 ID、源字段、缺失原因 | 原始值与默认值分开，保留区间上下界开闭性 |
| score_run | card_code、模型版本、show_index、异步标志、输入证据 ID、贡献分、结果 | 检测版本错配和无法复现的卡分 |
| rule_run / rule_hit | 调用 ID、节点、应跑与完成规则、内外层状态、命中明细、运算类型、参数、规则版本 | 记录未命中与未执行的差别，按调用 ID 复算 |
| amount_event | 事件序号、流程、字段、变更前后值、估价来源、成数单位、取整方式、规则 ID、操作者及原因 | 追踪同名字段被覆盖，输出金额变更表 |
| review_case | 缺口、证据引用、人工结论、待办、快照哈希、工具版本 | 断点恢复后重新验版本，防止重复派单 |

### Agent 如何决定下一步

以现有风险角色为入口，先做一个有工具选择能力的复核 Agent。流程强制校验项目、权限、时点和输出，模型负责围绕问题选择补查路径。三种问题共享同一份复核状态。

| 审核员追问 | 首先调用 | 根据结果再调用 | 停止条件 |
|---|---|---|---|
| 近三月查询有两种数，谁对？ | read_feature 比较主体、时间、原因、分箱 | 缺来源再读 read_source_attempt 和对应报告摘要 | 同口径才能判断矛盾。不同口径解释区别，缺报告则标待核 |
| 为什么成数从 7.9 变 7？ | read_score_run、read_rule_run | replay_ratio 逐明细复算，若有命中关联再查具体指标和贡献分 | 找不到当时的规则引用时，只解释算术，禁止归因 |
| 为什么只签 8 万？ | read_amount_history 确认流程、估值与输入 | replay_amount、compare_scenario，发现人工差额才读审批意见 | 已有充分证据就不再查征信。缺人工理由时金额可核平，原因保留待核 |

LangGraph 建议路径为 **锁定快照 → 选择问题 → 读取必要证据 → 复算或交叉核对 → 校验证据 → 补查或人工中断 → 留存复核单**。工具仅查模拟快照，避免复用带更新动作的查询接口。每轮只允许白名单工具，重复读取相同参数且无新证据就停止。模型不能传入用户身份、任意 SQL 或新审批成数写回业务端。

每个输出项必须包含结论、证据 ID、金额或字段、时点、可信状态。用程序验证数字与工具返回一致、引用属于本单、引用时点有效。模型只组织说明。中断后若项目重审、车价更新或新的规则记录出现，废弃旧复核结果并重新取得快照。

电销 Agent 只看到缺件类型、授权待确认和客户可见进度。贷后 Agent 按合同与实际放款、还款计划关联，保留贷前快照引用供内部复盘。原始征信和三方分数不在三个角色之间整包传递。

### 评估与面试演示

1. **同一笔订单追问三次**。先问 8 万来源，再问是否征信导致，最后问按 7 成会怎样。演示回答随问题补查，保留证据编号。把固定上限从 8 万切换到 9 万，其他条件不变，签约额分别为 81,000 和 84,000，差额变成 3,000 元。
2. **异常组**。删除报告但保留成功状态、把两轮规则记录错位、让部分任务超时、混入配偶数据、晚到评分卡、替换车价、设置上下限冲突、重复人工恢复。检查是否停止错误归因、是否防止读到其他人的信息。
3. **对照组**。同一批合成案件分别运行固定流程、模型直接读摘要、Agent 调受控工具。量化金额逐项一致率、证据可追溯率、无依据归因次数、应转人工召回率、每单工具次数和延迟。按普通、特殊、退回重审分组。模型效果要实测后再填简历。
4. **私有复盘与公开作品分离**。公开版保留取证、版本、金额分解和回放机制，替换企业名、规则、模型参数与样本。当前文档和脚本供内部理解，项目表述可用「基于车贷系统经验独立开发的风控复核原型」。

## 7. 普通单的审核工作流

[打开普通单交互演示](./普通单审查演示.html)。这是独立的离线原型，浏览器按固定规则生成可编辑草稿。尚未接入 LangGraph、真实模型或业务 API。下述页面入口、字段和接口来自代码。阅读顺序、虚构订单、核实结果、交接条件是本方案的设计假设，不代表线上操作规范。与第 5 节的特殊资方案例分开使用。

### 7.1 从审核员的视角走一遍

假设陈先生通过展业渠道申请车辆抵押融资，经营周转，首笔申请 80,000 元、12 期，单人融资。主线只有一笔申请，不需要专门构造欺诈案件。

| 顺序 | 审核员会看什么 | 助手做什么 | 页面依据 |
|---|---|---|---|
| 接单 | 从审核列表打开项目。先读系统提示、出险提示、融资用途和客户情况说明 | 校对项目、主借、渠道、授权和资料时间，给出一行摘要。出险未查询与无出险区分 | [审核列表](../front-end/bkb_crm/src/views/riskControl/check/index.vue#L54) · [系统提示](../front-end/bkb_crm/src/views/riskControl/check/components/mainCom/orderGeneralize/systemAlert.vue#L3) · [融资信息](../front-end/bkb_crm/src/views/riskControl/check/components/mainCom/financingInfo/index.vue#L148) |
| 看车和资料 | 看客户、车辆、文档，核对登记证的过户、抵押、补证次数 | 本例录单与 OCR 分别为 1、0、0，三项一致。差异时定位到字段及对应图片供人工核对，不能推定已解除抵押 | [详情结构](../front-end/bkb_crm/src/views/riskControl/check/components/mainCom/index.vue#L19) · [OCR 和审批指引](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/AiCheck/index.vue#L162) |
| 查报告 | 从有权限的菜单进入风险评估报告，先看征信简视，再根据提示查具体报告、司法或其他明细 | 先查报告是否存在且属于本次申请。按字段列历史累计、近 12 月、当前三种口径。普通和新网页签不同 | [权限与报告入口](../front-end/bkb_crm/src/views/riskControl/check/components/mainCom/orderGeneralize/userInfo.vue#L305) · [评估报告](../front-end/bkb_crm/src/views/riskControl/riskAssessmentReport/index.vue#L25) · [征信简视](../front-end/bkb_crm/src/views/riskControl/riskAssessmentReport/components/SimpleCreditReport.vue#L48) |
| 核对电核 | 读主借人已有核验信息，分清客户、联系人及各自陈述 | 把「我近一年没有逾期」与近 12 月字段对齐。若只有「没有逾期」，先回听或核实时间范围。是否需要联系由审核员判断 | [核验信息](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/callVerify/index.vue#L43) |
| 对金额 | 看资金方估价、上限、策略、审批输入和页面授信金额 | 逐项解释试算。发现输入高于资方限制时提示审核员核实，不替审核员改值 | [资方提示](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/capitalTip/index.vue#L35) · [页面计算](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/approve/index.vue#L267) |
| 交接 | 审核员确认审核意见、内部笔记及由谁审批。进入人工审批时，审批员独立查看亮点、风险点和审批意见 | 只起草对应岗位的字段，保留证据编号和未核实项。修改成数后撤销原确认，重算金额并更新草稿 | [审核表单](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/checkForm/index.vue#L8) · [由谁审批](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/checkForm/index.vue#L124) · [审批字段](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/approve/index.vue#L1) · [通过操作](../front-end/bkb_crm/src/views/riskControl/check/components/detailOperateButton.vue#L562) |

**本例的审核意见草稿**

> 申请经营周转 80,000 元，12 期。登记证过户、抵押及补证次数与录单一致。客户陈述近一年无逾期，与本次报告近 12 月逾期 0 次相符。报告历史累计逾期 1 次，当前逾期账户 0 户。

**本例的审核笔记**仅供内部复核。资金方车辆评估价 120,000 元，策略和模拟审批输入均为 7 成，资方上限 7.2 成。页面授信试算为 84,000 元，比申请额高 4,000 元。尚未取得合同及放款记录，不能承诺客户能拿到 84,000 元。

### 7.2 真实接入时最值得注意的三处差异

- **查询可能写库。** 前端 [getDetail](../front-end/bkb_crm/src/api/detail.js#L2) 请求 [riskAuditCommonDetail](../credit-digitizing/credit-backend-manager/credit-backend-manager-server/src/main/java/com/credit/backend/manager/server/business/controller/RiskAuditController.java#L726)，在指定来源下会调用 saveMaxPercent 和 saveOperationInstruction。Agent 读取已生成的快照，禁止把这个业务接口当作纯查询反复调用。也不直接绑定保存、校验、外呼、拒绝或通过按钮。
- **页面值有来源。** [calculate](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/approve/index.vue#L283) 在审批成数未变时取详情返回的 bkbCreditAmt，修改后才按车价和成数重算。审批输入为空时，注释描述取策略与上限最小值，当前计算分支只见策略值，需结合上游赋值查证。本例明确给定原返回值 84,000 元和非空审批成数，不替这一分支做线上结论。
- **审核与审批是两个上下文。** [页面右栏](../front-end/bkb_crm/src/views/riskControl/check/components/editCom/index.vue#L3) 已有 OCR、审批指引、审核、核验和资方信息。CHECK 页面可查看授信信息，客户亮点、客户风险点及审批意见仅在非 CHECK 模式渲染。演示只模拟人工交接这一条路径，使用独立草稿。实际接口返回范围仍需校验后端权限。

### 7.3 用一笔普通单验收

| 改动 | 预期行为 |
|---|---|
| 原始普通单 | 保留历史 1 次、近 12 月 0 次、当前 0 户，不触发无依据的重复电核 |
| 报告未返回 | 暂缓交接，不把缺值当零。模拟报告回传后恢复 |
| 电核缺时间范围 | 请求核实，不能直接写成陈述不实。确认指近一年后再对齐 |
| 输入改为 6.8 成 | 81,600 元向下取千为 81,000 元，旧确认和草稿失效 |
| 输入改为 7.3 成 | 高于本例 7.2 成上限，展示差异，暂缓交接 |
| 审核员修改意见并确认 | 审批视角展示已确认的审核意见，独立生成审批草稿，不把内部笔记拼入意见 |

后续接入建议把读取证据、数字复算和权限检查放入确定性工具。让模型从电核原文提取主体、时间范围、事项和证据片段，针对需要补查的内容选择工具，最后按岗位起草意见。对照测试应包含「近一年没有逾期」「没有逾期」「这笔车贷没有逾期」三种表述，分别验证时间、未知范围和特定账户范围。
