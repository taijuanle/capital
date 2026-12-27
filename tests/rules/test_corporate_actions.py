"""除权除息（cn-trading-rules.md T3；data-model.md CorporateAction）。"""

from datetime import date
from decimal import Decimal

from tests.conftest import load_fixture
from tests.rules.helpers import buy_open, make_engine

D = Decimal


def test_cash_dividend_adds_cash_keeps_shares():
    # 茅台 2024-06-19 除息 30.876 元/股
    data = load_fixture("cn_600519_2024_06", "600519.SH")
    eng = make_engine(data, "600519.SH", {date(2024, 6, 12): [buy_open(100)]})
    r = eng.run()
    snaps = {s.date: s for s in r.snapshots}
    before, after = snaps[date(2024, 6, 18)], snaps[date(2024, 6, 19)]
    assert after.quantity == before.quantity == 100
    assert after.cash - before.cash == D("3087.60")


def test_bonus_shares_and_dividend_together():
    # 茅台 2011-07-01 10 送 1 派 2.3：100 股 → 110 股，现金 +230
    data = load_fixture("cn_600519_2011_07", "600519.SH")
    eng = make_engine(data, "600519.SH", {date(2011, 6, 24): [buy_open(100)]})
    r = eng.run()
    (a,) = r.actions
    assert a.cash_received == D("230.00")
    assert a.quantity_after == 110
    snaps = {s.date: s for s in r.snapshots}
    before, after = snaps[date(2011, 6, 30)], snaps[date(2011, 7, 1)]
    # 资金曲线没有跳水：除权日权益变化 = 含权收益率 (191.63 × 1.1 + 2.3) / 212.63
    real = (D("191.63") * D("1.1") + D("2.3")) / D("212.63")
    mv_ratio = (after.market_value + D("230")) / before.market_value
    assert abs(mv_ratio - real) < D("0.000001")


def test_split_multiplies_shares_and_divides_cost():
    # 英伟达 2024-06-10 1 拆 10
    data = load_fixture("us_nvda_2024_06", "NVDA")
    eng = make_engine(data, "NVDA", {date(2024, 6, 3): [buy_open(10)]})
    eng.run()
    (lot,) = eng.account.lots
    assert lot.quantity == 100
    first_fill = eng.fills[0]
    cost_before = (first_fill.price * 10 + first_fill.fees.total) / 10
    assert lot.cost_price == cost_before / 10
