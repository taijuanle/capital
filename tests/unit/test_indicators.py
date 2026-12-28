"""指标数值：用手算得出的小序列核对每个指标（宪章原则 IV）。估值分位见 test_pe_percentile.py。"""

from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from backend.data.repository import SymbolData
from backend.engine.objects import AccountSnapshot
from backend.strategies.indicators import REGISTRY, IndicatorInput, compute
from backend.strategies.rule_strategy import RoundState

NAN = np.nan


def _data(close, high=None, low=None, dates=None, factor=1.0) -> SymbolData:
    close = np.asarray(close, dtype=float)
    n = len(close)
    dates = dates or list(pd.bdate_range("2024-01-01", periods=n).date)
    bars = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close + 1 if high is None else high,
            "low": close - 1 if low is None else low,
            "close": close,
            "preclose": np.r_[NAN, close[:-1]],
            "volume": 1000,
            "trade_status": "TRADING",
            "is_st": False,
            "adj_factor_back": factor,
        }
    )
    return SymbolData("X", bars)


def _calc(name, data, params=None, benchmark=None, account=None, state=None):
    day = data.last_date
    bench = benchmark.view_at(day) if benchmark is not None else None
    return compute(name, IndicatorInput(data.view_at(day), bench, account, state), params)


def _eq(actual, expected):
    np.testing.assert_allclose(actual, np.asarray(expected, dtype=float), equal_nan=True)


def test_close_uses_back_adjusted_price():
    _eq(_calc("close", _data([10, 11], factor=2.0)), [20, 22])


def test_sma():
    _eq(_calc("sma", _data([1, 2, 3, 4, 5]), {"n": 3}), [NAN, NAN, 2, 3, 4])


def test_ema_seeds_with_sma_then_weights_recent_days():
    # 第 3 天取前三天平均 2；之后权重 2/(3+1)=0.5：4*0.5+2*0.5=3，5*0.5+3*0.5=4
    _eq(_calc("ema", _data([1, 2, 3, 4, 5]), {"n": 3}), [NAN, NAN, 2, 3, 4])
    # 突然跳高时 EMA 比 SMA 反应快
    ema = _calc("ema", _data([1, 1, 1, 9]), {"n": 3})
    sma = _calc("sma", _data([1, 1, 1, 9]), {"n": 3})
    assert ema[-1] == pytest.approx(5) and sma[-1] == pytest.approx(11 / 3)


def test_rsi():
    # 一涨一跌，涨跌力量相等
    _eq(_calc("rsi", _data([10, 11, 10]), {"n": 2}), [NAN, NAN, 50])
    # 只涨不跌
    assert _calc("rsi", _data([10, 11, 12, 13]), {"n": 2})[-1] == pytest.approx(100)
    # 只跌不涨
    assert _calc("rsi", _data([13, 12, 11, 10]), {"n": 2})[-1] == pytest.approx(0)


def test_atr_includes_gap_from_previous_close():
    # 每天高低差 2；第 4 天从 10 跳到 20，真实波幅取 |21-10|=11
    # 第 3 天 ATR=(2+2)/2=2；第 4 天按平滑 (2*1+11)/2=6.5
    _eq(_calc("atr", _data([10, 10, 10, 20]), {"n": 2}), [NAN, NAN, 2, 6.5])


def test_highest_and_offset():
    d = _data([3, 3, 3, 3, 3], high=[1, 5, 3, 2, 4])
    _eq(_calc("highest", d, {"n": 3}), [NAN, NAN, 5, 5, 4])
    # 往前错开 1 天：今天的值是昨天的近 3 日最高，不含今天
    _eq(_calc("highest", d, {"n": 3, "offset": 1}), [NAN, NAN, NAN, 5, 5])
    _eq(_calc("highest", d, {"n": 2, "field": "close"}), [NAN, 3, 3, 3, 3])


def test_lowest_and_offset():
    d = _data([9, 9, 9, 9, 9], low=[5, 1, 3, 4, 2])
    _eq(_calc("lowest", d, {"n": 3}), [NAN, NAN, 1, 1, 2])
    _eq(_calc("lowest", d, {"n": 3, "offset": 1}), [NAN, NAN, NAN, 1, 1])


def test_drawdown_from_high_uses_all_history_when_short():
    _eq(_calc("drawdown_from_high", _data([10, 20, 15]), {"years": 3}), [0, 0, 0.25])


