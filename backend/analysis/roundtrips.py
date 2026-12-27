"""按轮统计（data-model.md RoundTrip）：一轮从持仓由 0 变为正数开始，到再次归 0 结束。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from backend.engine.constants import Side
from backend.engine.objects import ActionEvent, DailySnapshot, Fill

ZERO = Decimal("0")


@dataclass
class RoundTrip:
    round_id: int
    start_date: date
    end_date: date | None  # 区间结束时未清仓为空，按最后一天收盘价估值
    fill_ids: list[str] = field(default_factory=list)
    buy_cost: Decimal = ZERO  # 买入金额 + 买入费用
    sell_proceeds: Decimal = ZERO  # 卖出金额 − 卖出费用
    dividends: Decimal = ZERO
    open_value: Decimal = ZERO  # 未清仓部分按最后收盘价的市值
    bought_quantity: int = 0
    max_floating_loss_pct: float = 0.0
    longest_underwater_days: int = 0
    # 本轮最后一个持仓日的加权平均成本（含费用，送转拆股后已按新股数调整）
    avg_cost: Decimal | None = None

    @property
    def pnl(self) -> Decimal:
        return self.sell_proceeds + self.dividends + self.open_value - self.buy_cost

    @property
    def pnl_pct(self) -> float:
        return float(self.pnl / self.buy_cost) if self.buy_cost else 0.0

    @property
    def closed(self) -> bool:
        return self.end_date is not None


def build_round_trips(
    fills: list[Fill], snapshots: list[DailySnapshot], actions: list[ActionEvent]
) -> list[RoundTrip]:
    rounds: list[RoundTrip] = []
    by_day: dict[date, list[Fill]] = {}
    for f in fills:
        by_day.setdefault(f.date, []).append(f)
    divs = {a.date: a.cash_received for a in actions}

    qty = 0
    cur: RoundTrip | None = None
    underwater = 0
    for snap in snapshots:
        d = snap.date
        if cur is not None and d in divs:
            cur.dividends += divs[d]
        for f in by_day.get(d, []):
            if f.side == Side.BUY:
                if qty == 0:
                    cur = RoundTrip(len(rounds) + 1, d, None)
                    rounds.append(cur)
                    underwater = 0
                cur.buy_cost += f.amount + f.fees.total
                cur.bought_quantity += f.quantity
                qty += f.quantity
                cur.fill_ids.append(f.fill_id)
            else:
                cur.sell_proceeds += f.amount - f.fees.total
                cur.fill_ids.append(f.fill_id)
                qty -= f.quantity
                if qty <= 0:  # 同一天先清仓再买入时，旧的一轮在这里结束
                    cur.end_date = d
                    cur = None
                    qty = 0
        # 送转拆股后以账户数量为准
        qty = snap.quantity
        if cur is None or qty == 0 or not snap.avg_cost:
            continue
        cur.avg_cost = snap.avg_cost
        floating = float(snap.close / snap.avg_cost - 1)
        cur.max_floating_loss_pct = min(cur.max_floating_loss_pct, floating)
        underwater = underwater + 1 if floating < 0 else 0
        cur.longest_underwater_days = max(cur.longest_underwater_days, underwater)

    if cur is not None and snapshots:
        last = snapshots[-1]
        cur.open_value = last.close * last.quantity
    return rounds
