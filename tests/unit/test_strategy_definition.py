"""策略定义的读取、参数代入与校验（contracts/strategy-definition.md“校验规则”）。"""

import pytest

from backend.strategies.catalog import builtin_raw, load
from backend.strategies.definition import StrategyError, resolve, warnings

CLASSIC = {
    "builtin.buy_hold",
    "builtin.dca",
    "builtin.ma_cross",
    "builtin.breakout",
    "builtin.rsi",
    "builtin.ma_market_filter",
    "builtin.macd",
    "builtin.bollinger",
    "builtin.rsrs",
}


def base(**kw) -> dict:
    d = {
        "id": "user.t",
        "name": "测试",
        "origin": "USER",
        "sizing": {"kind": "TARGET_PERCENT", "value": 1.0},
        "exit": [
            {
                "when": {"indicator": "rsi", "op": ">", "value": 70},
                "sell": {"kind": "POSITION_PERCENT", "value": 1},
            }
        ],
    }
    d.update(kw)
    return d


def test_classic_strategies_load():
    assert CLASSIC <= set(builtin_raw())
    for sid in CLASSIC:
        d = load(sid)
        assert d.guide.rule and d.guide.source


@pytest.mark.parametrize("sid", ["builtin.ma_cross", "builtin.ma_market_filter", "builtin.macd"])
def test_fast_must_be_shorter_than_slow(sid):
    raw = builtin_raw()[sid]
    with pytest.raises(StrategyError, match="要小于"):
        resolve(raw, {"fast": 30, "slow": 30})


def test_params_substituted_with_defaults_and_overrides():
    d = load("builtin.ma_cross")
    assert d.entry.all[0].params == {"n": 20}
    d2 = load("builtin.ma_cross", {"fast": 10})
    assert d2.entry.all[0].params == {"n": 10}
    assert d2.exit[0].when.all[0].params == {"n": 10}


def test_param_out_of_range_rejected():
    with pytest.raises(StrategyError, match="超出范围"):
        load("builtin.ma_cross", {"fast": 1})


def test_unknown_param_rejected():
    with pytest.raises(StrategyError, match="没有参数"):
        load("builtin.ma_cross", {"nope": 1})


def test_unknown_indicator_rejected():
    raw = base(entry={"all": [{"indicator": "magic", "op": ">", "value": 1}]})
    with pytest.raises(StrategyError, match="magic"):
        resolve(raw)


def test_buy_only_warning():
    d = resolve(base(exit=[]))
    assert warnings(d) == ["只会买不会卖：没有设置卖出、回落止盈或止损"]
    assert warnings(load("builtin.ma_cross")) == []


def test_fund_plan_weights_plus_reserve_over_100_rejected():
    raw = base(
        sizing={"kind": "FUND_PLAN_TIER"},
        fund_plan={"tiers": 2, "tier_weights": [0.5, 0.5], "reserve_cash_pct": 0.1},
    )
    with pytest.raises(StrategyError, match="不能超过 100%"):
        resolve(raw)


def test_fund_plan_tier_count_mismatch_rejected():
    raw = base(sizing={"kind": "FUND_PLAN_TIER"}, fund_plan={"tiers": 3, "tier_weights": [0.3]})
    with pytest.raises(StrategyError, match="个数"):
        resolve(raw)


def test_cross_on_state_indicator_rejected():
    raw = base(entry={"all": [{"indicator": "profit_pct", "op": "cross_above", "value": 0.1}]})
    with pytest.raises(StrategyError, match="上穿"):
        resolve(raw)


def test_extra_field_rejected():
    with pytest.raises(StrategyError):
        resolve(base(colour="red"))