def test_drawdown_from_high_forgets_peaks_older_than_window():
    # 0.25 年 = 62 个交易日：第 62 天（下标 61）还能看到第一天的 30，第 63 天就看不到了
    d = _data([30] + [10] * 69)
    dd = _calc("drawdown_from_high", d, {"years": 0.25})
    assert dd[61] == pytest.approx(2 / 3)
    assert dd[62] == pytest.approx(0)


def test_drop_in_days():
    _eq(_calc("drop_in_days", _data([10, 12, 8]), {"days": 2}), [NAN, NAN, 0.2])
    # 上涨时为负数
    assert _calc("drop_in_days", _data([10, 11, 12]), {"days": 2})[-1] == pytest.approx(-0.2)


def test_benchmark_above_sma_aligns_to_previous_index_day():
    bench = _data(
        [1, 1, 1, 1, 1, 3, 0],
        dates=[date(2024, 1, d) for d in (2, 3, 4, 5, 8, 9, 10)],
    )
    # 指数 5 日均线从第 5 天起为 1、1.4、1.2；在均线上方 = [-, -, -, -, 0, 1, 0]
    stock = _data(
        [10, 10, 10, 10],
        dates=[date(2024, 1, 1), date(2024, 1, 5), date(2024, 1, 9), date(2024, 1, 11)],
    )
    # 1 月 1 日指数还没有数据；1 月 5 日均线还算不出；1 月 11 日指数没有这天，取 1 月 10 日
    _eq(_calc("benchmark_above_sma", stock, {"n": 5}, benchmark=bench), [NAN, NAN, 1, 0])
    _eq(_calc("benchmark_above_sma", stock, {"n": 5}), [NAN] * 4)


def _account(quantity, avg_cost):
    return AccountSnapshot(
        cash=Decimal("0"),
        quantity=quantity,
        sellable=quantity,
        avg_cost=Decimal(avg_cost) if avg_cost else None,
        market_value=Decimal("0"),
        equity=Decimal("0"),
        position_pct=Decimal("0"),
    )


def test_profit_pct():
    d = _data([100, 130])
    _eq(_calc("profit_pct", d, account=_account(100, "100")), [0.3])
    _eq(_calc("profit_pct", d, account=_account(0, None)), [NAN])
    _eq(_calc("profit_pct", d), [NAN])


def test_peak_profit_drawdown():
    d = _data([100, 130])
    acc = _account(100, "100")
    # 最高赚 50%，现在赚 30%：回落 0.2（按盈利百分点算）
    _eq(_calc("peak_profit_drawdown", d, account=acc, state=RoundState(peak_profit=0.5)), [0.2])
    # 今天就是新高
    _eq(_calc("peak_profit_drawdown", d, account=acc, state=RoundState(peak_profit=0.1)), [0])
    _eq(_calc("peak_profit_drawdown", d, account=acc, state=RoundState()), [NAN])
    _eq(
        _calc(
            "peak_profit_drawdown", d, account=_account(0, None), state=RoundState(peak_profit=0.5)
        ),
        [NAN],
    )


def test_holding_days_counts_trading_days_since_first_buy():
    d = _data([10, 10, 10, 10, 10])  # 2024-01-01 起 5 个交易日
    acc = _account(100, "10")
    first = RoundState(first_buy_day=date(2024, 1, 2))
    _eq(_calc("holding_days", d, account=acc, state=first), [3])
    # 买入当天为 0
    today = RoundState(first_buy_day=date(2024, 1, 5))
    _eq(_calc("holding_days", d, account=acc, state=today), [0])
    _eq(_calc("holding_days", d, account=_account(0, None), state=first), [NAN])
    _eq(_calc("holding_days", d, account=acc, state=RoundState()), [NAN])


def test_every_indicator_has_a_value_test():
    tested = {
        "close",
        "sma",
        "ema",
        "rsi",
        "atr",
        "highest",
        "lowest",
        "drawdown_from_high",
        "drop_in_days",
        "benchmark_above_sma",
        "pe_percentile",  # test_pe_percentile.py
        "pb_percentile",  # test_pe_percentile.py
        "profit_pct",
        "peak_profit_drawdown",
        "holding_days",
    }
    assert set(REGISTRY) <= tested, f"新指标需要数值测试：{set(REGISTRY) - tested}"
