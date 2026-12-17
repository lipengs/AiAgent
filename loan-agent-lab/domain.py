"""Synthetic event scenarios. Only these fixtures feed the local demo."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class Role:
    name: str
    goal: str
    tools: tuple[str, ...]
    codes: tuple[str, ...]


ROLES = {
    "lead": Role(
        "客服进件",
        "核对客户意向、联系许可和线索归属，准备人工跟进摘要。",
        ("promote", "conversation", "prior_contact"),
        ("stop_contact", "verify_owner", "prepare_intake"),
    ),
    "audit": Role(
        "风控复核",
        "区分项目关联、授权和规则结果，给审核员列出待核对项。",
        ("project", "relation", "risk", "rule_history"),
        ("link_missing", "authorization", "rule_unknown", "review_packet"),
    ),
    "mortgage": Role(
        "风控复核",
        "核对车务申请、实际办理机构及证明归档情况，定位进度差异。",
        ("mmst", "document", "dispatch", "download_log"),
        ("reassigned", "file_pending", "review_mortgage"),
    ),
    "service": Role(
        "贷后服务",
        "核对账务与渠道反馈，处理客户还款或解押咨询，避免重复催办。",
        ("ledger", "plan", "release", "service_ticket"),
        ("partial", "reconcile", "release_pending", "resolved", "service_review"),
    ),
}

# Additional context for a human handoff. None of these can change a system status.
OPTIONAL = {
    "lead": ("prior_contact", "需要判断客户偏好或跟进时段时查历史沟通"),
    "audit": ("rule_history", "需要核查规则异常时查前次执行情况"),
    "mortgage": ("download_log", "需要定位附件下载失败时查归档日志"),
    "service": ("service_ticket", "需要排查重复工单或还款异议时查客服记录"),
}


def optional_tool(stage, facts, required):
    name, desc = OPTIONAL[stage]
    if name in facts or not facts:
        return {}
    if stage == "lead" and required[1] != "prepare_intake":
        return {}
    if stage == "audit" and "risk" not in facts:
        return {}
    if stage == "mortgage" and "document" not in facts:
        return {}
    if stage == "service" and "plan" not in facts:
        return {}
    return {name: desc}


LABEL = {
    "stop_contact": "记录拒绝联系，停止跟进",
    "verify_owner": "核实线索归属，避免多人跟进",
    "prepare_intake": "整理进件资料，交客户经理确认",
    "link_missing": "核查项目与线索关系及客户消息",
    "authorization": "核查授权签章状态",
    "rule_unknown": "规则结果不可用，转人工复核",
    "review_packet": "提交证据摘要供审核员查看",
    "reassigned": "机构已改派，核查回传对应的申请",
    "file_pending": "核查抵押附件下载及补件记录",
    "review_mortgage": "汇总办理及归档凭证，交人工复核",
    "partial": "仅部分放款，核对资金流水",
    "reconcile": "存在未核销支付，先对账并暂停提醒建议",
    "release_pending": "贷款已结清，跟进解押凭证",
    "resolved": "核对结清与解押回执后归档",
    "service_review": "提交账单问题供客服核对",
    "escalate": "证据不足或分析异常，转人工",
}


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["read", "finish"]
    choice: str = Field(description="read 时填工具名，finish 时填候选代码")
    evidence: list[str] = Field(description="finish 时给出支撑结论的证据 ID，read 时为空")
    note: str = Field(max_length=320, description="内部交接摘要，禁止作授信决定或向客户承诺")


def playbook(stage, facts):
    """Independent minimum evidence checks. Return the next required tool or a finding."""

    def value(tool, key):
        return facts[tool]["data"][key]

    required = ROLES[stage].tools[:-1]
    for tool in required:
        if tool not in facts:
            return "read", tool
        if stage == "lead":
            if tool == "promote" and not value(tool, "contact_ok"):
                return "finish", "stop_contact"
            if tool == "promote" and not value(tool, "owner_unique"):
                return "finish", "verify_owner"
            if tool == "conversation":
                return "finish", "prepare_intake" if value(tool, "wants_apply") else "stop_contact"
        if stage == "audit":
            if tool == "project" and value(tool, "authorization") != "signed":
                return "finish", "authorization"
            if tool == "relation" and value(tool, "project_id") != value("project", "id"):
                return "finish", "link_missing"
            if tool == "risk":
                valid = value(tool, "outer_success") and value(tool, "inner_code") == "SUCCESS"
                return "finish", "review_packet" if valid else "rule_unknown"
        if stage == "mortgage":
            if tool == "document" and value(tool, "source_org") != value("mmst", "current_org"):
                if "dispatch" not in facts:
                    return "read", "dispatch"
                return "finish", "reassigned" if value("dispatch", "changed") else "escalate"
            if tool == "document":
                return "finish", "review_mortgage" if value(tool, "archived") else "file_pending"
        if stage == "service":
            if tool == "ledger" and value(tool, "status") == "PART_LEND":
                return "finish", "partial"
            if tool == "plan":
                if value(tool, "unposted_payment"):
                    return "finish", "reconcile"
                if value("ledger", "status") != "SETTLED" or value(tool, "balance_fen") != 0:
                    return "finish", "service_review"
            if tool == "release":
                return "finish", "resolved" if value(tool, "receipt") else "release_pending"
    return "finish", "escalate"


# Synthetic snapshots of independent system events. Review never changes the loan.
def timeline(scenario, suffix):
    if scenario not in GOLD:
        raise ValueError("unknown scenario")
    project = "PJ-" + suffix
    contract = "CT-" + suffix
    lead = "CL-" + suffix
    application = "UCA-" + suffix
    yield (
        "lead",
        {
            "promote": {
                "main_id": lead,
                "record_id": "REC-" + suffix,
                "source": "7",
                "contact_ok": scenario != "optout",
                "owner_unique": scenario != "duplicate",
            },
            "conversation": {
                "wants_apply": True,
                "text": "我想了解车贷，方便下午回访，车辆资料还没备齐。",
            },
            "prior_contact": {"preference": "若需跟进，先在下午确认资料准备情况。"},
        },
    )
    if scenario in ("optout", "duplicate"):
        return
    yield (
        "audit",
        {
            "project": {
                "id": project,
                "workflow": "APPOINT_CEN",
                "authorization": "pending" if scenario == "unsigned" else "signed",
            },
            "relation": {
                "record_id": "REC-" + suffix,
                "project_id": None if scenario == "unlinked" else project,
            },
            "risk": {
                "project_id": project,
                "method": "COMMON:SUBMIT",
                "outer_success": True,
                "inner_code": "ERROR" if scenario == "risk_error" else "SUCCESS",
            },
            "rule_history": {"previous": "no_prior_result", "project_id": project},
        },
    )
    if scenario in ("unsigned", "unlinked", "risk_error"):
        return
    yield (
        "mortgage",
        {
            "mmst": {
                "id": application,
                "project_id": project,
                "contract": contract,
                "current_org": "B" if scenario == "reassigned" else "A",
                "qa": "passed",
            },
            "document": {
                "contract": contract,
                "source_org": "A",
                "archived": scenario != "missing_file",
            },
            "dispatch": {"uca_id": application, "changed": scenario == "reassigned"},
            "download_log": {
                "contract": contract,
                "result": "RETRY" if scenario == "missing_file" else "FINISHED",
            },
        },
    )
    if scenario in ("missing_file", "reassigned"):
        return
    settled = scenario in ("release_wait", "closed")
    yield (
        "service",
        {
            "ledger": {
                "project_id": project,
                "contract": contract,
                "status": "PART_LEND"
                if scenario == "partial"
                else ("SETTLED" if settled else "REPAYING"),
            },
            "plan": {
                "project_id": project,
                "balance_fen": 0 if settled else 250000,
                "unposted_payment": scenario == "paid_pending",
            },
            "release": {"contract": contract, "receipt": scenario == "closed"},
            "service_ticket": {
                "open_issue": "客户反馈刚还款，账单尚未更新"
                if scenario == "paid_pending"
                else "无进行中工单"
            },
        },
    )


# Expected decisions are maintained separately from playbook execution.
L, A, M = "prepare_intake", "review_packet", "review_mortgage"
GOLD = {
    "closed": [L, A, M, "resolved"],
    "optout": ["stop_contact"],
    "duplicate": ["verify_owner"],
    "unsigned": [L, "authorization"],
    "unlinked": [L, "link_missing"],
    "risk_error": [L, "rule_unknown"],
    "reassigned": [L, A, "reassigned"],
    "missing_file": [L, A, "file_pending"],
    "partial": [L, A, M, "partial"],
    "paid_pending": [L, A, M, "reconcile"],
    "release_wait": [L, A, M, "release_pending"],
    "billing": [L, A, M, "service_review"],
}
