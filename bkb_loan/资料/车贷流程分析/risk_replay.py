"""本地合成订单复核。只覆盖方案内的历史算法片段，不读业务系统，不发起审批。"""
import json
import sys
import unittest
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_UP


def down(x, quantum="0.01"):
    return x.quantize(D(quantum), rounding=ROUND_DOWN)


def thousand(x):
    return down(x / 1000, "1") * 1000


def synthetic_model():
    # 合成 R0001 五个已核实的分箱贡献。A、F 用模拟已落库分数。
    r = 552 - 5 - 6 - 6 + 5 - 6
    def sigmoid(score, offset, scale):
        return 1 / (1 + (D(offset - score) / scale).exp())
    raw = (D(".6") * sigmoid(550, 510, 30) + D(".1") * sigmoid(530, 500, 28)
           + D(".3") * sigmoid(r, 520, 10))
    # 仅覆盖演示订单命中的 SP0004 分支。
    if not (120000 // 12 > 1761 and r <= 544 and raw <= D(".85")):
        raise ValueError("合成样例不满足所选分支")
    return min(D(".8"), raw).quantize(D(".01"), rounding=ROUND_HALF_UP)


def strategy(base, details):
    """入参为命中明细，各自以成数为单位，base 用比例。"""
    candidates = []
    for detail in details:
        if not detail:
            continue
        value, lower, upper = base, [], []
        for op, number in detail:
            ratio = D(number) / 10
            if op == "SUBTRACT_RATIO":
                value -= ratio
            elif op == "INCREASE_RATIO":
                value += ratio
            elif op == "SMALLER_OR_EQUAL":
                upper.append(ratio)
            elif op == "GREATER_OR_EQUAL":
                lower.append(ratio)
            else:
                raise ValueError("未知规则类型")
        if lower and upper and max(lower) > min(upper):
            raise ValueError("策略上下界冲突，转人工复核")
        candidates.append(max([min([value] + upper)] + lower))
    if not candidates:
        raise ValueError("缺少有效命中明细，无法归因")
    return candidates, min(candidates)


def fund_limit(price, rules):
    if price <= 0 or not rules:
        raise ValueError("缺少有效估价或资方上限")
    caps = []
    for base, premium, ceiling in rules:
        pct = down(D(base) / 10)
        adjusted = down((pct * price + D(premium)) / price * 10)
        caps.append(min(D(ceiling), adjusted))
    return down(min(caps) / 10)


def special(price, submitted, cap, applied, mode, right):
    pct = down(D(submitted) / 10)
    if cap is None or pct > cap:
        raise ValueError("缺少资方上限或提交成数超限")
    if mode not in ("UNDER_AMOUNT", "NONE"):
        raise ValueError("无法识别资方配置")
    amount = (price * pct).quantize(D(".01"), rounding=ROUND_HALF_UP)
    rounded = thousand(min(amount, applied) if mode == "UNDER_AMOUNT" else amount)
    # 本样例只演示已经确认的含等号上限。
    return amount, rounded, min(rounded, right)


def replay(report=True, submitted="6.8", upper="80000", observed="80000"):
    if not report:
        return {"状态": "待核征信", "原因": "报告缺失，无法验证 R 卡来源，不以零代替"}
    base = synthetic_model()
    candidates, advice = strategy(base, [
        [("SUBTRACT_RATIO", ".5"), ("SMALLER_OR_EQUAL", "7.2")],
        [("SUBTRACT_RATIO", ".8"), ("SMALLER_OR_EQUAL", "7.0")],
    ])
    price, applied = D("120000"), D("95500")
    cap = fund_limit(price, [("6.5", "6000", "7.3")])
    def trial(cheng):
        return special(price, cheng, cap, applied, "UNDER_AMOUNT", D(upper))
    first, rounded, contract = trial(submitted)
    counter = trial(advice * 10)[2]
    alerts = []
    if D(submitted) / 10 != advice:
        alerts.append("提交与策略不同，未提供调整依据，不能归因于征信")
    if contract != D(observed):
        alerts.append("签约记录与复算不一致，请核实快照和金额规则")
    ordinary = thousand(D("126800") * down(D(submitted) / 10) * D("1.13"))
    return {"场景": "虚构样本，仅供复核演示", "模型比例": base,
            "两条明细独立结果": candidates, "策略比例": advice, "资方上限比例": cap,
            "提交成数": submitted, "特殊流程取整前": first, "取千后": rounded,
            "复算签约额": contract, "模拟存储值": D(observed),
            "固定上限按策略成数试算": counter, "试算与复算之差": counter - contract,
            "另一路普通授信对照": ordinary, "另一路普通签约对照": min(ordinary, applied),
            "核查事项": alerts}


class ReplayTests(unittest.TestCase):
    def test_case(self):
        result = replay()
        self.assertEqual(result["模型比例"], D(".79"))
        self.assertEqual(result["两条明细独立结果"], [D(".72"), D(".70")])
        self.assertEqual(result["资方上限比例"], D(".70"))
        self.assertEqual(result["复算签约额"], 80000)
        self.assertEqual(result["试算与复算之差"], 0)
        self.assertEqual(result["另一路普通授信对照"], 97000)
        self.assertEqual(result["另一路普通签约对照"], 95500)

    def test_missing_report(self):
        self.assertNotIn("复算签约额", replay(report=False))

    def test_conflict(self):
        with self.assertRaises(ValueError):
            strategy(D(".79"), [[("GREATER_OR_EQUAL", "7"), ("SMALLER_OR_EQUAL", "6")]])

    def test_cap(self):
        self.assertEqual(replay(submitted="7")["复算签约额"], 80000)
        with self.assertRaises(ValueError):
            replay(submitted="7.1")

    def test_counterfactual(self):
        changed = replay(upper="90000")
        self.assertEqual(changed["试算与复算之差"], 3000)
        self.assertEqual(len(changed["核查事项"]), 2)

    def test_modes(self):
        args = D("120000"), "6.8", D(".70"), D("75500")
        self.assertEqual(special(*args, "UNDER_AMOUNT", D("100000"))[2], 75000)
        self.assertEqual(special(*args, "NONE", D("100000"))[2], 81000)


if __name__ == "__main__":
    if "--test" in sys.argv:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    else:
        print(json.dumps(replay(), default=str, ensure_ascii=False, indent=2))
