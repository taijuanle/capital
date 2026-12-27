"""四种数量写法（data-model.md QuantitySpec）在撮合时换算成股数。"""

from datetime import date
from decimal import Decimal

from backend.engine.constants import BlockReason, OrderType, Side
from backend.engine.objects import OrderIntent, QuantitySpec
from tests.rules.helpers import blocks_of, buy_open, run_fixture

D = Decimal
FX = "cn_600519_2024_q1"
SYM = "600519.SH"
D1, D2, D3 = date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)


def buy(spec: QuantitySpec) -> OrderIntent:
    return OrderIntent(Side.BUY, OrderType.MARKET_OPEN, spec)


def sell(spec: QuantitySpec) -> OrderIntent:
    return OrderIntent(Side.SELL, OrderType.MARKET_OPEN, spec)


def test_amount_buys_whole_lots_within_amount():
    r = run_fixture(
        FX, SYM, {D1: [buy(QuantitySpec.amount(500000))]}, initial_cash="1000000", end=D3
    )
    f = r.fills[0]
    assert f.quantity == int(D(500000) / f.price) // 100 * 100
    assert f.amount <= 500000


def test_target_percent_measured_against_equity_at_open():
    r = run_fixture(
        FX, SYM, {D1: [buy(QuantitySpec.target_percent("0.5"))]}, initial_cash="1000000", end=D3
    )
    f = r.fills[0]
    assert f.amount <= D(500000)
    assert f.amount + f.price * 100 > D(500000)  # 再多一手就超过目标


def test_target_percent_already_reached_is_blocked():
    script = {
        D1: [buy_open(300)],
        D2: [buy(QuantitySpec.target_percent("0.1"))],
    }
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=date(2024, 1, 8))
    assert len(r.fills) == 1
    assert blocks_of(r, "O0002") == [BlockReason.LESS_THAN_LOT]


def test_position_percent_sells_share_of_holding():
    script = {D1: [buy_open(400)], D2: [sell(QuantitySpec.position_percent("0.5"))]}
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=date(2024, 1, 8))
    assert [f.quantity for f in r.fills if f.side == Side.SELL] == [200]


def test_sell_by_amount_and_buy_by_position_percent_are_invalid():
    script = {
        D1: [
            sell(QuantitySpec.amount(10000)),
            buy(QuantitySpec.position_percent("0.5")),
        ]
    }
    r = run_fixture(FX, SYM, script, end=D3)
    assert not r.fills
    assert blocks_of(r, "O0001") == [BlockReason.INVALID_ORDER]
    assert blocks_of(r, "O0002") == [BlockReason.INVALID_ORDER]
