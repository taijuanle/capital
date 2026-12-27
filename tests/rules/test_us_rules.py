"""美股规则：1 股为单位、当天买入当天可卖、没有涨跌停。"""

from datetime import date
from decimal import Decimal

from backend.config import get_config
from backend.engine.account import Account
from backend.market.us import USRules
from tests.rules.helpers import buy_open, run_fixture

D = Decimal


def rules() -> USRules:
    return USRules(get_config().markets["US"])


def test_one_share_lot():
    r = rules()
    assert r.lot_size == 1
    assert r.buy_quantity(7) == 7
    assert r.sell_quantity(3, 7) == 3


def test_same_day_sellable():
    acc = Account("AAPL", D("30000"), rules(), rules().calendar)
    acc.buy(date(2024, 1, 3), 5, D("184.22"), D("2.01"))
    assert acc.sellable(date(2024, 1, 3)) == 5


def test_no_price_limits_even_on_big_moves():
    r = rules()
    lim = r.price_limits("US", False, D("100"), date(2024, 1, 3))
    assert lim.up is None and lim.down is None


def test_buy_odd_quantity_fills_exactly():
    r = run_fixture("us_aapl_2024_q1", "AAPL", {date(2024, 1, 2): [buy_open(7)]})
    assert r.fills[0].quantity == 7
    assert r.blocked == []
