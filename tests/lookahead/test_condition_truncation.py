"""宪章原则 II：条件在截断数据上的真假与完整数据上的同日结果相同。"""

from backend.strategies.components import Evaluator
from backend.strategies.definition import Condition
from backend.strategies.indicators import IndicatorInput
from tests.conftest import load_fixture
from tests.lookahead.test_indicator_truncation import truncated

SMA5 = {"indicator": "sma", "params": {"n": 5}}
HIGH5 = {"indicator": "highest", "params": {"n": 5, "offset": 1}}

CONDITIONS = (
    [
        Condition(indicator="close", op=op, value=v)
        for op in (">", ">=", "<", "<=", "cross_above", "cross_below")
        for v in (SMA5, HIGH5, 1500.0)
    ]
    + [
        Condition(indicator="rsi", params={"n": 6}, op=op, value=50.0)
        for op in ("cross_above", "cross_below", ">")
    ]
    + [
        Condition(indicator="drop_in_days", params={"days": 3}, op=">=", value=0.03),
        Condition(indicator="benchmark_above_sma", params={"n": 5}, op=">=", value=1.0),
    ]
)


def test_conditions_same_on_truncated_data():
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    seen = set()
    for day in data.dates[6:]:
        cut = truncated(data, day)
        full_ev = Evaluator(IndicatorInput(data.view_at(day), data.view_at(day)))
        cut_ev = Evaluator(IndicatorInput(cut.view_at(day), cut.view_at(day)))
        for c in CONDITIONS:
            a, b = full_ev.check(c), cut_ev.check(c)
            assert a == b, f"{c.indicator} {c.op} 在 {day} 截断前后不同"
            seen.add((c.op, a))
    # 夹具里每种比较都既出现过成立也出现过不成立，测试才有意义
    for op in (">", "<", "cross_above", "cross_below"):
        assert (op, True) in seen and (op, False) in seen, op
