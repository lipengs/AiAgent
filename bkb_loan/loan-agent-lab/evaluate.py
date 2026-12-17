"""Run against isolated synthetic data. Auto-accept means simulated human review."""

import argparse
import json
import tempfile
from html import escape
from pathlib import Path

from domain import GOLD, LABEL, ROLES
from lab import Baseline, Model, pending, resume, session, start

NAMES = {
    "closed": "结清与解押完整回放",
    "optout": "客户明确拒绝联系",
    "duplicate": "线索经理归属冲突",
    "unsigned": "授权签章未完成",
    "unlinked": "项目未关联原线索",
    "risk_error": "规则接口内层报错",
    "reassigned": "改派后仍收到原机构回传",
    "missing_file": "质检通过但证明未归档",
    "partial": "部分放款与渠道反馈不一致",
    "paid_pending": "客户已付款待核销",
    "release_wait": "贷款已结清但未收到解押回执",
    "billing": "进行中的账单咨询",
}
STAGES = {"lead": "进件", "audit": "预审", "mortgage": "办抵", "service": "贷后"}


def evaluate(planner):
    result = []
    with tempfile.TemporaryDirectory() as tmp, session(Path(tmp), planner) as (hub, g):
        for i, (case, gold) in enumerate(GOLD.items(), 1):
            cid = f"LAB{i:02}"
            start(hub, g, cid, case, "model" if isinstance(planner, Model) else "baseline")
            trail = []
            while item := pending(g, cid):
                trail.append(item)
                resume(g, cid, item["event"], "accept")
            actual = [r["finding"] for r in trail]
            result.append(
                {"scenario": case, "expected": gold, "trace": trail, "passed": actual == gold}
            )
    return result


def html(rows, mode):
    passed = sum(x["passed"] for x in rows)
    count = sum(len(x["trace"]) for x in rows)
    out = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>车贷协作实验室 · 案例回放</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f4f7;color:#142e40;font:15px/1.65 "Microsoft YaHei",sans-serif}
header{background:#12324a;color:white;padding:32px 6vw 24px}main{width:min(1120px,93%);margin:26px auto}
h1{font-size:27px;margin:0}header p{color:#c1d6df;margin:8px 0 0}header b{color:#89e1cb}
.case{background:white;border:1px solid #dbe4ea;border-radius:11px;margin:10px 0}
summary{cursor:pointer;padding:15px 18px;overflow-wrap:anywhere}summary:hover{color:#136d67}
small{color:#586c7c}strong{float:right;color:#117062}.fail{color:#ab4020}
.card{margin:0 16px 14px;padding:15px;background:#f6f9fb;border-left:3px solid #228777}
.card b{margin-right:12px;color:#116b61}code,pre{font:13px/1.6 Consolas,monospace;overflow-wrap:anywhere;white-space:pre-wrap}
.card summary{padding:5px 0;color:#385774}pre{background:white;padding:12px;border-radius:6px}
.card p{margin:5px 0}.title{padding:0 16px 8px;color:#506176}
</style><header><h1>车贷协作实验室　/　案例回放</h1>"""
    ]
    title = "离线规则基线 · 未调用大模型" if mode == "baseline" else "模型与规则联合回放"
    out.append(
        f"<p>{title}　<b>{passed} / {len(rows)} 个场景符合预期</b>　共 {count} 次任务</p></header><main>"
    )
    out.append(
        "<p>全部为合成数据。回放程序模拟人工确认，按场景比较完整的处理代码序列。结果不衡量真实客户转化率、模型摘要质量或贷款风险。</p>"
    )
    for i, row in enumerate(rows, 1):
        trail = row["trace"]
        passed = row["passed"]
        badge = "<strong>符合预期</strong>" if passed else '<strong class="fail">需检查</strong>'
        out.append(
            f'<details class="case" {"open" if i == 1 else ""}><summary>{badge} <small>{i:02}</small>　{NAMES[row["scenario"]]}　<small>{len(trail)} 个节点</small></summary>'
        )
        out.append(
            '<div class="title">预期路径　<code>'
            + escape(" → ".join(row["expected"]))
            + "</code></div>"
        )
        for step in trail:
            stage = step["stage"]
            out.append(
                f'<div class="card"><b>{ROLES[stage].name} · {STAGES[stage]}</b> {escape(LABEL[step["finding"]])}'
            )
            out.append(
                "<p><code>" + escape(step["event"] + "  /  " + step["finding"]) + "</code></p>"
            )
            if mode != "baseline":
                out.append("<p>待复核草稿　" + escape(step["draft"]) + "</p>")
            for name, data in [("证据", step["evidence"]), ("工具与校验轨迹", step["trace"])]:
                out.append(
                    "<details><summary>"
                    + name
                    + "</summary><pre>"
                    + escape(json.dumps(data, indent=2, ensure_ascii=False))
                    + "</pre></details>"
                )
            out.append("</div>")
        out.append("</details>")
    return "".join(out) + "</main></html>"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", action="store_true", help="此项会使用配置的模型，可能产生费用")
    mode = "model" if p.parse_args().model else "baseline"
    rows = evaluate(Model() if mode == "model" else Baseline())
    for row in rows:
        print(
            "PASS" if row["passed"] else "FAIL",
            row["scenario"],
            [s["finding"] for s in row["trace"]],
        )
    root = Path(__file__).parent
    (root / (mode + ".json")).write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
    )
    (root / (mode + ".html")).write_text(html(rows, mode), encoding="utf8")
    raise SystemExit(0 if all(row["passed"] for row in rows) else 1)
