"""SC-004：指标在截断数据上的值与完整数据上的同日值完全相同。

截断数据只含 day 及以前的行；如果某个指标偷用了 day 之后的数据，两者就会不同。
"""

from datetime import date

import numpy as np
import pytest

from backend.data.repository import Repository, SymbolData
from backend.strategies.indicators import REGISTRY, IndicatorInput, compute
from tests.conftest import load_fixture

SERIES = sorted(n for n, s in REGISTRY.items() if s.kind == "series")

# 短参数，保证夹具长度内能算出值
SHORT = {
    "sma": {"n": 5},
    "ema": {"n": 5},
    "rsi": {"n": 6},
    "atr": {"n": 5},
    "highest": {"n": 5, "offset": 1},
    "lowest": {"n": 5, "offset": 1},
    "drawdown_from_high": {"years": 0.25},
    "drop_in_days": {"days": 3},
    "benchmark_above_sma": {"n": 5},
}


def truncated(data: SymbolData, day: date) -> SymbolData:
    bars = data._bars[data._bars["date"] <= day]
    return SymbolData(data.symbol, bars, data._actions, None)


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
