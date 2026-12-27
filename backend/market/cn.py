"""A 股规则（docs/rules/cn-trading-rules.md）。"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from backend.market.base import NO_LIMITS, MarketRules, PriceLimits


class CNRules(MarketRules):
    market = "CN"

    def price_limits(self, board: str, is_st: bool, preclose: Decimal, day: date) -> PriceLimits:
        pct = self.cfg.limit_pct_for(board, is_st, day)
        if pct is None or preclose is None or preclose <= 0:
            return NO_LIMITS
        tick = self.price_tick
        up = (preclose * (1 + pct)).quantize(tick, rounding=ROUND_HALF_UP)
        down = (preclose * (1 - pct)).quantize(tick, rounding=ROUND_HALF_UP)
        return PriceLimits(up=up, down=down)
