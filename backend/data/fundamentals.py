"""美股财报：解析 SEC companyfacts，按公告日期算每日滚动市盈率（research.md R2、R4）。

- 只用 10-Q、10-K 及其更正申报里的季度和全年摊薄每股收益；半年、九个月累计期间丢弃。
- 第 d 天只用 `filed < d` 的申报，同一期间取其中最晚的一版。
- 第四季度 = 全年 − 同财年前三季。
- 每股收益按公告当时的股本口径；公告之后、d 及以前的拆股，在第 d 天除掉。
- 最近四季首尾跨度 350–380 天，且最近一季的期末离 d 不超过 200 天，否则当天无值。
- 四季合计不大于 0 时市盈率无值（与 A 股一致）。
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

# 摊薄每股收益。基本与摊薄相同时，有的公司只申报后一项（特斯拉、礼来早年的季报）；
# 同一份申报里两项都有时用前一项
EPS_CONCEPTS = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted")
EPS_UNIT = "USD/shares"
QUARTER_DAYS = (80, 100)
YEAR_DAYS = (350, 380)
TTM_SPAN_DAYS = (350, 380)
MAX_AGE_DAYS = 200  # 季报最晚在期末后约 40 天公告，年报约 75 天；再加一个季度仍没有新财报就不再沿用
FIRST_QUARTER_SLACK = 7  # 52/53 周财年的季度起止日与财年起始日可能差几天

FUNDAMENTAL_COLUMNS = [
    "period_start",
    "period_end",
    "period_kind",
    "eps_diluted",
    "filed",
    "form",
    "accn",
    "concept",
    "source",
    "downloaded_at",
]
US_VALUATION_COLUMNS = [
    "date",
    "pe_ttm",
    "pb_mrq",
    "eps_ttm",
    "eps_period_end",
    "eps_filed",
    "source",
    "downloaded_at",
]


class FundamentalsError(ValueError):
    pass


def _kind(days: int) -> str | None:
    if QUARTER_DAYS[0] <= days <= QUARTER_DAYS[1]:
        return "Q"
    if YEAR_DAYS[0] <= days <= YEAR_DAYS[1]:
        return "FY"
    return None


def parse_companyfacts(facts: dict, downloaded_at: date) -> pd.DataFrame:
    """companyfacts JSON → 每行一个申报值（data-model.md“美股财报”）。"""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    concepts = [c for c in EPS_CONCEPTS if EPS_UNIT in (gaap.get(c) or {}).get("units", {})]
    if not concepts:
        raise FundamentalsError("SEC 数据里没有美元计的摊薄每股收益（us-gaap 准则）")
    out = []
    for concept in concepts:
        for r in gaap[concept]["units"][EPS_UNIT]:
            if "start" not in r or not str(r.get("form", "")).startswith("10-"):
                continue
            start, end = date.fromisoformat(r["start"]), date.fromisoformat(r["end"])
            kind = _kind((end - start).days)
            if kind is None:
                continue
            out.append(
                {
                    "period_start": start,
                    "period_end": end,
                    "period_kind": kind,
                    "eps_diluted": float(r["val"]),
                    "filed": date.fromisoformat(r["filed"]),
                    "form": r["form"],
                    "accn": r["accn"],
                    "concept": concept,
                    "source": "sec",
                    "downloaded_at": downloaded_at,
                }
            )
    if not out:
        raise FundamentalsError("SEC 数据里没有季度或全年的摊薄每股收益")
    df = pd.DataFrame(out, columns=FUNDAMENTAL_COLUMNS)
    df = df.drop_duplicates(subset=["period_start", "period_end", "filed", "accn"], keep="first")
    return df.sort_values(["filed", "accn", "period_end"]).reset_index(drop=True)


@dataclass(frozen=True)
class _Part:
    value: float
    filed: date
    sign: int = 1


@dataclass(frozen=True)
class _Quarter:
    start: date
    end: date
    parts: tuple[_Part, ...]

    @property
    def filed(self) -> date:
        return max(p.filed for p in self.parts)


def _latest(known: pd.DataFrame) -> pd.DataFrame:
    """每个期间取最晚公告的一版。known 已按 filed、accn 排好序。"""
    return known.drop_duplicates(subset=["period_kind", "period_end"], keep="last")


def quarters_known(known: pd.DataFrame) -> list[_Quarter]:
    """已公告的季度（含由年报推出的第四季度），按期末排序。值还没有按拆股换算。"""
    latest = _latest(known)
    quarters: dict[date, _Quarter] = {}
    for r in latest[latest["period_kind"] == "Q"].itertuples(index=False):
        quarters[r.period_end] = _Quarter(
            r.period_start, r.period_end, (_Part(r.eps_diluted, r.filed),)
        )
    for fy in latest[latest["period_kind"] == "FY"].itertuples(index=False):
        if fy.period_end in quarters:
            continue
        inside = sorted(
            (q for q in quarters.values() if fy.period_start < q.end < fy.period_end),
            key=lambda q: q.end,
        )
        if len(inside) != 3:
            continue
        if abs((inside[0].start - fy.period_start).days) > FIRST_QUARTER_SLACK:
            continue
        parts = [_Part(fy.eps_diluted, fy.filed)]
        parts += [_Part(p.value, p.filed, -1) for q in inside for p in q.parts]
        start = inside[-1].end + timedelta(days=1)
        quarters[fy.period_end] = _Quarter(start, fy.period_end, tuple(parts))
    return sorted(quarters.values(), key=lambda q: q.end)


def _splits(actions: pd.DataFrame) -> list[tuple[date, float]]:
    if actions is None or actions.empty or "share_ratio" not in actions:
        return []
    a = actions[actions["share_ratio"].astype(float) != 1.0]
    return sorted((d, float(r)) for d, r in zip(a["ex_date"], a["share_ratio"], strict=True))


def _factor(splits: list[tuple[date, float]], filed: date, day: date) -> float:
    f = 1.0
    for ex, ratio in splits:
        if filed < ex <= day:
            f *= ratio
    return f


def ttm_at(
    quarters: list[_Quarter], splits: list[tuple[date, float]], day: date
) -> tuple[float, date, date] | None:
    """(四季每股收益之和, 最后一季期末, 用到的最晚公告日)；不满足条件时为 None。"""
    if len(quarters) < 4:
        return None
    last4 = quarters[-4:]
    span = (last4[-1].end - last4[0].start).days
    if not TTM_SPAN_DAYS[0] <= span <= TTM_SPAN_DAYS[1]:
        return None
    if (day - last4[-1].end).days > MAX_AGE_DAYS:
        return None
    eps = sum(p.sign * p.value / _factor(splits, p.filed, day) for q in last4 for p in q.parts)
    return eps, last4[-1].end, max(q.filed for q in last4)


def daily_valuation(
    bars: pd.DataFrame, actions: pd.DataFrame, filings: pd.DataFrame
) -> pd.DataFrame:
    """每个交易日的 eps_ttm、pe_ttm 和所用财报（data-model.md“估值记录”美股一列）。"""
    days = list(bars["date"])
    closes = bars["close"].to_numpy(dtype=float)
    splits = _splits(actions)
    if filings is None or filings.empty:
        f = pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    else:
        f = filings.sort_values(["filed", "accn"], kind="stable").reset_index(drop=True)
    filed = list(f["filed"])
    eps = np.full(len(days), np.nan)
    pe = np.full(len(days), np.nan)
    period_end: list[date | None] = [None] * len(days)
    eps_filed: list[date | None] = [None] * len(days)
    cached_n, quarters = -1, []
    for i, day in enumerate(days):
        n = bisect.bisect_left(filed, day)  # filed < day
        if n != cached_n:
            quarters = quarters_known(f.iloc[:n]) if n else []
            cached_n = n
        got = ttm_at(quarters, splits, day)
        if got is None:
            continue
        value, period_end[i], eps_filed[i] = got
        eps[i] = round(value, 6)
        if value > 0:
            pe[i] = round(closes[i] / value, 6)
    downloaded = max(f["downloaded_at"]) if len(f) else None
    return pd.DataFrame(
        {
            "date": days,
            "pe_ttm": pe,
            "pb_mrq": np.nan,
            "eps_ttm": eps,
            "eps_period_end": period_end,
            "eps_filed": eps_filed,
            "source": "sec",
            "downloaded_at": downloaded,
        }
    )[US_VALUATION_COLUMNS]
