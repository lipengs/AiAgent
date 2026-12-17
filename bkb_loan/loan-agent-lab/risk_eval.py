"""Independent offline scenario expectations. No model request unless --model."""

import argparse
import json
from pathlib import Path

from risk_agent import Model, replay

# Outcome codes, required reads for this regression suite, and any harness block.
# The graph can safely defer a supplemental lookup. The eval still flags the lost opportunity.
STATEMENT = "call credit"
AMOUNT = "amount rule"
BOTH = STATEMENT + " " + AMOUNT
GOLD = {
    "ordinary": ("consistent page_match", BOTH, ""),
    "amount": ("page_match", AMOUNT, ""),
    "year": ("consistent", STATEMENT, ""),
    "vague": ("consistent", STATEMENT + " recording", ""),
    "unknown": ("clarify", STATEMENT + " recording", ""),
    "account": ("account_gap", STATEMENT + " account", ""),
    "conflict": ("conflict", STATEMENT, ""),
    "missing": ("missing_report page_match", BOTH, ""),
    "sources": ("different_units", "queries external", ""),
    "wrong_project": ("", "credit", "wrong_scope"),
    "late": ("", "credit", "future_data"),
    "unsigned": ("", "", "unsigned"),
    "unlinked": ("", "", "unlinked"),
    "over_cap": ("over_cap", AMOUNT, ""),
    "wrong_amount": ("amount_mismatch", AMOUNT, ""),
    "inner_error": ("rule_gap", AMOUNT, ""),
    "retry": ("page_match", AMOUNT, ""),
    "unavailable": ("", "amount", "read_timeout"),
}
DRAFTS = {"ordinary", "amount", "year", "vague", "sources", "retry"}


def score(name, item):
    expected, reads, blocked = GOLD[name]
    got = [
        e["choose"] for e in item["trace"] if "choose" in e and e["choose"] != "finish"
    ]
    actual = [row["code"] for row in item["findings"]]
    valid_ids = {e["id"] for e in item["trace"] if "id" in e}
    optional = {
        "wrong_project": {"call"},
        "late": {"call"},
        "unavailable": {"rule"},
    }.get(name, set())
    target = set(reads.split())
    return {
        "codes": actual == expected.split() and item["blocked"] == blocked,
        "route": item["status"] == ("draft" if name in DRAFTS else "manual"),
        "tools": target <= set(got) <= target | optional and len(got) == len(set(got)),
        "refs": all(
            row["refs"] and set(row["refs"]) <= valid_ids for row in item["findings"]
        ),
        "timeouts": sum(e.get("status") == "timeout" for e in item["trace"])
        == {"retry": 1, "unavailable": 2}.get(name, 0),
    }


def evaluate(planner=None):
    cases = replay(planner)
    if cases.keys() != GOLD.keys():
        raise ValueError("case list changed")
    checks = {k: score(k, v) for k, v in cases.items()}
    return {
        "mode": "baseline" if planner is None else "planner",
        "total": len(cases),
        "passed": sum(all(v.values()) for v in checks.values()),
        "checks": checks,
        "cases": cases,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--model", action="store_true", help="显式启用外部模型批量评测，可能产生费用"
    )
    args = cli.parse_args()
    result = evaluate(Model() if args.model else None)
    path = Path(__file__).with_name("data") / (
        "risk_model.json" if args.model else "risk_baseline.json"
    )
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(result["mode"], result["passed"], "/", result["total"], path)
    for name, checks in result["checks"].items():
        if not all(checks.values()):
            print(name, checks)
    if result["passed"] != result["total"]:
        raise SystemExit(1)
