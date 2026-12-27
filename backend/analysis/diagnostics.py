"""交易习惯诊断（data-model.md SellDiagnostic、RunDiagnostics；产品方案第 3.2、9 节）。

诊断只用于事后分析，可以使用卖出日以后的数据；它不参与任何决策。
涨幅、反弹一律换算成后复权价比较，避免拆股、分红把涨跌算错。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from backend.analysis.roundtrips import RoundTrip
from backend.engine.constants import BlockReason, Side
from backend.engine.objects import BlockedEvent, Fill, Order

WINDOWS = (60, 120, 250)
SOLD_EARLY_RISE = 0.30  # 卖出后 250 个交易日内又涨这么多，算“卖飞”
NO_MONEY = (
    BlockReason.INSUFFICIENT_CASH,
    BlockReason.FUND_PLAN_EXHAUSTED,
    BlockReason.RESERVE_CASH,
)


@dataclass(frozen=True)
class PriceSeries:
    """回测区间内每个交易日的收盘价和后复权因子（后复权价 = 价格 × 因子）。"""

    dates: list[date]
    close: list[float]
    factor: list[float]

    def adj(self, i: int) -> float:
        return self.close[i] * self.factor[i]


@dataclass
class SellDiagnostic:
    fill_id: str
    date: date
    price: Decimal
    quantity: int
    reason: str
    is_loss: bool
    avg_cost: Decimal | None
    max_rise: dict[int, float | None] = field(default_factory=dict)
    rise_days: dict[int, int] = field(default_factory=dict)  # 实际看了多少个交易日
    hold_to_end_diff: Decimal | None = None
    max_rebound: float | None = None
    days_to_sell_price: int | None = None
    days_to_cost: int | None = None

    def to_dict(self) -> dict:
        return {
            "fill_id": self.fill_id,
            "date": self.date.isoformat(),
            "price": str(self.price),
            "quantity": self.quantity,
            "reason": self.reason,
            "is_loss": self.is_loss,
            "avg_cost": str(self.avg_cost.quantize(Decimal("0.0001"))) if self.avg_cost else None,
            "max_rise": {
                str(n): {
                    "value": _r(self.max_rise[n]),
                    "days": self.rise_days[n],
                    "partial": self.rise_days[n] < n,
                }
                for n in WINDOWS
            },
            "hold_to_end_diff": _money(self.hold_to_end_diff),
            "max_rebound": _r(self.max_rebound),
            "days_to_sell_price": self.days_to_sell_price,
            "days_to_cost": self.days_to_cost,
        }


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 6)


def _money(x: Decimal | None) -> str | None:
    return None if x is None else format(x.quantize(Decimal("0.01")), "f")


def _first_at_or_above(prices: PriceSeries, start: int, target: float) -> int | None:
    for k in range(start + 1, len(prices.dates)):
        if prices.adj(k) >= target:
            return k - start
    return None


def diagnose_sell(f: Fill, prices: PriceSeries, i: int) -> SellDiagnostic:
    """i 为卖出日在 prices 中的位置。"""
    sell_adj = float(f.price) * prices.factor[i]
    cost = f.avg_cost_before
    d = SellDiagnostic(
        fill_id=f.fill_id,
        date=f.date,
        price=f.price,
        quantity=f.quantity,
        reason=f.reason,
        is_loss=cost is not None and f.price < cost,
        avg_cost=cost,
    )
    last = len(prices.dates) - 1
    for n in WINDOWS:
        hi = min(i + n, last)
        d.rise_days[n] = hi - i
        after = [prices.adj(k) for k in range(i + 1, hi + 1)]
        d.max_rise[n] = max(after) / sell_adj - 1 if after else None
    # 卖出的股数拿到区间结束：按后复权涨幅折算，分红视为再投入
    end_value = Decimal(repr(prices.adj(last) / prices.factor[i])) * f.quantity
    d.hold_to_end_diff = end_value - f.price * f.quantity
    if d.is_loss:
        after = [prices.adj(k) for k in range(i + 1, last + 1)]
        d.max_rebound = max(after) / sell_adj - 1 if after else None
        d.days_to_sell_price = _first_at_or_above(prices, i, sell_adj)
        d.days_to_cost = _first_at_or_above(prices, i, float(cost) * prices.factor[i])
    return d


def _item(label: str, value, unit: str, explanation: str, dates: list[str] | None = None):
    out = {"label": label, "value": value, "unit": unit, "explanation": explanation}
    if dates is not None:
        out["dates"] = dates
    return out


def _avg_cost_vs_mean(r: RoundTrip, fills: dict[str, Fill], prices: PriceSeries, pos) -> dict:
    """本轮平均买入价（后复权）比持有期间平均收盘价（后复权）高或低多少。"""
    money = 0.0
    shares = 0.0  # 后复权口径的股数
    for fid in r.fill_ids:
        f = fills[fid]
        if f.side != Side.BUY:
            continue
        amount = float(f.price) * f.quantity
        money += amount
        shares += amount / (float(f.price) * prices.factor[pos[f.date]])
    a = pos[r.start_date]
    b = pos[r.end_date] if r.end_date else len(prices.dates) - 1
    mean = sum(prices.adj(k) for k in range(a, b + 1)) / (b - a + 1)
    avg = money / shares if shares else None
    return {
        "round_id": r.round_id,
        "diff": _r(avg / mean - 1) if avg else None,
    }


def diagnose(
    fills: list[Fill],
    blocked: list[BlockedEvent],
    orders: list[Order],
    rounds: list[RoundTrip],
    prices: PriceSeries,
    currency: str = "元",
) -> dict:
    pos = {d: i for i, d in enumerate(prices.dates)}
    sells = [diagnose_sell(f, prices, pos[f.date]) for f in fills if f.side == Side.SELL]
    by_id = {f.fill_id: f for f in fills}

    early = [s for s in sells if (s.max_rise[250] or 0) >= SOLD_EARLY_RISE]
    rises = [s.max_rise[250] for s in sells if s.max_rise[250] is not None]
    hold_diff = sum((s.hold_to_end_diff for s in sells), Decimal("0"))
    losses = [s for s in sells if s.is_loss]
    rebounds = [s.max_rebound for s in losses if s.max_rebound is not None]
    never_back = [s for s in losses if s.days_to_sell_price is None]

    buy_ids = {o.order_id for o in orders if o.side == Side.BUY}
    no_money = sorted(
        {
            b.date.isoformat()
            for b in blocked
            if b.order_id in buy_ids and b.reason in NO_MONEY and not b.actual_quantity
        }
    )

    worst = min(rounds, key=lambda r: r.max_floating_loss_pct, default=None)
    longest = max(rounds, key=lambda r: r.longest_underwater_days, default=None)
    costs = [_avg_cost_vs_mean(r, by_id, prices, pos) for r in rounds]
    cost_diffs = [c["diff"] for c in costs if c["diff"] is not None]

    def span(r: RoundTrip | None) -> list[str]:
        if r is None:
            return []
        return [r.start_date.isoformat(), r.end_date.isoformat() if r.end_date else "区间结束"]

    summary = {
        "sell_count": _item(
            "卖出次数", len(sells), "次", "一共卖出了多少笔，下面的卖飞、割肉都从这些卖出里统计"
        ),
        "sold_early": _item(
            "卖飞次数",
            len(early),
            "次",
            f"卖出后一年（250 个交易日）内股价又涨了 {SOLD_EARLY_RISE:.0%} 以上的卖出笔数；"
            "次数多说明经常卖早了",
            [s.date.isoformat() for s in early],
        ),
        "avg_rise_250": _item(
            "卖出后一年内平均最大涨幅",
            _r(sum(rises) / len(rises)) if rises else None,
            "%",
            "每次卖出后 250 个交易日里股价最多又涨了多少，取平均；剩余不足 250 天的按实际天数算",
        ),
        "hold_to_end_diff": _item(
            "卖出部分拿到结束的差额",
            _money(hold_diff),
            currency,
            "如果卖出的股票都一直拿到区间结束，和实际卖出相比多赚（正数）或少赚（负数）多少；"
            "分红按再投入折算",
        ),
        "loss_sells": _item(
            "亏损卖出次数",
            len(losses),
            "次",
            "卖出价低于当时平均持仓成本的笔数，也就是割肉的次数",
            [s.date.isoformat() for s in losses],
        ),
        "loss_rebound": _item(
            "割肉后平均最大反弹",
            _r(sum(rebounds) / len(rebounds)) if rebounds else None,
            "%",
            "每次亏损卖出后，到区间结束股价最多反弹了多少，取平均；数值大说明割在了底部附近",
        ),
        "loss_never_back": _item(
            "割肉后没回到卖出价的次数",
            len(never_back),
            "次",
            "亏损卖出后直到区间结束，收盘价都没有回到卖出价的笔数；这些割肉事后看是对的",
            [s.date.isoformat() for s in never_back],
        ),
        "max_floating_loss": _item(
            "最大浮亏",
            _r(worst.max_floating_loss_pct) if worst else None,
            "%",
            "持仓期间账面最多亏过多少（相对平均成本）；这是这套做法要扛多深的答案",
            span(worst),
        ),
        "longest_underwater": _item(
            "最长浮亏天数",
            longest.longest_underwater_days if longest else 0,
            "天",
            "持仓连续处于亏损状态最长有多少个交易日；这是要扛多久的答案",
            span(longest),
        ),
        "no_money": _item(
            "资金不足次数",
            len(no_money),
            "次",
            "出现买入或补仓信号，但现金不够、档位已用完或会突破保留现金而没买成的次数",
            no_money,
        ),
        "avg_cost_vs_mean": _item(
            "平均买入价比持有期间均价",
            _r(sum(cost_diffs) / len(cost_diffs)) if cost_diffs else None,
            "%",
            "每轮的平均买入价比这一轮持有期间的平均收盘价低（负数）或高（正数）多少，取各轮平均；"
            "负得越多说明分批买得越便宜",
        ),
    }
    return {"sells": [s.to_dict() for s in sells], "summary": summary, "rounds": costs}
