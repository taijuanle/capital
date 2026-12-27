"""资金计划检查（data-model.md FundPlan / FundPlanState），撮合买单时调用。

- 本轮这一档已经买过，或档位超过计划档数 → 拒绝，原因“资金计划已用完”。
- 买入后现金会低于“当时总资产 × 保留现金比例” → 按手缩减到不低于为止；
  一手都买不了 → 拒绝，原因“会突破保留现金”。
一轮从空仓买入开始，到卖到空仓结束；空仓后档位全部重置。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from backend.engine.constants import BlockReason, Side
from backend.engine.objects import FundPlan, TierUse


@dataclass
class FundPlanState:
    plan: FundPlan
    used: dict[int, TierUse] = field(default_factory=dict)
    history: list[list[TierUse]] = field(default_factory=list)  # 已结束各轮的档位使用

    def _tier_of(self, order) -> int:
        return order.tier if order.tier is not None else len(self.used) + 1

    def allowed_quantity(
        self,
        order,
        qty: int,
        price: Decimal,
        account,
        bar,
        fee_of: Callable[[int], Decimal],
        lot: int,
    ) -> tuple[int, BlockReason | None, str]:
        p = self.plan
        tier = self._tier_of(order)
        if tier > p.tiers or tier in self.used:
            return 0, BlockReason.FUND_PLAN_EXHAUSTED, f"资金计划共 {p.tiers} 档，本轮已经用完"
        if p.reserve_cash_pct <= 0:
            return qty, None, ""
        floor = (account.cash + price * account.quantity) * p.reserve_cash_pct
        allowed = qty
        while allowed > 0 and account.cash - price * allowed - fee_of(allowed) < floor:
            allowed -= lot
        if allowed == qty:
            return qty, None, ""
        text = f"买入后现金要保留总资产的 {p.reserve_cash_pct:.0%}（{floor:.2f}）"
        if allowed <= 0:
            return 0, BlockReason.RESERVE_CASH, text + "，一手也买不了"
        return allowed, BlockReason.RESERVE_CASH, text + "，按可买数量成交"

    def on_fill(self, order, day: date, amount: Decimal, quantity_after: int) -> None:
        if order.side == Side.BUY:
            tier = self._tier_of(order)
            self.used[tier] = TierUse(tier, day, amount)
        elif quantity_after == 0 and self.used:
            self.history.append(sorted(self.used.values(), key=lambda u: u.tier))
            self.used = {}

    def rounds(self) -> list[list[TierUse]]:
        """各轮的档位使用，最后一轮可能还没结束。"""
        out = list(self.history)
        if self.used:
            out.append(sorted(self.used.values(), key=lambda u: u.tier))
        return out
