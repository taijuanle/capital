"""跌停卖不出、停牌（cn-trading-rules.md L1–L6；order-matching-rules.md 状态对照）。"""

from datetime import date
from decimal import Decimal

from backend.engine.constants import BlockReason, Side, Status
from tests.rules.helpers import blocks_of, buy_open, run_fixture, sell_limit, sell_open, stop_loss

D = Decimal


def sells(r):
    return [f for f in r.fills if f.side == Side.SELL]


# 夹具 cn_600519_2018_10：10-29 一字跌停 549.09（前收 610.1）；10-30 开 510 低 509.02。
LD = "cn_600519_2018_10"
HOLD = {date(2018, 10, 22): [buy_open(100)]}


def test_open_sell_on_limit_down_carries_to_next_day():
    r = run_fixture(LD, "600519.SH", {**HOLD, date(2018, 10, 26): [sell_open(100)]})
    order = r.orders[1]
    assert blocks_of(r, order.order_id) == [BlockReason.LIMIT_DOWN]
    (s,) = sells(r)
    # 顺延不消耗有效期，10-30 开盘 510 × 0.9995 = 509.745 → 509.74
    assert s.date == date(2018, 10, 30)
    assert s.price == D("509.74")


def test_stop_on_limit_down_carries_to_next_day():
    r = run_fixture(LD, "600519.SH", {**HOLD, date(2018, 10, 26): [stop_loss("600")]})
    (s,) = sells(r)
    assert s.date == date(2018, 10, 30)
    assert blocks_of(r, r.orders[1].order_id) == [BlockReason.LIMIT_DOWN]


def test_limit_sell_on_limit_down_expires():
    r = run_fixture(LD, "600519.SH", {**HOLD, date(2018, 10, 26): [sell_limit(100, "540")]})
    order = r.orders[1]
    assert sells(r) == []
    assert order.status == Status.EXPIRED
    assert blocks_of(r, order.order_id) == [BlockReason.LIMIT_DOWN]


# 夹具 cn_600519_2002_06：06-25 停牌（收盘记为前收 38.18）；06-26 开 37.28 低 36.56。
SUS = "cn_600519_2002_06"


def test_sell_on_suspension_carries_and_valuation_uses_last_close():
    script = {date(2002, 6, 17): [buy_open(100)], date(2002, 6, 24): [sell_open(100)]}
    r = run_fixture(SUS, "600519.SH", script)
    assert blocks_of(r, r.orders[1].order_id) == [BlockReason.SUSPENDED]
    (s,) = sells(r)
    assert s.date == date(2002, 6, 26)
    assert s.price == D("37.26")
    snaps = {x.date: x for x in r.snapshots}
    sus = snaps[date(2002, 6, 25)]
    assert sus.close == D("38.18")
    assert sus.equity == sus.cash + D("3818")
