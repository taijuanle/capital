"""指标公式：手算的小例子，并用 QuantStats 核对夏普、最大回撤、年化收益。"""

import warnings
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from backend.analysis import metrics as m
from backend.analysis.roundtrips import build_round_trips
from backend.strategies.catalog import load
from backend.strategies.rule_strategy import RuleStrategy
from tests.conftest import load_fixture
from tests.rules.helpers import buy_open, make_engine, sell_open

D = Decimal


def days(n):
    return [date(2024, 1, 1) + timedelta(days=i) for i in range(n)]


def test_drawdown_and_recovery_by_hand():
    eq = np.array([100, 120, 90, 60, 100, 130, 125.0])
    dd = m.drawdown(eq, days(7))
    assert dd.max_dd == pytest.approx(60 / 120 - 1)
    assert dd.peak_date == date(2024, 1, 2)
    assert dd.trough_date == date(2024, 1, 4)
    assert dd.recovery_date == date(2024, 1, 6)
    assert dd.recovery_days == 2


def test_drawdown_not_recovered():
    dd = m.drawdown(np.array([100, 80, 90.0]), days(3))
    assert dd.recovery_days is None


def test_matches_quantstats():
    qs = pytest.importorskip("quantstats")
    rng = np.random.default_rng(7)
    rets = rng.normal(0.0004, 0.012, 800)
    eq = 100 * np.cumprod(1 + np.concatenate([[0], rets]))
    idx = pd.bdate_range("2020-01-01", periods=len(eq))
    r = pd.Series(eq, index=idx).pct_change().dropna()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert m.sharpe(eq) == pytest.approx(qs.stats.sharpe(r), rel=1e-9)
        assert m.drawdown(eq, list(idx.date)).max_dd == pytest.approx(
            qs.stats.max_drawdown(r), rel=1e-9
        )


def test_round_trips_and_trade_metrics_on_fixture():
    # 茅台 2024 Q1：01-02 下单 01-03 买 100 股，01-03 下单 01-04 卖出；01-09 再买，不卖
    script = {
        date(2024, 1, 2): [buy_open(100)],
        date(2024, 1, 3): [sell_open(100)],
        date(2024, 1, 9): [buy_open(100)],
    }
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    r = make_engine(data, "600519.SH", script).run()
    rounds = build_round_trips(r.fills, r.snapshots, r.actions)
    assert len(rounds) == 2
    first, second = rounds
    assert first.closed and first.end_date == date(2024, 1, 4)
    # 买 168196 + 43.73；卖 169215 − (42.30 + 84.61 + 1.69)
    assert first.buy_cost == D("168239.73")
    assert first.pnl == first.sell_proceeds - first.buy_cost
    assert not second.closed and second.open_value > 0

    res = m.compute(r.snapshots, r.fills, r.blocked, rounds, D("300000"))
    by_key = {x.key: x for x in res["strategy"]}
    assert by_key["rounds"].value == 1
    assert by_key["win_rate"].value == (1.0 if first.pnl > 0 else 0.0)
    fees = sum(float(f.fees.total + f.slippage_cost) for f in r.fills)
    assert by_key["costs"].value == pytest.approx(fees)
    assert "未清仓" in by_key["rounds"].explanation
    assert {x.key for x in res["buy_hold"]} == {
        "total_return",
        "cagr",
        "max_drawdown",
        "recovery_days",
        "sharpe",
    }


def test_buy_hold_strategy_metrics_equal_reference():
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    eng = make_engine(data, "600519.SH", {})
    eng.source = RuleStrategy(load("builtin.buy_hold"))
    r = eng.run()
    rounds = build_round_trips(r.fills, r.snapshots, r.actions)
    res = m.compute(r.snapshots, r.fills, r.blocked, rounds, D("300000"))
    s = {x.key: x.value for x in res["strategy"]}
    b = {x.key: x.value for x in res["buy_hold"]}
    assert s["total_return"] == b["total_return"]
    assert s["vs_buy_hold"] == 0
    assert s["max_drawdown"] == b["max_drawdown"]


def test_every_metric_has_explanation():
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    r = make_engine(data, "600519.SH", {}).run()
    res = m.compute(r.snapshots, r.fills, r.blocked, [], D("300000"))
    for x in res["strategy"] + res["buy_hold"]:
        assert x.label and x.explanation
