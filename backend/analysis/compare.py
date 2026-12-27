"""对比（产品方案第 3.2、8 节）：多策略、多股票、卖出规则、资金分档对比的变体定义和对比表的一行。

这里只改写策略定义原文、整理结果，不跑引擎；跑引擎在 api/compare_service.py。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from backend.config import StockConfig, UniverseConfig

MAX_STRATEGIES = 10
ALL_MARKET = {"ALL_CN": "CN", "ALL_US": "US"}

BIAS_WARNING = (
    "股票池里都是现在回头看已经很成功的大公司（事后挑选的龙头），"
    "在它们身上跑出来的结果普遍偏乐观。对比时更该看几种做法之间的相对差别，而不是绝对收益。"
)


def _profit_exit(pct: float) -> list[dict]:
    return [
        {
            "when": {"indicator": "profit_pct", "op": ">=", "value": pct},
            "sell": {"kind": "POSITION_PERCENT", "value": 1.0},
        }
    ]


@dataclass(frozen=True)
class ExitVariant:
    id: str
    label: str
    patch: dict | None  # None 表示沿用原策略的卖出
    markets: str = "ALL"


_SCALE_OUT = [
    {
        "when": {"indicator": "profit_pct", "op": ">=", "value": v},
        "sell": {"kind": "POSITION_PERCENT", "value": s},
    }
    for v, s in ((0.30, 0.3333), (0.60, 0.5), (1.00, 1.0))
]

EXIT_VARIANTS: dict[str, ExitVariant] = {
    v.id: v
    for v in (
        ExitVariant("own", "原策略的卖出", None),
        ExitVariant("fixed_10", "涨 10% 全部卖出", {"exit": _profit_exit(0.10)}),
        ExitVariant("fixed_30", "涨 30% 全部卖出", {"exit": _profit_exit(0.30)}),
        ExitVariant("scale_out", "分批卖：盈利 30%、60%、100% 各卖三分之一", {"exit": _SCALE_OUT}),
        ExitVariant(
            "trailing",
            "回落止盈：盈利超过 30% 后，从最高盈利回落 15 个百分点卖出",
            {"trailing_take_profit": {"activate_profit": 0.30, "drawdown_from_peak": 0.15}},
        ),
        ExitVariant(
            "valuation_high",
            "估值回到高位再卖：市盈率到近 5 年 80% 分位以上",
            {
                "exit": [
                    {
                        "when": {
                            "indicator": "pe_percentile",
                            "params": {"years": 5},
                            "op": ">=",
                            "value": 0.80,
                        },
                        "sell": {"kind": "POSITION_PERCENT", "value": 1.0},
                    }
                ]
            },
            markets="CN",
        ),
        ExitVariant("hold", "一直不卖，拿到结束", {}),
    )
}
DEFAULT_EXITS = ("own", "fixed_10", "fixed_30", "scale_out", "trailing", "valuation_high", "hold")

_SELL_KEYS = ("exit", "trailing_take_profit", "stop_loss", "keep_base_position")


def without_sells(raw: dict) -> dict:
    """去掉全部卖出规则：用来跑出固定的买入。"""
    out = copy.deepcopy(raw)
    for k in _SELL_KEYS:
        out.pop(k, None)
    return out


def exit_variant_raw(raw: dict, v: ExitVariant, market: str) -> dict:
    """买入规则不变，卖出换成变体的规则。"""
    out = copy.deepcopy(raw)
    if v.patch is None:
        return out
    for k in _SELL_KEYS:
        out.pop(k, None)
    out.update(copy.deepcopy(v.patch))
    if v.markets == "CN":
        out["market_scope"] = market
    return out


def tier_variant_raw(raw: dict, tiers: int, reserve: float) -> dict:
    """资金分成 tiers 档，每档等额；保留现金比例不变。"""
    out = copy.deepcopy(raw)
    w = float((Decimal(1) - Decimal(repr(reserve))) / tiers)
    w = int(w * 10000) / 10000  # 向下取到万分之一，保证各档之和不超过 1
    out["fund_plan"] = dict(out["fund_plan"]) | {"tiers": tiers, "tier_weights": [w] * tiers}
    return out


def tier_label(n: int) -> str:
    return "一次买满" if n == 1 else f"分 {n} 档买入"


def compare_row(run_id: str, label: str, result: dict, extra: dict | None = None) -> dict:
    metrics = result["metrics"]["strategy"]
    by_key = {m["key"]: m["value"] for m in metrics}
    buys = [f for f in result["fills"] if f["side"] == "BUY"]
    qty = sum(f["quantity"] for f in buys)
    cost = sum(Decimal(f["amount"]) + Decimal(f["fees"]["total"]) for f in buys)
    return {
        "run_id": run_id,
        "label": label,
        "metrics": metrics,
        "vs_buy_hold": by_key.get("vs_buy_hold"),
        "notes": result["summary"]["notes"],
        "buy_count": len(buys),
        "sell_count": sum(1 for f in result["fills"] if f["side"] == "SELL"),
        "avg_buy_price": format((cost / qty).quantize(Decimal("0.01")), "f") if qty else None,
        "diagnostics": {k: v["value"] for k, v in result["diagnostics"]["summary"].items()},
    } | (extra or {})


def resolve_symbols(spec: list[str] | str, universe: UniverseConfig) -> list[StockConfig]:
    """ "ALL_CN"、"ALL_US" 取股票池里该市场的全部股票（不含基准），按股票池顺序；
    给出列表时按给出的顺序，未知代码抛 KeyError。"""
    if isinstance(spec, str):
        market = ALL_MARKET[spec]
        return [s for s in universe.stocks if s.market == market]
    return [universe.get(s) for s in dict.fromkeys(spec)]


def stock_row(
    run_id: str, stock: StockConfig, result: dict, requested_start: date, first_date: date
) -> dict:
    """多股票对比的一行。上市晚于起始日的，从首个有数据的交易日开始，并标注 late_start。"""
    return compare_row(
        run_id,
        stock.name,
        result,
        {
            "symbol": stock.symbol,
            "market": stock.market,
            "start_effective": result["summary"]["start_effective"],
            "late_start": requested_start < first_date,
        },
    )
