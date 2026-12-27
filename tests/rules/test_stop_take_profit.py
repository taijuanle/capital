"""止损、止盈（order-matching-rules.md M5–M7）。

夹具 cn_600519_2018_10：10-23 开 689 高 689；10-24 开 628.11 高 650 低 620。
先在 10-22 下开盘价买单，10-23 成交 100 股，10-24 起可卖。滑点 0.05%。
"""

from datetime import date
from decimal import Decimal

from backend.engine.constants import BlockReason, Side, Status
from tests.rules.helpers import blocks_of, buy_open, run_fixture, stop_loss, take_profit

D = Decimal
FIX = "cn_600519_2018_10"
BUY = {date(2018, 10, 22): [buy_open(100)]}


def run(*intents, extra=None):
    script = dict(BUY)
    script[date(2018, 10, 23)] = list(intents)
    if extra:
        script.update(extra)
    return run_fixture(FIX, "600519.SH", script)


def sells(r):
    return [f for f in r.fills if f.side == Side.SELL]


def test_stop_gap_down_fills_at_open():
    # 止损 630，10-24 开盘 628.11 已低于止损价：按开盘价减滑点 627.795945 → 627.79
    r = run(stop_loss("630"))
    (s,) = sells(r)
    assert s.date == date(2018, 10, 24)
    assert s.price == D("627.79")


def test_stop_intraday_fills_at_stop_price():
    # 止损 625，开盘 628.11 在上方，盘中最低 620 触及：625 × 0.9995 = 624.6875 → 624.68
    r = run(stop_loss("625"))
    (s,) = sells(r)
    assert s.price == D("624.68")


def test_stop_not_touched_expires_without_block():
    # 止损单每天重挂，没触发就过期是常态，不记阻挡
    r = run(stop_loss("600", valid_days=1))
    assert sells(r) == []
    stop = r.orders[1]
    assert stop.status == Status.EXPIRED
    assert blocks_of(r, stop.order_id) == []


def test_take_profit_fills_at_target():
    # 止盈 640：开盘 628.11 低于目标，最高 650 > 640，按 640 成交
    r = run(take_profit("640"))
    (s,) = sells(r)
    assert s.price == D("640.00")


def test_take_profit_equal_to_high_does_not_fill():
    r = run(take_profit("650"))
    assert sells(r) == []


def test_take_profit_below_open_fills_at_open():
    r = run(take_profit("600"))
    (s,) = sells(r)
    assert s.price == D("627.79")


def test_stop_first_when_both_hit_same_day():
    # 10-24 最低 620 触及止损 625，最高 650 触及止盈 645：只执行止损
    r = run(stop_loss("625"), take_profit("645"))
    (s,) = sells(r)
    assert s.price == D("624.68")
    tp = r.orders[2]
    assert tp.status == Status.EXPIRED
    assert blocks_of(r, tp.order_id) == [BlockReason.STOP_FIRST]


def test_partial_stop_sells_by_position_percent():
    script = {
        date(2018, 10, 22): [buy_open(200)],
        date(2018, 10, 23): [stop_loss("625", pct="0.5")],
    }
    r = run_fixture(FIX, "600519.SH", script)
    (s,) = sells(r)
    assert s.quantity == 100
    assert r.final_quantity == 100


def test_partial_stop_below_one_lot_is_rejected():
    r = run(stop_loss("625", pct="0.5"))
    assert sells(r) == []
    assert blocks_of(r, r.orders[1].order_id) == [BlockReason.LESS_THAN_LOT]
