"""区间边界：起始日早于上市、数据缺失、没有成交（spec.md 边界情况）。"""

from datetime import date
from decimal import Decimal

from backend.data.repository import SymbolData
from tests.conftest import load_fixture
from tests.rules.helpers import buy_open, make_engine

D = Decimal


def test_start_before_listing_begins_at_first_bar_with_note():
    data = load_fixture("cn_300750_2018_06", "300750.SZ")
    eng = make_engine(data, "300750.SZ", {}, board="CHINEXT", start=date(2018, 6, 1))
    r = eng.run()
    assert r.snapshots[0].date == date(2018, 6, 11)
    assert any("2018-06-11" in n for n in r.notes)


def test_missing_trading_day_is_skipped_and_listed():
    full = load_fixture("cn_600519_2024_q1", "600519.SH")
    bars = full._bars[full._bars["date"] != date(2024, 1, 5)].reset_index(drop=True)
    data = SymbolData("600519.SH", bars, full._actions, full._valuation)
    r = make_engine(data, "600519.SH", {}).run()
    assert date(2024, 1, 5) not in [s.date for s in r.snapshots]
    assert any("缺少数据" in n and "2024-01-05" in n for n in r.notes)


def test_no_trades_still_returns_buy_hold():
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    r = make_engine(data, "600519.SH", {}).run()
    assert r.fills == []
    assert "没有触发任何交易" in r.notes
    last = r.snapshots[-1]
    assert last.equity == D("300000")
    assert last.buy_hold_equity is not None and last.buy_hold_equity != D("300000")


def test_all_orders_blocked_note_names_the_main_reason():
    class SmallBuyer:
        def on_start(self, ctx):
            return [buy_open(50)]

        def on_day_close(self, ctx):
            return []

    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    eng = make_engine(data, "600519.SH", {})
    eng.source = SmallBuyer()
    r = eng.run()
    assert r.fills == [] and len(r.blocked) == 1
    assert "没有触发任何交易" not in r.notes
    assert "有 1 次下单都没有成交，最多的原因是“数量不足一手”（1 次），见阻挡记录" in r.notes


def test_buy_hold_buys_at_first_day_open():
    # 茅台 2024-01-02 开盘 1715，加滑点 1715.8575 → 1715.86；30 万元可买 100 股
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    eng = make_engine(data, "600519.SH", {})
    eng.run()
    bh = eng._buy_hold
    (fill,) = bh.fills
    assert fill.date == date(2024, 1, 2)
    assert fill.price == D("1715.86")
    assert fill.quantity == 100
    first = eng.snapshots[0]
    assert first.buy_hold_equity == fill.cash_after + D("1685.01") * 100


def test_on_start_orders_fill_on_first_day():
    class StartBuyer:
        def on_start(self, ctx):
            assert ctx.first_day == date(2024, 1, 2)
            assert ctx.history is None
            return [buy_open(100)]

        def on_day_close(self, ctx):
            return []

    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    eng = make_engine(data, "600519.SH", {})
    eng.source = StartBuyer()
    r = eng.run()
    assert r.fills[0].date == date(2024, 1, 2)
