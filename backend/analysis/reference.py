"""历史参考（产品方案第 9 节，contracts/rest-api.md“历史参考”）：亏损卖出前给出的过去统计。

只用调用方传进来的、今天以前的后复权收盘价：这只股票过去从一年内高点跌到同等幅度后，
120、250 个交易日后通常怎样。调用方负责截断数据，这里不知道今天以后的任何东西。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import median

import pandas as pd

LOOKBACK = 250
HORIZONS = (120, 250)
MIN_LEVEL = 0.05


@dataclass(frozen=True)
class Episode:
    index: int
    drawdown: float
    after: dict[int, float | None]
    ongoing: bool = False


def drawdowns(close: list[float], lookback: int = LOOKBACK) -> list[float]:
    """每天收盘价相对此前 lookback 个交易日（含当天）最高收盘价的回撤，0 到 1。"""
    c = pd.Series(close, dtype=float)
    high = c.rolling(lookback, min_periods=1).max()
    return (1 - c / high).fillna(0.0).tolist()


def episodes(close: list[float], level: float) -> list[Episode]:
    """回撤第一次达到 level 的日子算一次；回撤收窄到 level 的一半以下后，才开始数下一次。

    最后一次如果到数据末尾还没收窄，就是眼下这一轮下跌本身，由调用方决定是否计入。
    """
    dd = drawdowns(close)
    out, armed = [], True
    for i, d in enumerate(dd):
        if armed and d >= level:
            after = {
                h: (close[i + h] / close[i] - 1) if i + h < len(close) else None for h in HORIZONS
            }
            out.append(Episode(i, d, after))
            armed = False
        elif not armed and d < level / 2:
            armed = True
    if out and not armed:
        out[-1] = Episode(out[-1].index, out[-1].drawdown, out[-1].after, ongoing=True)
    return out


def _stats(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "median": None, "best": None, "worst": None, "up_share": None}
    return {
        "count": len(values),
        "median": round(median(values), 6),
        "best": round(max(values), 6),
        "worst": round(min(values), 6),
        "up_share": round(sum(1 for v in values if v > 0) / len(values), 6),
    }


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _explain(level: float, n: int, s120: dict, s250: dict) -> str:
    head = f"过去这只股票从一年内高点跌到 {_pct(level)} 以上，一共 {n} 次。"
    if n == 0:
        return head + "没有可参考的同等下跌，这次的跌幅在它的历史上很少见。"
    parts = []
    for days, s in ((120, s120), (250, s250)):
        if s["count"]:
            parts.append(
                f"之后 {days} 个交易日：{s['count']} 次中有 {_pct(s['up_share'])} 是涨的，"
                f"中位数 {_pct(s['median'])}，最好 {_pct(s['best'])}，最差 {_pct(s['worst'])}"
            )
    if not parts:
        return head + "这些下跌离现在太近，还看不到半年以后的结果。"
    return head + "；".join(parts) + "。过去不代表将来，只作为卖出前的参照。"


def reference(dates: list[date], close: list[float], current_drawdown: float, today: date) -> dict:
    """dates、close 只含 today 以前的交易日（后复权收盘价）。current_drawdown 是今天的回撤。"""
    if dates and dates[-1] >= today:
        raise ValueError("历史参考只能用今天以前的数据")
    level = max(current_drawdown, MIN_LEVEL)
    eps = [e for e in episodes(close, level) if not e.ongoing]  # 眼下这一轮不算“过去”
    s = {h: _stats([e.after[h] for e in eps if e.after[h] is not None]) for h in HORIZONS}
    return {
        "current_drawdown": round(current_drawdown, 6),
        "level": round(level, 6),
        "lookback_days": LOOKBACK,
        "similar_drawdowns": len(eps),
        "after_120d": s[120],
        "after_250d": s[250],
        "episodes": [
            {
                "date": dates[e.index],
                "drawdown": round(e.drawdown, 6),
                "after_120d": None if e.after[120] is None else round(e.after[120], 6),
                "after_250d": None if e.after[250] is None else round(e.after[250], 6),
            }
            for e in eps
        ],
        "data_until": dates[-1] if dates else None,
        "explanation": _explain(level, len(eps), s[120], s[250]),
    }
