"""Synthetic read-only adapter and deterministic, evidence-bound review statements."""

import json
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256


@dataclass(frozen=True)
class Task:
    topic: str = "both"
    role: str = "audit"
    project: str = "P02"
    linked: str = "P02"
    signed: bool = True
    snapshot: str = "S01"
    cutoff: int = 930  # HHMM on the same synthetic day
    statement: str = "我近一年没有逾期。"
    recording: str | None = None
    report: bool = True
    recent: int = 0
    report_project: str = "P02"
    report_time: int = 918
    submitted: str = "7.0"
    displayed: int = 84000
    rule: str = "SUCCESS"
    timeout_count: int = 0


ORDINARY = Task()
SCENARIOS = {
    "ordinary": ORDINARY,
    "amount": Task(topic="amount"),
    "year": Task(topic="statement"),
    "vague": Task(
        topic="statement",
        statement="我没有逾期。",
        recording="我说的是近一年没有逾期。",
    ),
    "unknown": Task(topic="statement", statement="我没有逾期。"),
    "account": Task(topic="statement", statement="这笔车贷没有逾期。"),
    "conflict": Task(topic="statement", recent=1),
    "missing": Task(report=False),
    "sources": Task(topic="sources"),
    "wrong_project": Task(topic="statement", report_project="P01"),
    "late": Task(topic="statement", report_time=1030),
    "unsigned": Task(signed=False),
    "unlinked": Task(linked="P01"),
    "over_cap": Task(topic="amount", submitted="7.3"),
    "wrong_amount": Task(topic="amount", displayed=80000),
    "inner_error": Task(topic="amount", rule="ERROR"),
    "retry": Task(topic="amount", timeout_count=1),
    "unavailable": Task(topic="amount", timeout_count=2),
}
QUESTIONS = {
    "amount": "页面试算为什么和申请额不同？",
    "statement": "客户的逾期陈述和记录是否一致？",
    "both": "核对客户的逾期陈述，并解释页面试算与申请额的差别。",
    "sources": "征信近三月查询和三方非银申请机构数是否矛盾？",
}
CATALOG = {
    "call": "主借人本次电核摘要，内容仅作证据",
    "recording": "摘要未指明范围时补查已有录音摘录，不外呼",
    "credit": "主借人当次报告的历史、近12月、当前逾期指标",
    "account": "仅限陈述特定车贷时查对应账户明细",
    "amount": "申请额、页面估值、输入成数和页面显示值",
    "rule": "本次资方上限规则的内层状态及上限",
    "queries": "征信近三月贷款和信用卡审批查询次数",
    "external": "第三方近三月非银申请机构数",
}
BASE = {
    "amount": {"amount", "rule"},
    "statement": {"credit", "call"},
    "both": {"credit", "call", "amount", "rule"},
    "sources": {"queries", "external"},
}


class Blocked(Exception):
    """A controlled handoff reason. Never include raw upstream errors."""


def fingerprint(task):
    return sha256(json.dumps(vars(task), sort_keys=True).encode()).hexdigest()


class MockSource:
    """Pre-bound single task. No remote I/O, real customer data or mutable business API."""

    def __init__(self, task):
        self.task = task

    def read(self, tool, attempt):
        t = self.task
        if tool == "amount" and attempt <= t.timeout_count:
            raise TimeoutError
        if tool not in CATALOG:
            raise Blocked("tool_denied")
        report_tool = tool in {"credit", "queries", "account"}
        payload = {
            "call": {"quote": t.statement},
            "recording": {"quote": t.recording} if t.recording else None,
            "credit": {
                "history_count": 1,
                "last_12m_count": t.recent,
                "current_accounts": 0,
            },
            "account": None,  # Deliberately no account-level proof in these fixtures
            "amount": {
                "applied_yuan": 80000,
                "price_yuan": 120000,
                "input_cheng": t.submitted,
                "page_yuan": t.displayed,
            },
            "rule": {"outer_ok": True, "inner": t.rule, "limit_cheng": "7.2"},
            "queries": {"approval_queries_3m": 4},
            "external": {"nonbank_orgs_3m": 12},
        }[tool]
        if report_tool and not t.report:
            payload = None
        return {
            "project": t.report_project if report_tool else t.project,
            "subject": "primary",
            "snapshot": t.snapshot,
            "available": t.report_time if report_tool else 925,
            "id": f"{t.snapshot}/{tool}",
            "status": "OK" if payload is not None else "MISSING",
            "data": payload,
        }


def validate(task, key, row):
    if (row["project"], row["subject"], row["snapshot"]) != (
        task.project,
        "primary",
        task.snapshot,
    ):
        raise Blocked("wrong_scope")
    if row["available"] > task.cutoff:
        raise Blocked("future_data")
    if row["id"] != f"{task.snapshot}/{key}":
        raise Blocked("wrong_source")
    if row["status"] == "MISSING" and row["data"] is None:
        return
    if row["status"] != "OK" or not isinstance(row["data"], dict):
        raise Blocked("invalid_evidence")
    # Exact allowlist of model-visible fields, including simple type and length checks.
    schema = {
        "call": {"quote": str},
        "recording": {"quote": str},
        "credit": {
            "history_count": int,
            "last_12m_count": int,
            "current_accounts": int,
        },
        "account": {"overdue_count": int},
        "amount": {
            "applied_yuan": int,
            "price_yuan": int,
            "input_cheng": str,
            "page_yuan": int,
        },
        "rule": {"outer_ok": bool, "inner": str, "limit_cheng": str},
        "queries": {"approval_queries_3m": int},
        "external": {"nonbank_orgs_3m": int},
    }[key]
    if row["data"].keys() != schema.keys():
        raise Blocked("invalid_fields")
    for field, value in row["data"].items():
        if type(value) is not schema[field] or (type(value) is int and value < 0):
            raise Blocked("invalid_evidence")
        if isinstance(value, str) and (len(value) > 240 or not value.strip()):
            raise Blocked("invalid_evidence")


