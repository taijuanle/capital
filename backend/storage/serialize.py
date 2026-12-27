"""把一次回测的结果整理成接口返回和存档用的 JSON（contracts/rest-api.md“回测”）。

金额和价格一律转成字符串；比例类转成浮点数。
"""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import Any

from backend.analysis.metrics import Metric
from backend.analysis.roundtrips import RoundTrip
from backend.engine.constants import BLOCK_REASON_TEXT, BlockReason
from backend.engine.objects import BlockedEvent, DailySnapshot, Fill, FundPlan, Order, TierUse


def money(x: Decimal | None) -> str | None:
    if x is None:
        return None
    return format(x.quantize(Decimal("0.01")), "f")


def price(x: Decimal | None) -> str | None:
    if x is None:
        return None
    s = format(x.normalize(), "f")
    return s if "." in s else s + ".00"


def equity_rows(snaps: list[DailySnapshot]) -> list[dict]:
    return [
        {
            "date": s.date.isoformat(),
            "equity": money(s.equity),
            "buy_hold_equity": money(s.buy_hold_equity),
            "position_pct": round(float(s.position_pct), 6),
            "cash": money(s.cash),
            "quantity": s.quantity,
            "close": price(s.close),
            "avg_cost": price(s.avg_cost.quantize(Decimal("0.0001"))) if s.avg_cost else None,
        }
        for s in snaps
    ]


def fill_rows(fills: list[Fill]) -> list[dict]:
    return [
        {
            "fill_id": f.fill_id,
            "order_id": f.order_id,
            "date": f.date.isoformat(),
            "side": f.side.value,
            "price": price(f.price),
            "quantity": f.quantity,
            "amount": money(f.amount),
            "fees": {k: money(v) for k, v in asdict(f.fees).items()}
            | {"total": money(f.fees.total)},
            "slippage_cost": money(f.slippage_cost),
            "cash_after": money(f.cash_after),
            "reason": f.reason,
            "tier": f.tier,
        }
        for f in fills
    ]


def blocked_rows(blocked: list[BlockedEvent]) -> list[dict]:
    return [
        {
            "date": b.date.isoformat(),
            "order_id": b.order_id,
            "reason": b.reason.value,
            "reason_text": BLOCK_REASON_TEXT.get(b.reason, b.reason.value),
            "detail": b.detail,
            "requested_quantity": b.requested_quantity,
            "actual_quantity": b.actual_quantity,
        }
        for b in blocked
    ]


def order_rows(orders: list[Order]) -> list[dict]:
    return [
        {
            "order_id": o.order_id,
            "created_on": o.created_on.isoformat(),
            "active_from": o.active_from.isoformat(),
            "side": o.side.value,
            "order_type": o.order_type.value,
            "quantity": {"kind": o.quantity_spec.kind.value, "value": str(o.quantity_spec.value)},
            "limit_price": price(o.limit_price),
            "stop_price": price(o.stop_price),
            "valid_days": o.valid_days,
            "status": o.status.value,
            "reason": o.reason,
            "tier": o.tier,
            "filled_quantity": o.filled_quantity,
        }
        for o in orders
    ]


def round_rows(rounds: list[RoundTrip]) -> list[dict]:
    return [
        {
            "round_id": r.round_id,
            "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat() if r.end_date else None,
            "fills": r.fill_ids,
            "avg_cost": price(r.avg_cost.quantize(Decimal("0.0001"))) if r.avg_cost else None,
            "buy_cost": money(r.buy_cost),
            "dividends": money(r.dividends),
            "pnl": money(r.pnl),
            "pnl_pct": round(r.pnl_pct, 6),
            "max_floating_loss_pct": round(r.max_floating_loss_pct, 6),
            "longest_underwater_days": r.longest_underwater_days,
        }
        for r in rounds
    ]


def markers(fills: list[Fill]) -> list[dict]:
    return [
        {
            "date": f.date.isoformat(),
            "side": f.side.value,
            "price": price(f.price),
            "quantity": f.quantity,
            "text": f.reason or ("买" if f.side.value == "BUY" else "卖"),
        }
        for f in fills
    ]


def metric_rows(groups: dict[str, list[Metric]]) -> dict[str, list[dict]]:
    def clean(v):
        if isinstance(v, float):
            return round(v, 8)
        return v

    return {k: [m.to_dict() | {"value": clean(m.value)} for m in ms] for k, ms in groups.items()}


def fund_plan_summary(
    p: FundPlan | None, rounds: list[list[TierUse]], blocked: list[BlockedEvent]
) -> dict | None:
    """资金计划与各轮每档实际投入；blocked 为资金计划拦下（或缩减）的次数。"""
    if p is None:
        return None
    return {
        "tiers": p.tiers,
        "tier_weights": [float(w) for w in p.tier_weights],
        "reserve_cash_pct": float(p.reserve_cash_pct),
        "base_on": p.base_on,
        "rounds": [
            [{"tier": u.tier, "date": u.date.isoformat(), "amount": money(u.amount)} for u in r]
            for r in rounds
        ],
        "blocked": {
            r.value: sum(1 for b in blocked if b.reason == r)
            for r in (BlockReason.FUND_PLAN_EXHAUSTED, BlockReason.RESERVE_CASH)
        },
    }


def build_result(
    *,
    start_effective,
    end,
    notes: list[str],
    snapshots: list[DailySnapshot],
    fills: list[Fill],
    blocked: list[BlockedEvent],
    orders: list[Order],
    rounds: list[RoundTrip],
    metrics: dict[str, list[Metric]],
    diagnostics: dict[str, Any] | None = None,
    fund_plan: FundPlan | None = None,
    tier_rounds: list[list[TierUse]] | None = None,
) -> dict:
    return {
        "summary": {
            "start_effective": start_effective.isoformat() if start_effective else None,
            "end": end.isoformat() if end else None,
            "notes": list(notes),
        },
        "metrics": metric_rows(metrics),
        "equity": equity_rows(snapshots),
        "fills": fill_rows(fills),
        "blocked": blocked_rows(blocked),
        "orders": order_rows(orders),
        "round_trips": round_rows(rounds),
        "diagnostics": diagnostics or {"sells": [], "summary": {}},
        "fund_plan": fund_plan_summary(fund_plan, tier_rounds or [], blocked),
        "markers": markers(fills),
    }
