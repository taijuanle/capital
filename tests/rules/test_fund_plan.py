"""资金计划（data-model.md FundPlan）：档位用完拒绝、保留现金缩减或拒绝、每轮重置。"""

from datetime import date
from decimal import Decimal

from backend.engine.constants import BlockReason, OrderType, Side
from backend.engine.objects import FundPlan, OrderIntent, QuantitySpec
from tests.rules.helpers import blocks_of, run_fixture, sell_open

D = Decimal
FX = "cn_600519_2024_q1"
SYM = "600519.SH"
DAYS = [date(2024, 1, d) for d in (2, 3, 4, 5, 8, 9, 10, 11)]


def tier_buy(tier: int, amount: int) -> OrderIntent:
    return OrderIntent(Side.BUY, OrderType.MARKET_OPEN, QuantitySpec.amount(amount), tier=tier)


def plan(tiers: int, weight: str, reserve: str = "0") -> FundPlan:
    return FundPlan(tiers, tuple(D(weight) for _ in range(tiers)), D(reserve))


def test_tier_beyond_plan_is_rejected():
    script = {DAYS[0]: [tier_buy(1, 200000)], DAYS[1]: [tier_buy(2, 200000)]}
    script[DAYS[2]] = [tier_buy(3, 200000)]
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=DAYS[5], fund_plan=plan(2, "0.4"))
    assert [f.tier for f in r.fills] == [1, 2]
    assert blocks_of(r, "O0003") == [BlockReason.FUND_PLAN_EXHAUSTED]


def test_same_tier_twice_in_a_round_is_rejected():
    script = {DAYS[0]: [tier_buy(1, 200000)], DAYS[1]: [tier_buy(1, 200000)]}
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=DAYS[4], fund_plan=plan(4, "0.2"))
    assert len(r.fills) == 1
    assert blocks_of(r, "O0002") == [BlockReason.FUND_PLAN_EXHAUSTED]


def test_reserve_cash_shrinks_order():
    script = {DAYS[0]: [tier_buy(1, 950000)]}
    r = run_fixture(
        FX, SYM, script, initial_cash="1000000", end=DAYS[3], fund_plan=plan(1, "0.8", "0.2")
    )
    f = r.fills[0]
    equity = f.cash_after + f.price * f.quantity
    assert f.cash_after >= equity * D("0.2")
    # 再多一手就会低于保留现金
    assert f.cash_after - f.price * 100 < (equity) * D("0.2")
    b = r.blocked[0]
    assert b.reason == BlockReason.RESERVE_CASH
    assert b.requested_quantity > b.actual_quantity == f.quantity


def test_reserve_cash_rejects_when_not_even_one_lot_fits():
    script = {DAYS[0]: [tier_buy(1, 190000)]}
    r = run_fixture(
        FX, SYM, script, initial_cash="200000", end=DAYS[3], fund_plan=plan(1, "0.5", "0.5")
    )
    assert not r.fills
    assert blocks_of(r, "O0001") == [BlockReason.RESERVE_CASH]


def test_tiers_reset_after_position_cleared():
    script = {
        DAYS[0]: [tier_buy(1, 200000)],
        DAYS[2]: [sell_open(100)],
        DAYS[4]: [tier_buy(1, 200000)],
    }
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=DAYS[7], fund_plan=plan(1, "0.5"))
    buys = [f for f in r.fills if f.side == Side.BUY]
    assert [f.tier for f in buys] == [1, 1]
    assert not r.blocked


def test_no_plan_means_no_check():
    script = {DAYS[0]: [tier_buy(1, 200000)], DAYS[1]: [tier_buy(1, 200000)]}
    r = run_fixture(FX, SYM, script, initial_cash="1000000", end=DAYS[4])
    assert len(r.fills) == 2