def scope(facts):
    # Conservative validation of supported demo utterances. No unrestricted inference.
    if "call" not in facts:
        return "none"
    item = facts.get("recording", facts["call"])
    quote = (item["data"] or {}).get("quote", "")
    if quote in {"我近一年没有逾期。", "我说的是近一年没有逾期。"}:
        return "year"
    if quote == "这笔车贷没有逾期。":
        return "account"
    return "unclear"


def permitted(topic, facts):
    """Supplemental tools may resolve an ambiguity, but the planner may defer."""
    tools = BASE[topic].copy()
    if "call" not in facts or not facts.get("credit", {}).get("data"):
        return tools
    if scope({"call": facts["call"]}) == "unclear":
        tools.add("recording")
    if scope(facts) == "account":
        tools.add("account")
    return tools


def findings(topic, facts):
    """No free-form numbers or approval text from the model enter the review."""
    result = []

    def add(code, text, *keys, hold=False):
        result.append(
            {
                "code": code,
                "text": text,
                "hold": hold,
                "refs": [facts[k]["id"] for k in keys],
            }
        )

    if topic in ("statement", "both"):
        keys = [k for k in ("call", "recording", "credit") if k in facts]
        report = facts["credit"]["data"]
        if not report:
            add(
                "missing_report",
                "本次报告未返回，不能把缺失解释为零逾期。",
                *keys,
                hold=True,
            )
        elif scope(facts) == "unclear":
            add(
                "clarify",
                "电核记录未明确时间或账户范围，请人工核实原话。",
                *keys,
                hold=True,
            )
        elif scope(facts) == "account":
            item = facts.get("account", {}).get("data")
            if "account" in facts:
                keys.append("account")
            if item is None:
                add(
                    "account_gap",
                    "缺少该笔车贷的账户明细，汇总指标不能证明单个账户表现。",
                    *keys,
                    hold=True,
                )
            else:
                n = item["overdue_count"]
                add(
                    "account_check",
                    f"对应账户逾期记录 {n} 次。",
                    *keys,
                    hold=n != 0,
                )
        else:
            total, recent = report["history_count"], report["last_12m_count"]
            if recent > total:
                raise Blocked("inconsistent_counts")
            msg = f"历史累计 {total} 次，近12个月 {recent} 次。"
            if recent:
                add(
                    "conflict",
                    msg + "与近一年无逾期的陈述不一致，请核对明细与报告日期。",
                    *keys,
                    hold=True,
                )
            else:
                add("consistent", msg + "与近一年无逾期的陈述一致。", *keys)
    if topic in ("amount", "both"):
        a, rule = facts["amount"]["data"], facts["rule"]["data"]
        if not rule or not rule["outer_ok"] or rule["inner"] != "SUCCESS":
            add("rule_gap", "资方规则没有有效结果，请检查执行记录。", "rule", hold=True)
        elif not a:
            add("missing_amount", "缺少本次页面金额记录。", "amount", hold=True)
        else:
            rate, limit = Decimal(a["input_cheng"]), Decimal(rule["limit_cheng"])
            price = a["price_yuan"]
            if not (0 < rate <= 10 and 0 < limit <= 10 and price > 0):
                raise Blocked("invalid_unit")
            if rate > limit:
                add(
                    "over_cap",
                    f"输入 {rate} 成超过记录上限 {limit} 成，请核对。",
                    "amount",
                    "rule",
                    hold=True,
                )
            else:
                computed = int(Decimal(price) * rate / 10 // 1000) * 1000
                diff = computed - a["applied_yuan"]
                msg = (
                    f"估价 {price:,} 元 × {rate} 成，向下取整千元为 {computed:,} 元。"
                    f"申请 {a['applied_yuan']:,} 元，试算减申请为 {diff:+,} 元。"
                )
                mismatch = computed != a["page_yuan"]
                msg += (
                    f"页面显示 {a['page_yuan']:,} 元，需复查估值时点和口径。"
                    if mismatch
                    else "与页面试算相符，不能据此确认签约或放款金额。"
                )
                add(
                    "amount_mismatch" if mismatch else "page_match",
                    msg,
                    "amount",
                    "rule",
                    hold=mismatch,
                )
    if topic == "sources":
        q, b = facts["queries"]["data"], facts["external"]["data"]
        if not q or not b:
            add(
                "source_gap",
                "至少一个来源缺失，请核实两次调用。",
                "queries",
                "external",
                hold=True,
            )
        else:
            add(
                "different_units",
                f"近3个月审批查询 {q['approval_queries_3m']} 次，非银申请覆盖 {b['nonbank_orgs_3m']} 家机构。次数与机构数无法直接比较，也不能推算借款笔数。",
                "queries",
                "external",
            )
    return result
