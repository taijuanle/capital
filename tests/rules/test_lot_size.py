"""一手、资金不足、停牌（cn-trading-rules.md T4、O2）。"""

from datetime import date

from backend.engine.constants import BlockReason, OrderType, Side
from backend.engine.objects import OrderIntent, QuantitySpec
from tests.rules.helpers import D, buy_open, run_fixture, sell_open

Q1 = "cn_600519_2024_q1"
MT = "600519.SH"


def _buy_amount(v: str) -> OrderIntent:
    return OrderIntent(Side.BUY, OrderType.MARKET_OPEN, QuantitySpec.amount(v))


def test_amount_less_than_one_lot_rejected():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [_buy_amount("100000")]})
    assert r.fills == []
    assert r.blocked[0].reason == BlockReason.LESS_THAN_LOT


def test_amount_floors_to_lot():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [_buy_amount("200000")]})
    assert r.fills[0].quantity == 100


def test_insufficient_cash_reduces_to_affordable_lots():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_open(200)]})
    assert r.fills[0].quantity == 100
    b = r.blocked[0]
    assert b.reason == BlockReason.INSUFFICIENT_CASH
    assert (b.requested_quantity, b.actual_quantity) == (200, 100)


def test_cannot_afford_one_lot_rejected():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_open(100)]}, initial_cash="100000")
    assert r.fills == []
    assert r.blocked[0].reason == BlockReason.INSUFFICIENT_CASH


def test_suspended_day_blocks_buy():
    # 2002-06-25 停牌
    r = run_fixture("cn_600519_2002_06", MT, {date(2002, 6, 24): [buy_open(100)]})
    assert r.blocked[0].date == date(2002, 6, 25)
    assert r.blocked[0].reason == BlockReason.SUSPENDED
    assert r.fills == []


def test_us_one_share_unit():
    script = {date(2024, 1, 2): [buy_open(7)], date(2024, 1, 3): [sell_open(3)]}
    r = run_fixture("us_aapl_2024_q1", "AAPL", script)
    assert [f.quantity for f in r.fills] == [7, 3]
    assert r.final_quantity == 4
    assert r.fills[0].fees.total == D("0.99") + D("1.00") + D("0.02")
