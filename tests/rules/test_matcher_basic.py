"""日线撮合（docs/rules/order-matching-rules.md M1–M4；cn-trading-rules.md L2–L6）。"""

from datetime import date

from backend.engine.constants import BlockReason, Status
from tests.rules.helpers import D, buy_limit, buy_open, run_fixture, sell_open

Q1 = "cn_600519_2024_q1"
MT = "600519.SH"


def test_market_open_buy_next_day_with_slippage():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_open(100)]})
    f = r.fills[0]
    assert f.date == date(2024, 1, 3)
    # 开盘 1681.11 × 1.0005 = 1681.950555，买入向上取到 0.01
    assert f.price == D("1681.96")
    assert f.quantity == 100
    assert f.fees.commission == D("42.05")  # 168196 × 0.00025 = 42.049
    assert f.fees.transfer_fee == D("1.68")
    assert f.fees.stamp_tax == 0
    assert f.cash_after == D("300000") - D("168196") - D("43.73")


def test_market_open_sell_with_slippage():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_open(100)], date(2024, 1, 3): [sell_open(100)]})
    s = r.fills[1]
    assert s.date == date(2024, 1, 4)
    # 开盘 1693.00 × 0.9995 = 1692.1535，卖出向下取到 0.01
    assert s.price == D("1692.15")
    assert s.fees.stamp_tax == D("84.61")  # 169215 × 0.0005 = 84.6075


def test_limit_buy_fills_at_limit_when_low_below():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_limit(100, "1680.00")]})
    assert r.fills[0].date == date(2024, 1, 3)
    assert r.fills[0].price == D("1680.00")


def test_limit_buy_fills_at_open_when_open_below_limit():
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_limit(100, "1700.00")]})
    assert r.fills[0].price == D("1681.96")


def test_limit_equal_to_low_does_not_fill():
    # 2024-01-03 最低价 1676.33，限价刚好等于最低价不成交（D1）
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_limit(100, "1676.33")]})
    assert r.fills == []
    assert r.orders[0].status == Status.EXPIRED
    assert [b.reason for b in r.blocked] == [BlockReason.EXPIRED]


def test_limit_order_valid_several_days():
    # 1660 在 01-03 未触及（最低 1676.33），01-04 最低 1662.93 未触及，01-05 最低 1652.11 触及
    r = run_fixture(Q1, MT, {date(2024, 1, 2): [buy_limit(100, "1660.00", valid_days=3)]})
    assert r.fills[0].date == date(2024, 1, 5)
    assert r.fills[0].price == D("1660.00")


def test_one_price_limit_up_blocks_all_buys():
    script = {date(2018, 6, 19): [buy_open(100), buy_limit(100, "70.00")]}
    r = run_fixture(
        "cn_300750_2018_06", "300750.SZ", script, board="CHINEXT", list_date=date(2018, 6, 11)
    )
    assert r.fills == []
    assert [b.reason for b in r.blocked if b.date == date(2018, 6, 20)] == [
        BlockReason.LIMIT_UP,
        BlockReason.LIMIT_UP,
    ]


def test_open_limit_up_then_broken_limit_order_fills():
    # 2006-04-19 涨停价 82.89，开盘涨停，最低 82.08
    script = {date(2006, 4, 18): [buy_open(100), buy_limit(100, "82.50")]}
    r = run_fixture("cn_600519_2006_04", MT, script)
    assert [b.reason for b in r.blocked if b.date == date(2006, 4, 19)] == [BlockReason.LIMIT_UP]
    assert len(r.fills) == 1
    assert r.fills[0].price == D("82.50")


def test_limit_at_or_above_limit_up_cannot_fill_on_limit_up_open():
    script = {date(2006, 4, 18): [buy_limit(100, "82.89")]}
    r = run_fixture("cn_600519_2006_04", MT, script)
    assert r.fills == []
    assert r.blocked[0].reason == BlockReason.LIMIT_UP


def test_first_days_after_listing_not_tradable():
    script = {date(2018, 6, 11): [buy_open(100)]}
    r = run_fixture(
        "cn_300750_2018_06", "300750.SZ", script, board="CHINEXT", list_date=date(2018, 6, 11)
    )
    assert r.blocked[0].reason == BlockReason.NOT_LISTED
