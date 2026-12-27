"""把原始下载统一成 data-model.md 的 DailyBar、CorporateAction、ValuationRecord。

- 不插值、不补齐（宪章原则 I）。
- 同一日期在多次下载中都出现时，保留最早下载的那一份。
- 复权因子由价格本身算出：每天的比例 = 前一日收盘价 / 当天前收盘价（除权日不为 1）。
  后复权因子是这些比例的累乘，未来的除权不会改变过去的值（research.md R9）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

BAR_COLUMNS = [
    "date",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "trade_status",
    "is_st",
    "adj_factor_back",
    "adj_factor_fwd",
    "source",
    "downloaded_at",
]
ACTION_COLUMNS = ["ex_date", "cash_dividend_per_share", "share_ratio", "source", "downloaded_at"]
VALUATION_COLUMNS = ["date", "pe_ttm", "pb_mrq", "source", "downloaded_at"]


@dataclass
class CleanResult:
    bars: pd.DataFrame
    actions: pd.DataFrame
    valuation: pd.DataFrame | None = None
    issues: list[dict] = field(default_factory=list)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.replace("", np.nan), errors="coerce")


def _merge_downloads(frames: list[tuple[date, pd.DataFrame]]) -> pd.DataFrame:
    parts = [df.assign(downloaded_at=d) for d, df in sorted(frames, key=lambda x: x[0])]
    merged = pd.concat(parts, ignore_index=True)
    merged = merged.drop_duplicates(subset="date", keep="first")
    return merged.sort_values("date").reset_index(drop=True)


def add_adj_factors(bars: pd.DataFrame) -> pd.DataFrame:
    prev_close = bars["close"].shift(1)
    ratio = (prev_close / bars["preclose"]).where(bars["preclose"] > 0, 1.0).fillna(1.0)
    back = ratio.cumprod()
    bars["adj_factor_back"] = back.round(8)
    bars["adj_factor_fwd"] = (back / back.iloc[-1]).round(8) if len(back) else back
    return bars


def build_cn(
    symbol: str,
    chunks: list[tuple[date, pd.DataFrame, pd.DataFrame | None]],
) -> CleanResult:
    """chunks: [(下载日期, BaoStock bars 原表, BaoStock dividends 原表或 None)]"""
    raw = _merge_downloads([(d, b) for d, b, _ in chunks])
    is_index = "tradestatus" not in raw.columns
    price_digits = 4 if is_index else 2

    bars = pd.DataFrame({"date": pd.to_datetime(raw["date"]).dt.date})
    for col in ["open", "high", "low", "close", "preclose"]:
        bars[col] = _num(raw[col]).round(price_digits)
    bars["volume"] = _num(raw["volume"]).astype("Int64")  # 缺失保留为空，不填 0
    bars["amount"] = _num(raw["amount"])
    if is_index:
        bars["trade_status"] = "TRADING"
        bars["is_st"] = False
    else:
        bars["trade_status"] = np.where(raw["tradestatus"] == "1", "TRADING", "SUSPENDED")
        bars["is_st"] = raw["isST"] == "1"
    bars["source"] = "baostock"
    bars["downloaded_at"] = raw["downloaded_at"]
    bars = add_adj_factors(bars)[BAR_COLUMNS]

    valuation = None
    if not is_index:
        valuation = pd.DataFrame(
            {
                "date": bars["date"],
                "pe_ttm": _num(raw["peTTM"]),
                "pb_mrq": _num(raw["pbMRQ"]),
                "source": "baostock",
                "downloaded_at": raw["downloaded_at"],
            }
        )[VALUATION_COLUMNS]

    actions = _cn_actions(chunks, bars)
    return CleanResult(bars=bars, actions=actions, valuation=valuation)


def _cn_actions(chunks, bars: pd.DataFrame) -> pd.DataFrame:
    frames = [(d, dv) for d, _, dv in chunks if dv is not None and not dv.empty]
    if not frames:
        return pd.DataFrame(columns=ACTION_COLUMNS)
    parts = [dv.assign(downloaded_at=d) for d, dv in sorted(frames, key=lambda x: x[0])]
    dv = pd.concat(parts, ignore_index=True)
    dv = dv[dv["dividOperateDate"] != ""]
    if dv.empty:
        return pd.DataFrame(columns=ACTION_COLUMNS)
    out = pd.DataFrame(
        {
            "ex_date": pd.to_datetime(dv["dividOperateDate"]).dt.date,
            "cash_dividend_per_share": _num(dv["dividCashPsBeforeTax"]).fillna(0.0),
            "share_ratio": 1.0
            + _num(dv["dividStocksPs"]).fillna(0.0)
            + _num(dv["dividReserveToStockPs"]).fillna(0.0),
            "source": "baostock",
            "downloaded_at": dv["downloaded_at"],
        }
    )
    first, last = bars["date"].min(), bars["date"].max()
    out = out[(out["ex_date"] >= first) & (out["ex_date"] <= last)]
    out = out.drop_duplicates(subset="ex_date", keep="first").sort_values("ex_date")
    return out[ACTION_COLUMNS].reset_index(drop=True)


def restore_us_chunk(bars: pd.DataFrame, splits: pd.DataFrame, downloaded_at: date) -> pd.DataFrame:
    """把 yfinance 的拆股调整价还原成当时的真实价格（research.md R3）。"""
    d = pd.to_datetime(bars["date"]).dt.date
    if len(splits):
        split_dates = pd.to_datetime(splits["date"]).dt.date
        split_ratios = _num(splits["ratio"])
    else:
        split_dates = pd.Series([], dtype=object)
        split_ratios = pd.Series([], dtype=float)
    known = [
        (sd, r) for sd, r in zip(split_dates, split_ratios, strict=True) if sd <= downloaded_at
    ]

    later = np.ones(len(d))
    for sd, r in known:
        later = np.where(d < sd, later * r, later)

    out = pd.DataFrame({"date": d})
    for col in ["open", "high", "low", "close"]:
        out[col] = (_num(bars[col]) * later).round(2)
    out["volume"] = (_num(bars["volume"]) / later).round().astype("int64")
    out["dividend"] = (_num(bars["dividends"]).fillna(0.0) * later).round(6)
    split_today = _num(bars["splits"]).fillna(0.0)
    out["split_ratio"] = split_today.where(split_today > 0, 1.0)
    out["downloaded_at"] = downloaded_at
    return out


def _split_days(days: pd.Series, chunks) -> np.ndarray:
    """每个拆股记在拆股日当天或之后的第一个交易日。

    不用日线表里的 splits 列：拆股日休市时（如 2001-09-12 英伟达拆股，9·11 后休市），
    yfinance 会把拆股标在休市前的最后一个交易日上，前收盘价就会除错一天。
    """
    known: dict[date, float] = {}
    for downloaded_at, _, splits in chunks:
        if splits is None or not len(splits):
            continue
        for sd, r in zip(
            pd.to_datetime(splits["date"]).dt.date, _num(splits["ratio"]), strict=True
        ):
            if sd <= downloaded_at and r > 0:
                known[sd] = float(r)
    ratio = np.ones(len(days))
    values = days.to_numpy()
    for sd, r in known.items():
        i = int(np.searchsorted(values, sd))
        if 0 < i < len(values):
            ratio[i] *= r
    return ratio


def raw_bar_dates(df: pd.DataFrame) -> pd.Series:
    """原始日线表的日期（YYYY-MM-DD）。BaoStock 为 date；yfinance 为带时区的 Date。"""
    for col in ("date", "Date"):
        if col in df.columns:
            return df[col].astype(str).str[:10]
    return pd.Series([], dtype=str)


def _yf_bars(df: pd.DataFrame) -> pd.DataFrame:
    """yfinance 日线原表 → 统一字段。2026-12-28 之前保存的原始文件已是小写字段名。"""
    if "Date" not in df.columns:
        return df
    return pd.DataFrame(
        {
            "date": raw_bar_dates(df),
            "open": df["Open"],
            "high": df["High"],
            "low": df["Low"],
            "close": df["Close"],
            "volume": df["Volume"],
            "dividends": df["Dividends"],
            "splits": df["Stock Splits"],
        }
    )


def _yf_splits(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return pd.DataFrame({"date": [], "ratio": []})
    if "Date" not in df.columns:
        return df
    return pd.DataFrame({"date": raw_bar_dates(df), "ratio": df["Stock Splits"]})


def build_us(symbol: str, chunks: list[tuple[date, pd.DataFrame, pd.DataFrame]]) -> CleanResult:
    """chunks: [(下载日期, yfinance bars 原表, 完整拆股原表)]"""
    chunks = [(d, _yf_bars(b), _yf_splits(s)) for d, b, s in chunks]
    restored = [restore_us_chunk(b, s, d) for d, b, s in chunks]
    raw = pd.concat(restored, ignore_index=True)
    raw = raw.sort_values(["date", "downloaded_at"]).drop_duplicates("date", keep="first")
    raw = raw.reset_index(drop=True)
    raw["split_ratio"] = _split_days(raw["date"], chunks)

    bars = raw[["date", "open", "high", "low", "close", "volume"]].copy()
    prev_close = bars["close"].shift(1)
    bars["preclose"] = ((prev_close - raw["dividend"]) / raw["split_ratio"]).round(4)
    bars["amount"] = np.nan
    bars["trade_status"] = "TRADING"
    bars["is_st"] = False
    bars["source"] = "yfinance+split_restore"
    bars["downloaded_at"] = raw["downloaded_at"]
    bars = add_adj_factors(bars)[BAR_COLUMNS]

    mask = (raw["dividend"] > 0) | (raw["split_ratio"] != 1.0)
    actions = pd.DataFrame(
        {
            "ex_date": raw.loc[mask, "date"],
            "cash_dividend_per_share": raw.loc[mask, "dividend"],
            "share_ratio": raw.loc[mask, "split_ratio"],
            "source": "yfinance+split_restore",
            "downloaded_at": raw.loc[mask, "downloaded_at"],
        }
    )[ACTION_COLUMNS].reset_index(drop=True)
    return CleanResult(bars=bars, actions=actions)


def validate_bars(bars: pd.DataFrame, sessions: list[date] | None = None) -> list[dict]:
    """结构检查：OHLC 大小关系、日期重复、非交易日。结果交给数据检查报告，不修改数据。"""
    issues: list[dict] = []
    dup = bars["date"][bars["date"].duplicated()]
    issues += [{"check": "DUPLICATE", "date": d, "severity": "ERROR"} for d in dup]
    trading = bars[bars["trade_status"] == "TRADING"]
    lo = trading[["open", "close"]].min(axis=1)
    hi = trading[["open", "close"]].max(axis=1)
    wrong = (trading["low"] > lo) | (trading["high"] < hi) | (trading["low"] > trading["high"])
    bad = trading[wrong]
    issues += [{"check": "OHLC_ORDER", "date": d, "severity": "ERROR"} for d in bad["date"]]
    if sessions is not None:
        valid = set(sessions)
        issues += [
            {"check": "NOT_A_SESSION", "date": d, "severity": "ERROR"}
            for d in bars["date"]
            if d not in valid
        ]
    return issues
