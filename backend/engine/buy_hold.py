"""买入持有：区间首日开盘用全部现金买入，持有到结束。引擎用它生成对照曲线。"""

from __future__ import annotations

from decimal import Decimal

from backend.engine.constants import OrderType, Side
from backend.engine.interfaces import DayContext, StartContext
from backend.engine.objects import OrderIntent, QuantitySpec

# 首日涨停、停牌买不进时一直等，直到买入为止
UNTIL_FILLED = 100_000


class BuyHoldSource:
    def on_start(self, ctx: StartContext) -> list[OrderIntent]:
        return [
            OrderIntent(
                Side.BUY,
                OrderType.MARKET_OPEN,
                QuantitySpec.target_percent(Decimal("1")),
                valid_days=UNTIL_FILLED,
                reason="买入持有：首日开盘全仓买入",
            )
        ]

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]:
        return []
