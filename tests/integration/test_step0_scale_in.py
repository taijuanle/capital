"""第 0 步完成标准：茅台 2024 年初分 3 批买入，逐笔与手工计算一致。

手工计算（滑点 0.05%，买入价向上取到 0.01；佣金万 2.5 最低 5 元；过户费 0.001%）：
  01-03 开盘 1681.11 → 1681.950555 → 1681.96；金额 168196.00；佣金 42.05；过户费 1.68
  01-10 开盘 1641.10 → 1641.92055  → 1641.93；金额 164193.00；佣金 41.05；过户费 1.64
  01-17 开盘 1630.00 → 1630.815    → 1630.82；金额 163082.00；佣金 40.77；过户费 1.63
初始资金 60 万元。
"""

from datetime import date
from decimal import Decimal

from tests.rules.helpers import buy_open, run_fixture

D = Decimal

EXPECTED = [
    (date(2024, 1, 3), D("1681.96"), D("42.05"), D("1.68")),
    (date(2024, 1, 10), D("1641.93"), D("41.05"), D("1.64")),
    (date(2024, 1, 17), D("1630.82"), D("40.77"), D("1.63")),
]


def test_three_tier_scale_in_matches_hand_calculation():
    script = {
        date(2024, 1, 2): [buy_open(100, reason="第 1 档", tier=1)],
        date(2024, 1, 9): [buy_open(100, reason="第 2 档", tier=2)],
        date(2024, 1, 16): [buy_open(100, reason="第 3 档", tier=3)],
    }
    r = run_fixture("cn_600519_2024_q1", "600519.SH", script, initial_cash="600000")

    assert len(r.fills) == 3
    cash = D("600000")
    for fill, (day, price, commission, transfer) in zip(r.fills, EXPECTED, strict=True):
        assert fill.date == day
        assert fill.price == price
        assert fill.quantity == 100
        assert fill.fees.commission == commission
        assert fill.fees.transfer_fee == transfer
        assert fill.fees.stamp_tax == 0
        cash -= price * 100 + commission + transfer
        assert fill.cash_after == cash
    assert [f.tier for f in r.fills] == [1, 2, 3]

    assert r.final_quantity == 300
    total_cost = sum(p * 100 + c + t for _, p, c, t in EXPECTED)
    assert r.final_cash == D("600000") - total_cost

    last = r.snapshots[-1]
    assert last.quantity == 300
    assert last.equity == r.final_cash + last.close * 300


def test_dividend_paid_on_ex_date():
    # 茅台 2024-06-19 除息，每股 30.876 元
    script = {date(2024, 6, 12): [buy_open(100)]}
    r = run_fixture("cn_600519_2024_06", "600519.SH", script)
    assert len(r.actions) == 1
    a = r.actions[0]
    assert a.date == date(2024, 6, 19)
    assert a.cash_received == D("3087.60")
    snaps = {s.date: s for s in r.snapshots}
    assert snaps[date(2024, 6, 19)].cash == snaps[date(2024, 6, 18)].cash + D("3087.60")


def test_split_adjusts_shares():
    script = {date(2024, 6, 3): [buy_open(10)]}
    r = run_fixture("us_nvda_2024_06", "NVDA", script)
    split = next(a for a in r.actions if a.share_ratio == 10)
    assert split.date == date(2024, 6, 10)
    assert split.quantity_after == 100
    snaps = {s.date: s for s in r.snapshots}
    before, after = snaps[date(2024, 6, 7)], snaps[date(2024, 6, 10)]
    # 拆股当天市值变化 = 股价自身涨跌（121.79 / 120.888），没有虚假的暴跌
    assert abs(after.market_value / before.market_value - D("121.79") / D("120.888")) < D("0.0001")
