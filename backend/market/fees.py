"""按交易日适用的费率计算费用（产品方案第 8.6 节；docs/rules/cn-trading-rules.md F1–F3）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from backend.config import FeeTable

CENT = Decimal("0.01")
ZERO = Decimal("0")


def _cent(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class FeeBreakdown:
    commission: Decimal = ZERO
    stamp_tax: Decimal = ZERO
    transfer_fee: Decimal = ZERO
    platform_fee: Decimal = ZERO
    settlement_fee: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return (
            self.commission
            + self.stamp_tax
            + self.transfer_fee
            + self.platform_fee
            + self.settlement_fee
        )


def calc_fees(
    market: str, side: str, price: Decimal, quantity: int, day: date, table: FeeTable
) -> FeeBreakdown:
    """side 为 "BUY" 或 "SELL"。每笔成交单独计算，各项分别四舍五入到分。"""
    amount = price * quantity
    if market == "CN":
        r = table.cn_on(day)
        return FeeBreakdown(
            commission=_cent(max(amount * r.commission_rate, r.commission_min)),
            stamp_tax=_cent(amount * r.stamp_tax_sell) if side == "SELL" else ZERO,
            transfer_fee=_cent(amount * r.transfer_fee_rate),
        )
    if market == "US":
        r = table.us_on(day)
        commission = _cent(max(r.commission_per_share * quantity, r.commission_min))
        platform = _cent(max(r.platform_per_share * quantity, r.platform_min))
        cap = _cent(max(amount * r.commission_platform_cap_rate, r.commission_min + r.platform_min))
        if commission + platform > cap:
            # 上限按两项合计计算，按原比例分摊
            commission = _cent(cap * commission / (commission + platform))
            platform = cap - commission
        return FeeBreakdown(
            commission=commission,
            platform_fee=platform,
            settlement_fee=_cent(r.settlement_per_share * quantity),
        )
    raise ValueError(f"未知市场 {market}")
