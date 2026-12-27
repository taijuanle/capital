"""A 股涨跌停（docs/rules/cn-trading-rules.md L1、L5、L6；research.md R6）。"""

from datetime import date
from decimal import Decimal

import pytest

from backend.config import get_config
from backend.market.cn import CNRules

D = Decimal


@pytest.fixture(scope="module")
def cn():
    return CNRules(get_config().markets["CN"])


def test_limit_price_rounds_half_up(cn):
    lim = cn.price_limits("MAIN", False, D("16.55"), date(2024, 1, 2))
    assert lim.up == D("18.21")  # 16.55 × 1.1 = 18.205 → 18.21
    assert lim.down == D("14.90")  # 16.55 × 0.9 = 14.895 → 14.90


def test_chinext_limit_changes_on_2020_08_24(cn):
    before = cn.price_limits("CHINEXT", False, D("100"), date(2020, 8, 21))
    after = cn.price_limits("CHINEXT", False, D("100"), date(2020, 8, 24))
    assert before.up == D("110.00")
    assert after.up == D("120.00")


def test_st_limit_is_5_percent(cn):
    assert cn.price_limits("MAIN", True, D("10"), date(2021, 1, 4)).up == D("10.50")


def test_star_limit_is_20_percent(cn):
    assert cn.price_limits("STAR", False, D("50"), date(2021, 1, 4)).down == D("40.00")


def test_catl_one_price_limit_up_2018_06_20(cn, fixture_data):
    data = fixture_data("cn_300750_2018_06", "300750.SZ")
    bar = data.bar(date(2018, 6, 20))
    lim = cn.price_limits("CHINEXT", False, D(str(bar["preclose"])), bar["date"])
    assert cn.is_one_price_limit_up(bar, lim)
    assert cn.opens_at_limit_up(bar, lim)


def test_moutai_open_limit_up_then_broken_2006_04_19(cn, fixture_data):
    data = fixture_data("cn_600519_2006_04", "600519.SH")
    bar = data.bar(date(2006, 4, 19))
    lim = cn.price_limits("MAIN", False, D(str(bar["preclose"])), bar["date"])
    assert cn.opens_at_limit_up(bar, lim)
    assert not cn.is_one_price_limit_up(bar, lim)


def test_moutai_one_price_limit_down_2018_10_29(cn, fixture_data):
    data = fixture_data("cn_600519_2018_10", "600519.SH")
    bar = data.bar(date(2018, 10, 29))
    lim = cn.price_limits("MAIN", False, D(str(bar["preclose"])), bar["date"])
    assert cn.is_one_price_limit_down(bar, lim)


def test_no_limits_when_prices_traded_beyond_them(cn):
    # 茅台 2006-05-25 股改复牌首日：前收 44.97，按 10% 算跌停 40.47，当天最低 38.10
    day = date(2006, 5, 25)
    lim = cn.bar_limits("MAIN", False, D("44.97"), day, D("47.00"), D("38.10"))
    assert lim.up is None and lim.down is None
    # 宁德时代 2018-06-11 上市首日：前收（发行价）25.14，按 10% 算涨停 27.65，当天最高 36.20
    lim = cn.bar_limits("CHINEXT", False, D("25.14"), date(2018, 6, 11), D("36.20"), D("30.17"))
    assert lim.up is None
    # 普通交易日照常
    lim = cn.bar_limits("MAIN", False, D("16.55"), date(2024, 1, 2), D("18.21"), D("16.00"))
    assert lim.up == D("18.21")


def test_index_has_no_limits(cn):
    assert cn.price_limits("INDEX", False, D("3000"), date(2024, 1, 2)).up is None


def test_sell_quantity_odd_lot(cn):
    assert cn.sell_quantity(requested=120, holding=150) == 100
    assert cn.sell_quantity(requested=60, holding=150) == 0
    assert cn.sell_quantity(requested=150, holding=150) == 150
    assert cn.sell_quantity(requested=500, holding=150) == 150


def test_buy_quantity_floors_to_lot(cn):
    assert cn.buy_quantity(199) == 100
    assert cn.buy_quantity(99) == 0
