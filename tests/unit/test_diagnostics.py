"""交易习惯诊断（data-model.md SellDiagnostic、RunDiagnostics）：用构造好的成交和价格验证每一项。"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.analysis.diagnostics import PriceSeries, diagnose, diagnose_sell
from backend.analysis.roundtrips import RoundTrip
from backend.engine.constants import BlockReason, OrderType, Side
from backend.engine.objects import BlockedEvent, Fill, Order, QuantitySpec
from backend.market.fees import FeeBreakdown

D = Decimal
DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(300)]


def series(close: list[float], factor: list[float] | None = None) -> PriceSeries:
    return PriceSeries(DAYS[: len(close)], close, factor or [1.0] * len(close))


def base_close() -> list[float]:
    c = [10.0] * 11 + [9.0] * 289
    c[15] = 10.5
    c[40] = 13.0
    c[100] = 16.0
    c[200] = 20.0
    c[299] = 11.0
    return c


def fill(i: int, side: Side, price: str, qty: int = 100, cost: str | None = None, fid="F1"):
    return Fill(
        fill_id=fid,
        order_id="O" + fid[1:],
        symbol="600000.SH",
        date=DAYS[i],
        side=side,
        price=D(price),
        quantity=qty,
        fees=FeeBreakdown(),
        slippage_cost=D(0),
        cash_after=D(0),
        avg_cost_before=D(cost) if cost else None,
    )


def test_max_rise_windows_and_hold_to_end():
    d = diagnose_sell(fill(10, Side.SELL, "10", cost="8"), series(base_close()), 10)
    assert not d.is_loss
    assert d.max_rise[60] == pytest.approx(0.3)
    assert d.max_rise[120] == pytest.approx(0.6)
    assert d.max_rise[250] == pytest.approx(1.0)
    assert d.rise_days == {60: 60, 120: 120, 250: 250}
    assert d.hold_to_end_diff == D(100)  # 100 股 × (11 − 10)
    assert d.max_rebound is None and d.days_to_sell_price is None


def test_windows_cut_at_range_end_are_marked_partial():
    d = diagnose_sell(fill(280, Side.SELL, "9", cost="8"), series(base_close()), 280)
    assert d.rise_days == {60: 19, 120: 19, 250: 19}
    out = d.to_dict()["max_rise"]
    assert out["60"]["partial"] and out["60"]["days"] == 19
    assert out["60"]["value"] == pytest.approx(11 / 9 - 1, abs=1e-6)


def test_loss_sell_rebound_and_days_back():
    d = diagnose_sell(fill(10, Side.SELL, "10", cost="12"), series(base_close()), 10)
    assert d.is_loss
    assert d.max_rebound == pytest.approx(1.0)
    assert d.days_to_sell_price == 5  # 第 15 天收盘 10.5
    assert d.days_to_cost == 30  # 第 40 天收盘 13 ≥ 成本 12


def test_loss_sell_never_back_is_none():
    d = diagnose_sell(fill(250, Side.SELL, "25", cost="30"), series(base_close()), 250)
    assert d.is_loss
    assert d.days_to_sell_price is None
    assert d.days_to_cost is None
    assert d.max_rebound == pytest.approx(11 / 25 - 1)


def test_split_does_not_count_as_drop():
    close = [10.0] * 150 + [5.0] * 150  # 第 150 天一拆二
    factor = [1.0] * 150 + [2.0] * 150
    d = diagnose_sell(fill(100, Side.SELL, "10", cost="8"), series(close, factor), 100)
    assert d.max_rise[250] == pytest.approx(0.0)
    assert d.hold_to_end_diff == D(0)


def order(oid: str, side: Side) -> Order:
    return Order(
        oid, "600000.SH", side, OrderType.MARKET_OPEN, QuantitySpec.shares(100), DAYS[0], DAYS[1]
    )


def test_run_summary_counts_and_dates():
    prices = series(base_close())
    fills = [
        fill(1, Side.BUY, "10", fid="F1"),
        fill(10, Side.SELL, "10", cost="12", fid="F2"),
    ]
    blocked = [
        BlockedEvent(DAYS[20], "O3", BlockReason.FUND_PLAN_EXHAUSTED, ""),
        BlockedEvent(DAYS[21], "O4", BlockReason.RESERVE_CASH, "", 200, 100),  # 缩减后买了，不算
        BlockedEvent(DAYS[22], "O5", BlockReason.INSUFFICIENT_CASH, ""),
        BlockedEvent(DAYS[23], "O6", BlockReason.LIMIT_DOWN, ""),  # 卖单，不算
    ]
    orders = [order("O3", Side.BUY), order("O4", Side.BUY), order("O5", Side.BUY)]
    orders.append(order("O6", Side.SELL))
    rnd = RoundTrip(1, DAYS[1], DAYS[10], ["F1", "F2"])
    rnd.max_floating_loss_pct = -0.25
    rnd.longest_underwater_days = 7
    out = diagnose(fills, blocked, orders, [rnd], prices)
    s = out["summary"]
    assert s["sell_count"]["value"] == 1
    assert s["sold_early"]["value"] == 1 and s["sold_early"]["dates"] == [DAYS[10].isoformat()]
    assert s["loss_sells"]["value"] == 1
    assert s["loss_never_back"]["value"] == 0
    assert s["no_money"]["value"] == 2
    assert s["no_money"]["dates"] == [DAYS[20].isoformat(), DAYS[22].isoformat()]
    assert s["max_floating_loss"]["value"] == -0.25
    assert s["longest_underwater"]["value"] == 7
    # 买入价 10，持有期间（第 1–10 天）均价 10：不贵不便宜
    assert s["avg_cost_vs_mean"]["value"] == pytest.approx(0.0)
    assert all(item["explanation"] for item in s.values())
    assert out["sells"][0]["max_rise"]["250"]["value"] == pytest.approx(1.0)
