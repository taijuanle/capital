"""SC-004：指标在截断数据上的值与完整数据上的同日值完全相同。

截断数据只含 day 及以前的行；如果某个指标偷用了 day 之后的数据，两者就会不同。
"""

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from backend.data.repository import Repository, SymbolData
from backend.engine.objects import AccountSnapshot
from backend.strategies.indicators import REGISTRY, IndicatorInput, compute
from backend.strategies.rule_strategy import RoundState
from tests.conftest import load_fixture

SERIES = sorted(n for n, s in REGISTRY.items() if s.kind == "series")

# 短参数，保证夹具长度内能算出值
SHORT = {
    "sma": {"n": 5},
    "ema": {"n": 5},
    "rsi": {"n": 6},
    "atr": {"n": 5},
    "macd": {"fast": 3, "slow": 6, "signal": 3, "line": "dea"},
    "bollinger": {"n": 5, "band": "upper"},
    "rsrs": {"n": 5, "m": 20},
    "highest": {"n": 5, "offset": 1},
    "lowest": {"n": 5, "offset": 1},
    "drawdown_from_high": {"years": 0.25},
    "drop_in_days": {"days": 3},
    "benchmark_above_sma": {"n": 5},
    "pe_percentile": {"years": 1},
    "pb_percentile": {"years": 1},
}


def truncated(data: SymbolData, day: date) -> SymbolData:
    bars = data._bars[data._bars["date"] <= day]
    v = data._valuation
    val = None if v is None else v[v["date"] <= day]
    return SymbolData(data.symbol, bars, data._actions, val)


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return a.shape == b.shape and np.array_equal(a, b, equal_nan=True)


def check(data: SymbolData, bench: SymbolData, days: list[date], params: dict) -> None:
    for name in SERIES:
        for day in days:
            full = IndicatorInput(data.view_at(day), bench.view_at(day))
            cut = IndicatorInput(
                truncated(data, day).view_at(day), truncated(bench, day).view_at(day)
            )
            a = compute(name, full, params.get(name))
            b = compute(name, cut, params.get(name))
            assert same(a, b), f"{name} 在 {day} 截断前后不同"
            assert len(a) == len(full.history)


def test_state_indicators_same_on_truncated_data():
    """持仓盈利、盈利回落、持有天数只看当天收盘价、账户和本轮记录；截断前后同一天的值相同。"""
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    acc = AccountSnapshot(
        cash=Decimal("100000"),
        quantity=100,
        sellable=100,
        avg_cost=Decimal("1500"),
        market_value=Decimal("0"),
        equity=Decimal("0"),
        position_pct=Decimal("0"),
    )
    st = RoundState(peak_profit=0.25, first_buy_day=data.dates[2])
    states = sorted(n for n, s in REGISTRY.items() if s.kind == "state")
    assert states == ["holding_days", "peak_profit_drawdown", "profit_pct"]
    for day in data.dates[5::9]:
        full = IndicatorInput(data.view_at(day), None, acc, st)
        cut = IndicatorInput(truncated(data, day).view_at(day), None, acc, st)
        for name in states:
            assert same(compute(name, full), compute(name, cut)), f"{name} 在 {day} 截断前后不同"


def test_every_series_indicator_registered_in_check():
    assert set(SERIES) <= set(SHORT) | {"close"}


def test_truncation_on_fixture():
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    days = data.dates[3::7]
    check(data, data, days, SHORT)


@pytest.mark.data
def test_truncation_on_full_history_default_params():
    repo = Repository()
    if not (repo.has("600519.SH", "CN") and repo.has("000300.SH", "CN")):
        pytest.skip("本地没有茅台或沪深 300 的数据")
    data = repo.load("600519.SH", "CN")
    bench = repo.load("000300.SH", "CN")
    days = [date(2008, 10, 28), date(2015, 6, 12), date(2021, 2, 18), date(2024, 1, 2)]
    check(data, bench, days, {})
