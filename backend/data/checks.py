# 来源：Qlib（https://github.com/microsoft/qlib）scripts/check_data_health.py，
#      提交 8a16503，MIT License。
# 改动：DataHealthChecker 的 check_missing_data、check_large_step_changes、check_required_columns
#      改写为逐只股票、逐日输出的检查（data-model.md DataCheckResult）：
#      - 缺失数据 → 价格为空记为 OHLC_ORDER；另加按交易日历找缺失交易日（MISSING_DAY）；
#      - 大幅跳变 → 用后复权收盘价算涨跌幅，A 股阈值按板块涨跌停幅度，指数和美股沿用 Qlib 的 0.5；
#        成交量跳变不检查（放量是常态）；
#      - 新增 OHLC 大小关系、重复日期、与校验源的收盘价差异；
#      - 不读 Qlib 格式，不打印，结果交给调用方写入 DuckDB 表 data_checks。

"""数据检查（产品方案第 4 节，data-model.md DataCheckResult）。只报告，不修改数据。

连续多天的同类问题合并成一条：date 为第一天，detail 里有最后一天和天数。
人工解释写在 config/data_check_notes.yaml，按股票、检查项和日期匹配。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from backend.config import DEFAULT_CONFIG_DIR, LimitRule

NOTES_PATH = DEFAULT_CONFIG_DIR / "data_check_notes.yaml"

ERROR, WARN, INFO = "ERROR", "WARN", "INFO"
JUMP_TOLERANCE = 0.005  # 涨跌停价按分取整，留一点余量
JUMP_DEFAULT = 0.5  # 指数、美股：Qlib large_step_threshold_price
NEW_LISTING_DAYS = 5  # A 股新股上市前 5 个交易日不设涨跌幅限制
SOURCE_TOL = 0.005  # 两个来源收盘价差超过 0.5% 记一条


@dataclass
class CheckResult:
    symbol: str
    check: str
    date: date
    severity: str
    detail: dict = field(default_factory=dict)
    explanation: str | None = None

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "check": self.check,
            "date": self.date.isoformat(),
            "severity": self.severity,
            "detail": self.detail,
            "explanation": self.explanation,
        }


def _ranges(days: list[date], sessions: list[date]) -> list[tuple[date, date, int]]:
    """把日期按交易日是否相邻合并成区间：[(起, 止, 天数)]。"""
    if not days:
        return []
    pos = {d: i for i, d in enumerate(sessions)}
    days = sorted(days)
    out, start, prev, n = [], days[0], days[0], 1
    for d in days[1:]:
        if d in pos and prev in pos and pos[d] == pos[prev] + 1:
            prev, n = d, n + 1
            continue
        out.append((start, prev, n))
        start, prev, n = d, d, 1
    out.append((start, prev, n))
    return out


def check_duplicates(symbol: str, bars: pd.DataFrame) -> list[CheckResult]:
    dup = bars.loc[bars["date"].duplicated(), "date"]
    return [CheckResult(symbol, "DUPLICATE", d, ERROR, {"note": "同一天有两条日线"}) for d in dup]


def check_ohlc(symbol: str, bars: pd.DataFrame) -> list[CheckResult]:
    t = bars[bars["trade_status"] == "TRADING"]
    out = []
    empty = t[["open", "high", "low", "close"]].isna().any(axis=1)
    for d in t.loc[empty, "date"]:
        out.append(CheckResult(symbol, "OHLC_ORDER", d, ERROR, {"note": "价格为空"}))
    if "preclose" in t:
        # 第一天没有前收盘价是正常的；其他日子缺了，复权因子只能按当天没有除权除息算
        no_pre = t["preclose"].isna() & (t["date"] > bars["date"].min())
        note = "前收盘价为空，这一天按没有除权除息处理"
        for d in t.loc[no_pre, "date"]:
            out.append(CheckResult(symbol, "OHLC_ORDER", d, WARN, {"note": note}))
    t = t[~empty]
    lo, hi = t[["open", "close"]].min(axis=1), t[["open", "close"]].max(axis=1)
    bad = t[(t["low"] > lo + 1e-9) | (t["high"] < hi - 1e-9) | (t["low"] > t["high"])]
    for r in bad.itertuples(index=False):
        detail = {"open": r.open, "high": r.high, "low": r.low, "close": r.close}
        out.append(CheckResult(symbol, "OHLC_ORDER", r.date, ERROR, detail))
    return out


def check_missing_days(symbol: str, bars: pd.DataFrame, sessions: list[date]) -> list[CheckResult]:
    """交易日历上有、数据里没有的交易日（只看数据首尾之间）。停牌日数据源会给一条停牌记录，不算缺失。"""
    if bars.empty:
        return []
    first, last = bars["date"].min(), bars["date"].max()
    have = set(bars["date"])
    inside = [d for d in sessions if first <= d <= last]
    missing = [d for d in inside if d not in have]
    return [
        CheckResult(symbol, "MISSING_DAY", a, WARN, {"to": b.isoformat(), "days": n})
        for a, b, n in _ranges(missing, inside)
    ]


def jump_limit(rules: Sequence[LimitRule], board: str, st: bool, day: date) -> float:
    """当天适用的涨跌幅（config/markets.yaml limit_pct，取已生效的最后一段）加取整余量。

    没有涨跌幅规定的（指数、美股）用 Qlib 的 0.5。
    """
    valid = [r for r in rules if r.board == board and r.st == st and r.from_ <= day]
    if not valid:
        return JUMP_DEFAULT
    return float(max(valid, key=lambda r: r.from_).pct) + JUMP_TOLERANCE


def check_jumps(
    symbol: str, bars: pd.DataFrame, board: str, rules: Sequence[LimitRule] = ()
) -> list[CheckResult]:
    """后复权收盘价的单日涨跌幅超过当天可能的最大幅度。除权除息已由复权因子抵消。"""
    adj = (bars["close"] * bars["adj_factor_back"]).to_numpy(dtype=float)
    ret = np.full(len(adj), np.nan)
    ret[1:] = adj[1:] / adj[:-1] - 1
    st = bars["is_st"].fillna(False).astype(bool).to_numpy() if "is_st" in bars else None
    has_limit = any(r.board == board for r in rules)
    skip = NEW_LISTING_DAYS if has_limit else 1
    out = []
    for i in range(skip, len(adj)):
        d = bars["date"].iat[i]
        lim = jump_limit(rules, board, bool(st is not None and st[i]), d)
        if np.isfinite(ret[i]) and abs(ret[i]) > lim:
            detail = {"change": round(float(ret[i]), 6), "limit": round(lim, 4)}
            out.append(CheckResult(symbol, "ABNORMAL_JUMP", d, WARN, detail))
    return out


OHLC = ["open", "high", "low", "close"]
SHIFTED = "SHIFTED"  # 校验源这一天的日线等于主数据源前一天或后一天的日线
REPEATED = "REPEATED"  # 校验源这一天的日线与它自己相邻一天完全相同
REASON_TEXT = {
    SHIFTED: "校验源把相邻一天的行情记到了这一天，主数据源前后几天的开盘、收盘能接上",
    REPEATED: "校验源这一天重复了相邻一天的整条行情，主数据源每天各不相同",
}


def _same(a: np.ndarray, b: np.ndarray) -> bool:
    return bool(
        np.all(np.isfinite(a))
        and np.all(np.isfinite(b))
        and np.all(np.abs(a / b - 1) <= SOURCE_TOL)
    )


def _verify_error(i: int, j: int, p: np.ndarray, v: np.ndarray, v_dates: list[date]) -> str | None:
    """i 是主数据源的行号，j 是校验源的行号（同一天）。能证明是校验源出错时返回原因。"""
    for k in (j - 1, j + 1):
        if 0 <= k < len(v) and np.array_equal(v[j], v[k]) and v_dates[k] != v_dates[j]:
            return REPEATED
    for k in (i - 1, i + 1):
        if 0 <= k < len(p) and _same(v[j], p[k]):
            return SHIFTED
    return None


def check_source_diff(
    symbol: str, bars: pd.DataFrame, verify: pd.DataFrame | None, source: str
) -> list[CheckResult]:
    """与校验源逐日比收盘价（都是不复权价），差超过 0.5% 的连续日子合并成一条。

    能证明是校验源出错（日期错位、重复相邻一天）的记为 INFO 并写明原因，其余为 WARN。
    """
    if verify is None or verify.empty:
        return []
    v = verify[["date", *[c for c in OHLC if c in verify]]].copy()
    v["date"] = pd.to_datetime(v["date"]).dt.date
    for c in OHLC:
        v[c] = pd.to_numeric(v[c], errors="coerce") if c in v else np.nan
    v = v.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    p = bars.reset_index(drop=True)
    p_pos = {d: i for i, d in enumerate(p["date"])}
    v_pos = {d: j for j, d in enumerate(v["date"])}
    p_arr, v_arr = p[OHLC].to_numpy(dtype=float), v[OHLC].to_numpy(dtype=float)
    v_dates = list(v["date"])

    m = p[["date", "close", "high", "low"]].merge(
        v[["date", "close"]], on="date", suffixes=("", "_v")
    )
    m = m[(m["close"] > 0) & (m["close_v"] > 0)]
    m["diff"] = (m["close"] / m["close_v"] - 1).abs()
    bad = m[m["diff"] > SOURCE_TOL].copy()
    bad["reason"] = [_verify_error(p_pos[d], v_pos[d], p_arr, v_arr, v_dates) for d in bad["date"]]
    sessions = list(m["date"])
    out = []
    for reason in (None, SHIFTED, REPEATED):
        group = bad[bad["reason"].isna()] if reason is None else bad[bad["reason"] == reason]
        by_day = group.set_index("date")
        for a, b, n in _ranges(list(group["date"]), sessions):
            part = by_day.loc[a:b]
            worst = part["diff"].idxmax()
            inside = (part["close_v"] >= part["low"] - 0.005) & (
                part["close_v"] <= part["high"] + 0.005
            )
            detail = {
                "to": b.isoformat(),
                "days": n,
                "source": source,
                "max_diff": round(float(part["diff"].max()), 6),
                "at": worst.isoformat(),
                "close": float(by_day.at[worst, "close"]),
                "close_verify": float(by_day.at[worst, "close_v"]),
                "ratio": round(float((part["close"] / part["close_v"]).median()), 4),
                "verify_in_range": round(float(inside.mean()), 2),
            }
            if reason:
                detail["reason"] = reason
                r = CheckResult(symbol, "SOURCE_DIFF", a, INFO, detail, REASON_TEXT[reason])
            else:
                r = CheckResult(symbol, "SOURCE_DIFF", a, WARN, detail)
            out.append(r)
    return out


PE_TOL = 0.10  # 与核对源的市盈率相差超过 10% 记一条（research.md R5）


def check_valuation(
    symbol: str, valuation: pd.DataFrame | None, reference: dict | None, source: str
) -> list[CheckResult]:
    """美股最后一个交易日的市盈率与核对源当前的滚动市盈率比较。

    核对源只给当前值，只能核对最新一天；历史值由手算样例核对（spec SC-004）。
    """
    if valuation is None or valuation.empty or not reference:
        return []
    last = valuation.iloc[-1]
    ours = float(last["pe_ttm"]) if pd.notna(last["pe_ttm"]) else None
    ref = reference.get("trailingPE")
    ref = float(ref) if isinstance(ref, int | float) and ref > 0 else None
    if ours is None and ref is None:
        return []
    detail = {
        "source": source,
        "pe": None if ours is None else round(ours, 4),
        "pe_verify": None if ref is None else round(ref, 4),
        "eps": None if pd.isna(last["eps_ttm"]) else round(float(last["eps_ttm"]), 4),
        "eps_verify": reference.get("trailingEps"),
        "eps_filed": None if pd.isna(last["eps_filed"]) else str(last["eps_filed"]),
    }
    if ours is None or ref is None:
        detail["note"] = "本地没有市盈率，核对源有" if ours is None else "本地有市盈率，核对源没有"
        return [CheckResult(symbol, "VALUATION_DIFF", last["date"], WARN, detail)]
    diff = abs(ours / ref - 1)
    detail["diff"] = round(diff, 6)
    if diff <= PE_TOL:
        return []
    return [CheckResult(symbol, "VALUATION_DIFF", last["date"], WARN, detail)]


def load_notes(path: Path = NOTES_PATH) -> list[dict]:
    if not path.exists():
        return []
    return yaml.safe_load(path.read_text(encoding="utf-8")) or []


def _covers(note: dict, r: CheckResult) -> bool:
    if note.get("symbol") not in (r.symbol, "*") or note.get("check") != r.check:
        return False
    lo = note.get("from") or note.get("date")
    hi = note.get("to") or note.get("date")
    lo = date.fromisoformat(str(lo)) if lo else date.min
    hi = date.fromisoformat(str(hi)) if hi else date.max
    return lo <= r.date <= hi


def explain(results: list[CheckResult], notes: list[dict]) -> list[CheckResult]:
    for r in results:
        for n in notes:
            if _covers(n, r):
                r.explanation = n["explanation"]
                break
    return results


def run_checks(
    symbol: str,
    board: str,
    bars: pd.DataFrame,
    sessions: list[date],
    verify: pd.DataFrame | None = None,
    verify_source: str = "",
    notes: list[dict] | None = None,
    limit_rules: Sequence[LimitRule] = (),
    valuation: pd.DataFrame | None = None,
    valuation_ref: dict | None = None,
    valuation_source: str = "",
) -> list[CheckResult]:
    results = (
        check_duplicates(symbol, bars)
        + check_ohlc(symbol, bars)
        + check_missing_days(symbol, bars, sessions)
        + check_jumps(symbol, bars, board, limit_rules)
        + check_source_diff(symbol, bars, verify, verify_source)
        + check_valuation(symbol, valuation, valuation_ref, valuation_source)
    )
    results.sort(key=lambda r: (r.date, r.check))
    return explain(results, load_notes() if notes is None else notes)


def status_of(results: list[dict]) -> str:
    """有 ERROR 为不可用，有未解释的 WARN 为需核对，否则为正常（data-model.md DataCheckResult）。"""
    if any(r["severity"] == ERROR for r in results):
        return "UNAVAILABLE"
    if any(r["severity"] == WARN and not r.get("explanation") for r in results):
        return "CHECK"
    return "OK"
