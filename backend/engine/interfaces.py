"""引擎与决策来源之间的接口（contracts/decision-source.md）。

放在引擎层，是为了让引擎构造上下文时不依赖决策来源层；`backend.strategies.base` 再导出。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from backend.engine.objects import AccountSnapshot, BlockedEvent, Fill, Order, OrderIntent


@dataclass(frozen=True)
class MarketInfo:
    market: str
    lot_size: int
    settlement_days: int


@dataclass(frozen=True)
class StartContext:
    """区间第一个交易日开盘前。history 只到前一个交易日，区间从数据首日开始时为 None。"""

    first_day: date
    history: Any
    account: AccountSnapshot
    market: MarketInfo
    benchmark: Any = None


@dataclass(frozen=True)
class DayContext:
    today: date
    history: Any  # backend.data.repository.HistoryView：只含 today 及以前
    account: AccountSnapshot
    open_orders: tuple[Order, ...]
    market: MarketInfo
    benchmark: Any = None  # 基准指数的 HistoryView，可为空


class DecisionSource(Protocol):
    def on_start(self, ctx: StartContext) -> list[OrderIntent] | None:
        """返回的订单在区间第一个交易日生效。"""
        ...

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]: ...


class FillListener(Protocol):
    def on_fill(self, fill: Fill, ctx: DayContext) -> None: ...

    def on_blocked(self, event: BlockedEvent, ctx: DayContext) -> None: ...
