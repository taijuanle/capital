"""参数稳健性（spec.md US1）：展开参数网格，汇总每个组合的结果。

这里只处理参数和结果数据，不跑引擎；跑引擎在 api/robustness_service.py。
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from backend.analysis.diagnostics import NO_MONEY
from backend.analysis.metrics import drawdown, total_return
from backend.analysis.roundtrips import build_round_trips
from backend.engine.constants import Side
from backend.engine.objects import (
    ActionEvent,
    BlockedEvent,
    DailySnapshot,
    Fill,
    Order,
)

MAX_COMBOS = 200
MAX_AXES = 2
NUMERIC_TYPES = ("int", "float", "percent")
BEST_WARNING = "最好的那组是看完全部结果后挑出来的，不能直接当作以后也会最好。"


class AxisError(ValueError):
    pass


class TooManyCombos(ValueError):
    def __init__(self, count: int, limit: int = MAX_COMBOS):
        self.count, self.limit = count, limit
        super().__init__(f"一共 {count} 个组合，超过上限 {limit} 个；请加大步长或缩小范围")


@dataclass(frozen=True)
class Axis:
    param: str
    label: str
    type: str
    values: list

    def to_dict(self) -> dict:
        return {
            "param": self.param,
            "label": self.label,
            "type": self.type,
            "values": list(self.values),
        }


def _dec(x) -> Decimal:
    return Decimal(str(x))


def _axis(a: dict, specs: dict, current: dict) -> tuple[Axis, int]:
    name = a.get("param")
    if name not in specs:
        raise AxisError(f"策略没有参数 {name}")
    spec = specs[name]
    label = spec.get("label", name)
    if spec.get("type") not in NUMERIC_TYPES:
        raise AxisError(f"参数“{label}”不是数值，不能做网格")
    try:
        lo, hi, step = _dec(a["from"]), _dec(a["to"]), _dec(a["step"])
    except (KeyError, ArithmeticError):
        raise AxisError(f"参数“{label}”的起点、终点、步长要填数字") from None
    if step <= 0:
        raise AxisError(f"参数“{label}”的步长要大于 0")
    if lo > hi:
        raise AxisError(f"参数“{label}”的起点大于终点")
    pmin, pmax = spec.get("min"), spec.get("max")
    if pmin is not None and lo < _dec(pmin) or pmax is not None and hi > _dec(pmax):
        raise AxisError(f"参数“{label}”的范围是 {pmin} 到 {pmax}")
    if spec["type"] == "int" and step < 1:
        step = Decimal(1)
    n = int((hi - lo) / step) + 1
    if n > MAX_COMBOS * 10:
        return Axis(name, label, spec["type"], []), n
    raw = [lo + step * i for i in range(n)]
    if name in current:
        raw.append(_dec(current[name]))
    if spec["type"] == "int":
        values = sorted({int(v.to_integral_value()) for v in raw})
    else:
        values = sorted({float(v) for v in raw})
    return Axis(name, label, spec["type"], values), len(values)


def expand_axes(axes_in: list[dict], specs: dict, current: dict) -> list[Axis]:
    """axes_in 为 [{param, from, to, step}]；当前参数值并入取值列表。"""
    if not 1 <= len(axes_in) <= MAX_AXES:
        raise AxisError(f"要选 1 到 {MAX_AXES} 个参数")
    names = [a.get("param") for a in axes_in]
    if len(set(names)) != len(names):
        raise AxisError("同一个参数重复选了两次")
    out, count = [], 1
    for a in axes_in:
        axis, n = _axis(a, specs, current)
        out.append(axis)
        count *= n
    if count > MAX_COMBOS:
        raise TooManyCombos(count)
    return out


def combos(axes: list[Axis]) -> list[dict]:
    return [
        dict(zip([a.param for a in axes], vs, strict=True))
        for vs in itertools.product(*[a.values for a in axes])
    ]


def run_stats(
    snapshots: list[DailySnapshot],
    fills: list[Fill],
    blocked: list[BlockedEvent],
    orders: list[Order],
    actions: list[ActionEvent],
    initial_cash: Decimal,
) -> dict:
    """网格每格要显示的几项，算法与回测结果页相同（资金曲线以初始资金开头）。"""
    if not snapshots:
        return {"total_return": None, "vs_buy_hold": None, "max_drawdown": None,
                "round_trips": 0, "no_money": 0, "fills": 0}  # fmt: skip
    eq = np.array([float(initial_cash)] + [float(s.equity) for s in snapshots])
    dates = [snapshots[0].date] + [s.date for s in snapshots]
    tr = total_return(eq)
    vs = None
    if snapshots[0].buy_hold_equity is not None:
        bh = np.array([float(initial_cash)] + [float(s.buy_hold_equity) for s in snapshots])
        vs = tr - total_return(bh)
    rounds = build_round_trips(fills, snapshots, actions)
    buy_ids = {o.order_id for o in orders if o.side == Side.BUY}
    no_money = {b.date for b in blocked if b.order_id in buy_ids and b.reason in NO_MONEY}
    # 与运行记录里的指标保留同样的位数，当前参数那一格才能和回测结果页逐位一致
    return {
        "total_return": round(tr, 8),
        "vs_buy_hold": round(vs, 8) if vs is not None else None,
        "max_drawdown": round(drawdown(eq, dates).max_dd, 8),
        "round_trips": sum(1 for r in rounds if r.closed),
        "no_money": len(no_money),
        "fills": len(fills),
    }


def _valid(rows: list[dict], key: str = "vs_buy_hold") -> list[dict]:
    return [r for r in rows if r.get(key) is not None]


def _brief(r: dict) -> dict:
    return {
        "params": r["params"],
        "total_return": r["total_return"],
        "vs_buy_hold": r["vs_buy_hold"],
    }


def summarize(rows: list[dict]) -> dict:
    ok = _valid(rows)
    if not ok:
        empty = ("beat_ratio", "best", "vs_buy_hold_median", "vs_buy_hold_q1", "vs_buy_hold_q3")
        return {"count": 0, "beat_count": 0} | dict.fromkeys(empty)
    vs = np.array([r["vs_buy_hold"] for r in ok])
    beat = int((vs > 0).sum())
    best = max(ok, key=lambda r: r["vs_buy_hold"])
    return {
        "count": len(ok),
        "beat_count": beat,
        "beat_ratio": beat / len(ok),
        "vs_buy_hold_median": float(np.median(vs)),
        "vs_buy_hold_q1": float(np.percentile(vs, 25)),
        "vs_buy_hold_q3": float(np.percentile(vs, 75)),
        "best": _brief(best),
    }


def neighbors(rows: list[dict], axes, current: dict) -> list[dict]:
    """当前参数所在格和它在每个参数上大一档、小一档的格。"""
    by_key = {tuple(r["params"][a.param] for a in axes): r for r in rows}
    here = [a.values.index(current[a.param]) for a in axes]
    out = []

    def add(idx: list[int], where: str) -> None:
        key = tuple(a.values[i] for a, i in zip(axes, idx, strict=True))
        if key in by_key:
            out.append(_brief(by_key[key]) | {"where": where})

    add(here, "当前")
    for k, a in enumerate(axes):
        for d, word in ((-1, "小一档"), (1, "大一档")):
            idx = list(here)
            idx[k] += d
            if 0 <= idx[k] < len(a.values):
                add(idx, f"{a.label} {word}")
    return out


def halves(rows: list[dict], split_date: date) -> dict:
    """只用前半段挑相对买入持有最好的一组，看它在后半段排第几（1 为最好）。"""
    out = {"split_date": split_date.isoformat(), "first_best": None, "second_count": 0}
    ok = [
        r
        for r in rows
        if r.get("first_half", {}).get("vs_buy_hold") is not None
        and r.get("second_half", {}).get("vs_buy_hold") is not None
    ]
    if not ok:
        return out | {"note": "没有哪组参数在前后两段都算出了相对买入持有，无法比较"}
    if not any(r["first_half"]["fills"] for r in ok):
        return out | {"note": "前半段所有参数组合都没有成交，挑不出前半段最好的一组"}
    best = max(ok, key=lambda r: r["first_half"]["vs_buy_hold"])
    mine = best["second_half"]["vs_buy_hold"]
    rank = 1 + sum(1 for r in ok if r["second_half"]["vs_buy_hold"] > mine)
    return out | {
        "first_best": best["params"],
        "first_best_first": best["first_half"],
        "first_best_second": best["second_half"],
        "second_rank": rank,
        "second_count": len(ok),
    }


def yearly(snapshots: list[DailySnapshot], initial_cash: Decimal) -> dict:
    """每个自然年的收益：从上一年最后一天（第一年从初始资金）到这一年最后一天。"""
    rows = []
    prev_eq = prev_bh = initial_cash
    for i, (year, group) in enumerate(itertools.groupby(snapshots, key=lambda s: s.date.year)):
        days = list(group)
        last = days[-1]
        strat = float(last.equity / prev_eq - 1)
        bh = None
        if last.buy_hold_equity is not None:
            bh = float(last.buy_hold_equity / prev_bh - 1)
            prev_bh = last.buy_hold_equity
        prev_eq = last.equity
        partial = (i == 0 and days[0].date > date(year, 1, 7)) or (
            last is snapshots[-1] and last.date < date(year, 12, 24)
        )
        rows.append(
            {
                "year": year,
                "days": len(days),
                "partial": partial,
                "strategy_return": strat,
                "buy_hold_return": bh,
                "diff": strat - bh if bh is not None else None,
            }
        )
    beat = sum(1 for r in rows if r["diff"] is not None and r["diff"] > 0)
    return {"rows": rows, "beat_years": beat, "years": len(rows)}
