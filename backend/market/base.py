"""市场规则接口。只接收价格和日期，不读数据文件（plan.md 分层依赖规则）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from backend.config import MarketConfig


@dataclass(frozen=True)
class PriceLimits:
    up: Decimal | None
    down: Decimal | None


NO_LIMITS = PriceLimits(None, None)


class BarLike(Protocol):
    def __getitem__(self, key: str): ...


def _d(x) -> Decimal:
    return Decimal(repr(float(x)))


class MarketRules:
    market: str

    def __init__(self, cfg: MarketConfig):
        self.cfg = cfg

    @property
    def calendar(self) -> str:
        return self.cfg.calendar

    @property
    def lot_size(self) -> int:
        return self.cfg.lot_size

    @property
    def settlement_days(self) -> int:
        return self.cfg.settlement_days

    @property
    def price_tick(self) -> Decimal:
        return self.cfg.price_tick

    @property
    def first_days_unlimited(self) -> int:
        return self.cfg.first_days_unlimited

    def price_limits(self, board: str, is_st: bool, preclose: Decimal, day: date) -> PriceLimits:
        return NO_LIMITS

    def bar_limits(
        self,
        board: str,
        is_st: bool,
        preclose: Decimal,
        day: date,
        high: Decimal,
        low: Decimal,
    ) -> PriceLimits:
        """当天实际适用的涨跌停价。

        当天最高价高于涨停价或最低价低于跌停价，说明交易所这天没有设涨跌幅（例如上市首日、
        股改复牌首日），按不设处理。这类安排在开盘前就已公布，不算用到未来信息。
        """
        lim = self.price_limits(board, is_st, preclose, day)
        if lim.up is not None and high > lim.up:
            return NO_LIMITS
        if lim.down is not None and low < lim.down:
            return NO_LIMITS
        return lim

    def buy_quantity(self, raw_quantity: int) -> int:
        """向下取整到一手。"""
        return max(0, raw_quantity) // self.lot_size * self.lot_size

    def sell_quantity(self, requested: int, holding: int) -> int:
        """部分卖出取整到一手；卖出数量不少于持仓时全部卖出（零股只能一次卖完）。"""
        if requested >= holding:
            return holding
        if not self.cfg.odd_lot_sell_all_only:
            return max(0, requested)
        return max(0, requested) // self.lot_size * self.lot_size

    @staticmethod
    def opens_at_limit_up(bar: BarLike, lim: PriceLimits) -> bool:
        return lim.up is not None and _d(bar["open"]) >= lim.up

    @staticmethod
    def opens_at_limit_down(bar: BarLike, lim: PriceLimits) -> bool:
        return lim.down is not None and _d(bar["open"]) <= lim.down

    @staticmethod
    def is_one_price_limit_up(bar: BarLike, lim: PriceLimits) -> bool:
        return lim.up is not None and _d(bar["low"]) >= lim.up

    @staticmethod
    def is_one_price_limit_down(bar: BarLike, lim: PriceLimits) -> bool:
        return lim.down is not None and _d(bar["high"]) <= lim.down
