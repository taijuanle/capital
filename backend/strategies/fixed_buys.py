"""买入照抄一份事先跑出来的买单，卖出按策略定义判断；卖出规则对比用。

这样每种卖出规则的买入日期和股数完全相同，差别只来自卖出。
卖出只会让现金变多，所以照抄的买单不会因为钱不够而变少。
"""

from __future__ import annotations

from datetime import date

from backend.engine.interfaces import DayContext, StartContext
from backend.engine.objects import Order, OrderIntent, QuantitySpec
from backend.strategies.definition import StrategyDefinition
from backend.strategies.rule_strategy import RuleStrategy


def buy_schedule(orders: list[Order], first_day: date) -> tuple[list[OrderIntent], dict]:
    """把已成交的买单换成按股数下单的意图：(区间第一天生效的, {信号日: [意图]})。"""
    at_start: list[OrderIntent] = []
    by_day: dict[date, list[OrderIntent]] = {}
    for o in orders:
        if o.side.value != "BUY" or not o.filled_quantity:
            continue
        intent = OrderIntent(
            o.side,
            o.order_type,
            QuantitySpec.shares(o.filled_quantity),
            limit_price=o.limit_price,
            valid_days=o.valid_days,
            reason=o.reason,
            tier=o.tier,
        )
        if o.active_from == first_day and o.created_on <= first_day:
            at_start.append(intent)
        else:
            by_day.setdefault(o.created_on, []).append(intent)
    return at_start, by_day


class FixedBuys(RuleStrategy):
    def __init__(
        self,
        definition: StrategyDefinition,
        at_start: list[OrderIntent],
        by_day: dict[date, list[OrderIntent]],
    ):
        super().__init__(definition)
        self.buying = False
        self.at_start = at_start
        self.by_day = by_day

    def on_start(self, ctx: StartContext) -> list[OrderIntent]:
        super().on_start(ctx)
        return list(self.at_start)

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]:
        return super().on_day_close(ctx) + list(self.by_day.get(ctx.today, []))
