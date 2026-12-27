"""零股（cn-trading-rules.md T4）。

夹具 cn_600519_2011_07：2011-07-01 除权，10 送 1 派 2.3 元。
06-24 下单，06-27 买入 100 股；除权后持有 110 股，其中 10 股是零股。
"""

from datetime import date

from backend.engine.constants import BlockReason, Side
from tests.rules.helpers import blocks_of, buy_open, run_fixture, sell_open

FIX = "cn_600519_2011_07"
HOLD = {date(2011, 6, 24): [buy_open(100)]}


def run(*sell_intents):
    return run_fixture(FIX, "600519.SH", {**HOLD, date(2011, 7, 1): list(sell_intents)})


def sold(r):
    return [f.quantity for f in r.fills if f.side == Side.SELL]


def test_bonus_shares_create_odd_lot():
    r = run()
    assert r.final_quantity == 110


def test_partial_sell_rounds_down_to_lot():
    r = run(sell_open(105))
    assert sold(r) == [100]
    assert r.final_quantity == 10
    assert blocks_of(r, r.orders[1].order_id) == [BlockReason.ODD_LOT]


def test_partial_sell_below_one_lot_rejected():
    r = run(sell_open(50))
    assert sold(r) == []
    assert blocks_of(r, r.orders[1].order_id) == [BlockReason.LESS_THAN_LOT]


def test_sell_all_including_odd_lot_at_once():
    r = run(sell_open(110))
    assert sold(r) == [110]
    assert r.final_quantity == 0


def test_requesting_more_than_holding_sells_all():
    r = run(sell_open(200))
    assert sold(r) == [110]
