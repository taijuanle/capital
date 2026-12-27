"""费用（docs/rules/cn-trading-rules.md F1–F3；产品方案第 8.6 节）。"""

from datetime import date
from decimal import Decimal

import pytest

from backend.config import get_config
from backend.engine.constants import Side
from backend.market.fees import calc_fees

D = Decimal


@pytest.fixture(scope="module")
def fees():
    return get_config().fees


def test_cn_small_trade_pays_min_commission(fees):
    f = calc_fees("CN", Side.BUY, D("10.00"), 100, date(2024, 1, 2), fees)
    assert f.commission == D("5.00")  # 1000 × 0.00025 = 0.25 < 5
    assert f.stamp_tax == D("0")
    assert f.transfer_fee == D("0.01")  # 1000 × 0.00001
    assert f.total == D("5.01")


def test_cn_large_trade_commission_by_rate(fees):
    f = calc_fees("CN", Side.BUY, D("1700.00"), 100, date(2024, 1, 2), fees)
    assert f.commission == D("42.50")  # 170000 × 0.00025
    assert f.transfer_fee == D("1.70")


def test_stamp_tax_before_change(fees):
    f = calc_fees("CN", Side.SELL, D("1800.00"), 100, date(2023, 8, 25), fees)
    assert f.stamp_tax == D("180.00")  # 180000 × 0.001


def test_stamp_tax_after_change(fees):
    f = calc_fees("CN", Side.SELL, D("1800.00"), 100, date(2023, 8, 28), fees)
    assert f.stamp_tax == D("90.00")  # 180000 × 0.0005


def test_buy_has_no_stamp_tax(fees):
    assert calc_fees("CN", Side.BUY, D("1800.00"), 100, date(2023, 8, 25), fees).stamp_tax == 0


def test_us_100_shares_about_2_29(fees):
    f = calc_fees("US", Side.BUY, D("180.00"), 100, date(2024, 1, 2), fees)
    assert f.commission == D("0.99")
    assert f.platform_fee == D("1.00")
    assert f.settlement_fee == D("0.30")
    assert f.total == D("2.29")


def test_us_large_order_per_share(fees):
    f = calc_fees("US", Side.BUY, D("100.00"), 1000, date(2024, 1, 2), fees)
    assert f.commission == D("4.90")
    assert f.platform_fee == D("5.00")
    assert f.settlement_fee == D("3.00")


def test_us_cap_half_percent_but_not_below_minimums(fees):
    # 10000 股 × 0.5 美元 = 5000 美元；佣金 49 + 平台费 50 = 99 > 5000 × 0.5% = 25
    f = calc_fees("US", Side.BUY, D("0.50"), 10000, date(2024, 1, 2), fees)
    assert f.commission + f.platform_fee == D("25.00")
    # 1 股 × 10 美元：0.5% 上限 0.05 低于两项最低之和 1.99，按 1.99 收
    g = calc_fees("US", Side.BUY, D("10.00"), 1, date(2024, 1, 2), fees)
    assert g.commission + g.platform_fee == D("1.99")
