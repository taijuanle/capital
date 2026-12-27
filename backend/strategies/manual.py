"""手动下单（历史重放，contracts/decision-source.md“手动下单”）。

用户在收盘后提交的订单先放在这里，引擎下一次向决策来源要订单时交出去。
撤单通过引擎的 cancel(order_id) 完成，不经过这里。
"""

from __future__ import annotations

from backend.engine.interfaces import DayContext, StartContext
from backend.engine.objects import OrderIntent


class ManualSource:
    def __init__(self) -> None:
        self._pending: list[OrderIntent] = []

    def add(self, intent: OrderIntent) -> None:
        self._pending.append(intent)

    def on_start(self, ctx: StartContext) -> None:
        return None

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]:
        out, self._pending = self._pending, []
        return out
