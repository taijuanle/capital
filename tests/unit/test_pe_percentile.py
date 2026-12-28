"""市盈率、市净率历史分位（research.md R10）：只统计正值、含当天、样本不足 250 天无值。"""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from backend.data.repository import SymbolData
from backend.strategies.definition import StrategyError, resolve
from backend.strategies.indicators import IndicatorInput, compute


def make(pe: list[float]) -> SymbolData:
    days = [date(2010, 1, 1) + timedelta(days=i) for i in range(len(pe))]
    n = len(days)
    bars = pd.DataFrame(
        {
            "date": days,
            "open": [10.0] * n,
            "high": [10.0] * n,
            "low": [10.0] * n,
            "close": [10.0] * n,
            "preclose": [10.0] * n,
            "volume": [1000] * n,
            "amount": [10000.0] * n,
            "trade_status": ["TRADING"] * n,
            "is_st": [False] * n,
            "adj_factor_back": [1.0] * n,
        }
    )
    val = pd.DataFrame({"date": days, "pe_ttm": pe, "pb_mrq": [1.0] * n})
    return SymbolData("600000.SH", bars, None, val)


def pct(data: SymbolData, day_index: int, years: float = 5) -> float:
    view = data.view_at(data.dates[day_index])
    return float(compute("pe_percentile", IndicatorInput(view), {"years": years})[-1])


def test_fewer_than_250_valid_samples_is_nan():
    data = make([float(i + 1) for i in range(249)])
    assert np.isnan(pct(data, 248))


def test_rank_includes_today():
    data = make([float(i + 1) for i in range(250)])  # 1..250，今天最高
    assert pct(data, 249) == 1.0
    data = make([float(250 - i) for i in range(250)])  # 250..1，今天最低
    assert pct(data, 249) == pytest.approx(1 / 250)


def test_negative_and_missing_pe_excluded():
    pe = [float(i + 1) for i in range(250)] + [-5.0, float("nan")] * 10 + [125.5]
    data = make(pe)
    # 有效样本 251 个，小于等于 125.5 的有 1..125 和今天，共 126 个
    assert pct(data, len(pe) - 1) == pytest.approx(126 / 251)
    # 亏损的那天本身无值
    assert np.isnan(pct(data, 250))


def test_window_only_looks_back_n_years():
    # 1 年 = 250 个交易日。前 250 天很低，后 250 天很高：只看后 250 天时今天排最低
    pe = [1.0] * 250 + [float(100 + i) for i in range(250)] + [50.0]
    data = make(pe)
    assert pct(data, len(pe) - 1, years=1) == pytest.approx(1 / 250)
    assert pct(data, len(pe) - 1, years=5) == pytest.approx(251 / 501)


def test_no_valuation_data_is_nan():
    data = make([10.0] * 300)
    data._valuation = None
    data._percentiles.clear()
    assert np.isnan(pct(data, 299))


def test_pb_percentile_ranks_pb_not_pe():
    data = make([float(i + 1) for i in range(250)])
    data._valuation["pb_mrq"] = [float(250 - i) for i in range(250)]  # 市净率越来越低
    view = data.view_at(data.dates[249])
    pb = float(compute("pb_percentile", IndicatorInput(view), {"years": 5})[-1])
    assert pb == pytest.approx(1 / 250)
    assert pct(data, 249) == 1.0


def _raw(indicator: str, scope: str) -> dict:
    return {
        "id": "user.pe",
        "name": "估值",
        "origin": "USER",
        "market_scope": scope,
        "entry": {"indicator": indicator, "op": "<=", "value": 0.2},
        "sizing": {"kind": "TARGET_PERCENT", "value": 1},
    }


def test_valuation_indicators_limited_by_data_not_market():
    """市盈率分位不再限定 A 股（能不能运行看所选股票有没有估值数据）；市净率美股没有。"""
    assert resolve(_raw("pe_percentile", "ALL")).market_scope == "ALL"
    assert resolve(_raw("pe_percentile", "US")).market_scope == "US"
    assert resolve(_raw("pb_percentile", "ALL")).market_scope == "ALL"
    with pytest.raises(StrategyError, match="美股没有市净率"):
        resolve(_raw("pb_percentile", "US"))
