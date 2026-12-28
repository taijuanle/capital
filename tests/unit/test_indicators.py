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


def _walk(n, seed=1):
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    spread = close * rng.uniform(0.005, 0.04, n)
    low = close - spread * rng.uniform(0, 1, n)
    return close, low + spread, low


def test_macd_matches_formula():
    close, _, _ = _walk(400)
    d = _data(close)
    s = pd.Series(close)
    dif = s.ewm(span=12, adjust=False).mean() - s.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    # 起点的取法不同（TA-Lib 用前 N 天平均作起点），差异随天数按指数衰减，300 天后可忽略
    tail = slice(300, None)
    for line, expected in (("dif", dif), ("dea", dea), ("hist", dif - dea)):
        got = _calc("macd", d, {"line": line})
        np.testing.assert_allclose(got[tail], expected.to_numpy()[tail], rtol=1e-7, atol=1e-9)
    got = _calc("macd", d, {"line": "dif"})
    assert np.isnan(got[:33]).all() and not np.isnan(got[33:]).any()


def test_bollinger_hand_case():
    d = _data([1, 2, 3])
    sd = np.sqrt(2 / 3)
    _eq(_calc("bollinger", d, {"n": 3, "band": "middle"}), [NAN, NAN, 2])
    _eq(_calc("bollinger", d, {"n": 3, "band": "upper"}), [NAN, NAN, 2 + 2 * sd])
    _eq(_calc("bollinger", d, {"n": 3, "band": "lower", "k": 1}), [NAN, NAN, 2 - sd])


def test_bollinger_matches_formula():
    close, _, _ = _walk(120)
    s = pd.Series(close)
    mid = s.rolling(20).mean()
    sd = s.rolling(20).std(ddof=0)
    d = _data(close)
    for band, expected in (("upper", mid + 2 * sd), ("middle", mid), ("lower", mid - 2 * sd)):
        np.testing.assert_allclose(
            _calc("bollinger", d, {"band": band}), expected, rtol=1e-9, equal_nan=True
        )


def _rsrs_by_polyfit(high, low, n, m, day):
    betas = [
        np.polyfit(low[t - n + 1 : t + 1], high[t - n + 1 : t + 1], 1)[0]
        for t in range(day - m + 1, day + 1)
    ]
    return (betas[-1] - np.mean(betas)) / np.std(betas)


def test_rsrs_matches_daily_polyfit():
    close, high, low = _walk(200, seed=7)
    d = _data(close, high, low)
    got = _calc("rsrs", d, {"n": 10, "m": 50})
    first = 10 + 50 - 2
    assert np.isnan(got[:first]).all() and not np.isnan(got[first:]).any()
    for day in (first, 100, 150, 199):
        assert got[day] == pytest.approx(_rsrs_by_polyfit(high, low, 10, 50, day), rel=1e-9)


def test_rsrs_skips_suspended_days():
    close, high, low = _walk(120, seed=3)
    d = _data(close, high, low)
    plain = _calc("rsrs", d, {"n": 5, "m": 20})
    # 第 60–74 天插入停牌：价格停在前一天收盘价，最高 = 最低
    bars = d._bars.copy()
    pause = bars.iloc[[59] * 15].copy()
    pause[["open", "high", "low"]] = bars.at[59, "close"]
    pause["trade_status"] = "SUSPENDED"
    both = pd.concat([bars.iloc[:60], pause, bars.iloc[60:]], ignore_index=True)
    both["date"] = list(pd.bdate_range("2024-01-01", periods=len(both)).date)
    got = _calc("rsrs", SymbolData("X", both), {"n": 5, "m": 20})
    assert np.isnan(got[60:75]).all()
    _eq(np.r_[got[:60], got[75:]], plain)


def test_rsrs_flat_lows_only_blank_their_windows():
    close, high, low = _walk(150, seed=5)
    low[40:46] = low[39]  # 第 39–45 天最低价相同，n=5 时第 43–45 天斜率无值
    got = _calc("rsrs", _data(close, high, low), {"n": 5, "m": 20})
    blank = np.flatnonzero(np.isnan(got[23:])) + 23
    assert blank.tolist() == list(range(43, 45 + 20))
    assert got[90] == pytest.approx(_rsrs_by_polyfit(high, low, 5, 20, 90), rel=1e-9)


def test_rsrs_later_flat_lows_do_not_change_earlier_values():
    close, high, low = _walk(300, seed=11)
    low[250:262] = low[249]
    full = _calc("rsrs", _data(close, high, low), {"n": 18, "m": 60})
    head = _calc("rsrs", _data(close[:200], high[:200], low[:200]), {"n": 18, "m": 60})
    assert np.array_equal(full[:200], head, equal_nan=True)


def test_every_indicator_has_a_value_test():
    tested = {
        "close",
        "sma",
        "ema",
        "rsi",
        "atr",
        "macd",
        "bollinger",
        "rsrs",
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
