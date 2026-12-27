"""T+1 按批计算（docs/rules/cn-trading-rules.md T1）。"""

from datetime import date
from decimal import Decimal

from backend.config import get_config
from backend.engine.account import Account
from backend.engine.constants import BlockReason
from backend.market.cn import CNRules
from backend.market.us import USRules
from tests.rules.helpers import buy_open, run_fixture, sell_open


def _account(market):
    cfg = get_config()
    rules = CNRules(cfg.markets["CN"]) if market == "CN" else USRules(cfg.markets["US"])
    cal = "XSHG" if market == "CN" else "XNYS"
    return Account("X", Decimal("1000000"), rules, cal)


def test_cn_lot_bought_today_not_sellable():
    acc = _account("CN")
    acc.buy(date(2024, 1, 3), 100, Decimal("10"), Decimal("5"))
    assert acc.sellable(date(2024, 1, 3)) == 0
    assert acc.sellable(date(2024, 1, 4)) == 100


def test_us_lot_bought_today_sellable():
    acc = _account("US")
    acc.buy(date(2024, 1, 3), 10, Decimal("10"), Decimal("2"))
    assert acc.sellable(date(2024, 1, 3)) == 10


def test_cn_lots_counted_separately():
    acc = _account("CN")
    acc.buy(date(2024, 1, 3), 100, Decimal("10"), Decimal("5"))
    acc.buy(date(2024, 1, 4), 200, Decimal("11"), Decimal("5"))
    assert acc.sellable(date(2024, 1, 4)) == 100
    assert acc.sellable(date(2024, 1, 5)) == 300


def test_cn_lot_bought_before_holiday_sellable_next_session():
    acc = _account("CN")
    acc.buy(date(2024, 9, 30), 100, Decimal("10"), Decimal("5"))
    assert acc.sellable(date(2024, 10, 8)) == 100


def test_fifo_sell_reduces_oldest_lot_first():
    acc = _account("CN")
    acc.buy(date(2024, 1, 3), 100, Decimal("10"), Decimal("5"))
    acc.buy(date(2024, 1, 4), 200, Decimal("11"), Decimal("5"))
    acc.sell(date(2024, 1, 5), 150, Decimal("12"), Decimal("5"))
    assert [lot.quantity for lot in acc.lots] == [150]
    assert acc.lots[0].buy_date == date(2024, 1, 4)


def test_engine_sell_before_buy_same_day_uses_only_old_lots():
    # 01-03 买入 100；01-03 收盘同时下单：卖 200、买 100。01-04 先卖后买：只能卖出旧的 100
    script = {
        date(2024, 1, 2): [buy_open(100)],
        date(2024, 1, 3): [sell_open(200), buy_open(100)],
    }
    r = run_fixture("cn_600519_2024_q1", "600519.SH", script)
    sells = [f for f in r.fills if f.side == "SELL"]
    assert sells[0].quantity == 100
    assert r.final_quantity == 100


def test_sell_without_position_rejected():
    r = run_fixture("cn_600519_2024_q1", "600519.SH", {date(2024, 1, 2): [sell_open(100)]})
    assert r.blocked[0].reason == BlockReason.NO_POSITION
