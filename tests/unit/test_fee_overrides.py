"""回测页自定义费用：只改佣金类和滑点，作用于全部生效分段（research.md R9）。"""

from datetime import date
from decimal import Decimal

import pytest

from backend.config import (
    EDITABLE_FEES,
    FEE_LABELS,
    FIXED_FEES,
    FeeOverrideError,
    load_config,
)


@pytest.fixture(scope="module")
def fees():
    return load_config().fees


def test_override_applies_to_every_segment(fees):
    custom = fees.with_overrides("CN", {"commission_rate": "0.0001", "commission_min": "1"})
    for day in (date(2010, 1, 4), date(2023, 8, 25), date(2023, 8, 28)):
        r = custom.cn_on(day)
        assert r.commission_rate == Decimal("0.0001")
        assert r.commission_min == Decimal("1")
        assert r.stamp_tax_sell == fees.cn_on(day).stamp_tax_sell
    assert custom.us_on(date(2024, 1, 2)) == fees.us_on(date(2024, 1, 2))
    assert fees.cn_on(date(2024, 1, 2)).commission_rate != Decimal("0.0001")


def test_us_override(fees):
    custom = fees.with_overrides("US", {"commission_per_share": "0", "slippage": "0.002"})
    r = custom.us_on(date(2024, 1, 2))
    assert r.commission_per_share == Decimal("0")
    assert r.slippage == Decimal("0.002")
    assert r.settlement_per_share == fees.us_on(date(2024, 1, 2)).settlement_per_share


def test_empty_override_is_default(fees):
    assert fees.with_overrides("CN", {}).snapshot() == fees.snapshot()


@pytest.mark.parametrize(
    "market,overrides,field",
    [
        ("CN", {"stamp_tax_sell": "0"}, "stamp_tax_sell"),
        ("CN", {"commission_per_share": "0.01"}, "commission_per_share"),
        ("US", {"sec_fee_enabled": "false"}, "sec_fee_enabled"),
        ("CN", {"commission_rate": "-0.0001"}, "commission_rate"),
        ("CN", {"commission_rate": "0.011"}, "commission_rate"),
        ("CN", {"slippage": "0.06"}, "slippage"),
        ("US", {"platform_per_share": "1.5"}, "platform_per_share"),
        ("US", {"commission_min": "abc"}, "commission_min"),
    ],
)
def test_bad_overrides_name_the_field(fees, market, overrides, field):
    with pytest.raises(FeeOverrideError, match=field):
        fees.with_overrides(market, overrides)


def test_editable_and_fixed_cover_every_field():
    from backend.config import CNFeeRates, USFeeRates

    for market, model in (("CN", CNFeeRates), ("US", USFeeRates)):
        assert set(EDITABLE_FEES[market]) | set(FIXED_FEES[market]) == set(model.model_fields)
        assert not set(EDITABLE_FEES[market]) & set(FIXED_FEES[market])
        assert set(FEE_LABELS[market]) == set(model.model_fields)
