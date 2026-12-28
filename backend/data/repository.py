"""读取 data/clean 的 Parquet，提供按日期截断的历史视图（contracts/decision-source.md）。"""

from __future__ import annotations

import bisect
import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from backend.data.clean import CleanResult
from backend.data.paths import CLEAN_DIR

DATE_COLUMNS = (
    "date",
    "ex_date",
    "downloaded_at",
    "eps_period_end",
    "eps_filed",
    "period_start",
    "period_end",
    "filed",
)


def _readonly(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=float).copy()
    a.flags.writeable = False
    return a


def _readonly_dates(days: list[date]) -> np.ndarray:
    a = np.array(days, dtype="datetime64[D]")
    a.flags.writeable = False
    return a


class SymbolData:
    """一只股票的全部清洗数据。只能通过 view_at() 取得截至某天的视图。"""

    def __init__(
        self,
        symbol: str,
        bars: pd.DataFrame,
        actions: pd.DataFrame | None = None,
        valuation: pd.DataFrame | None = None,
    ):
        self.symbol = symbol
        self._bars = bars.reset_index(drop=True)
        self._dates: list[date] = list(self._bars["date"])
        self._dates_np = _readonly_dates(self._dates)
        f = self._bars["adj_factor_back"].to_numpy(dtype=float)
        self._close_adj = _readonly(self._bars["close"].to_numpy(dtype=float) * f)
        self._high_adj = _readonly(self._bars["high"].to_numpy(dtype=float) * f)
        self._low_adj = _readonly(self._bars["low"].to_numpy(dtype=float) * f)
        self._open_adj = _readonly(self._bars["open"].to_numpy(dtype=float) * f)
        status = self._bars.get("trade_status")
        trading = np.ones(len(self._bars), bool) if status is None else status.eq("TRADING")
        self._trading = np.array(trading, dtype=bool)
        self._trading.flags.writeable = False
        self._actions = actions if actions is not None else pd.DataFrame()
        self._valuation = None
        self._valuation_full = valuation if valuation is not None else pd.DataFrame()
        if valuation is not None and not valuation.empty:
            v = self._bars[["date"]].merge(valuation[["date", "pe_ttm", "pb_mrq"]], how="left")
            self._valuation = v.reset_index(drop=True)
        self._percentiles: dict[tuple[str, int, int], np.ndarray] = {}
        self._rows: list[dict] | None = None
        self._actions_by_day: dict[date, list[dict]] | None = None

    def valuation_percentile(self, field: str, window: int, min_samples: int) -> np.ndarray:
        """每天的估值在此前 window 个交易日（含当天）有效值里的分位。

        第 i 天的值只用第 i 天及以前的数据，所以整段算一次后按日截取不会用到未来。
        只统计大于 0 的值；当天无效或有效样本少于 min_samples 时为 NaN。
        """
        key = (field, window, min_samples)
        if key not in self._percentiles:
            n = len(self._dates)
            out = np.full(n, np.nan)
            if self._valuation is not None:
                v = self._valuation[field].to_numpy(dtype=float)
                ok = v > 0  # NaN 比较结果为 False
                for i in np.flatnonzero(ok):
                    lo = max(0, i - window + 1)
                    sample = v[lo : i + 1][ok[lo : i + 1]]
                    if len(sample) >= min_samples:
                        out[i] = np.count_nonzero(sample <= v[i]) / len(sample)
            self._percentiles[key] = _readonly(out)
        return self._percentiles[key]

    def valuation_from(self, field: str = "pe_ttm") -> date | None:
        """第一个有有效（大于 0）估值的交易日；没有估值数据时为 None。"""
        if self._valuation is None:
            return None
        ok = self._valuation[field].to_numpy(dtype=float) > 0
        return self._dates[int(np.argmax(ok))] if ok.any() else None

    def has_valuation(self, field: str = "pe_ttm") -> bool:
        return self.valuation_from(field) is not None

    def valuation_latest_filed(self) -> date | None:
        """美股估值用到的最近一份财报的公告日；A 股没有这一项。"""
        v = self._valuation_full
        if "eps_filed" not in v or v["eps_filed"].isna().all():
            return None
        return max(v["eps_filed"].dropna())

    def valuation_on(self, day: date) -> dict | None:
        """day 当天（不是交易日时取之前最近的交易日）的估值记录，美股含所用财报；查看用。"""
        v = self._valuation_full
        if v.empty:
            return None
        pos = bisect.bisect_right(list(v["date"]), day) - 1
        if pos < 0:
            return None
        row = v.iloc[pos]
        out = {}
        for k in ("date", "pe_ttm", "pb_mrq", "eps_ttm", "eps_period_end", "eps_filed"):
            x = row.get(k)
            out[k] = None if x is None or pd.isna(x) else x
        return out

    @property
    def dates(self) -> list[date]:
        return list(self._dates)

    @property
    def first_date(self) -> date:
        return self._dates[0]

    @property
    def last_date(self) -> date:
        return self._dates[-1]

    def index_of(self, day: date) -> int | None:
        i = bisect.bisect_left(self._dates, day)
        return i if i < len(self._dates) and self._dates[i] == day else None

    def bar(self, day: date) -> dict | None:
        """撮合用：当天的日线。只由引擎在 day 当天调用。"""
        i = self.index_of(day)
        if i is None:
            return None
        if self._rows is None:
            self._rows = self._bars.to_dict("records")
        return self._rows[i]

    def actions_on(self, day: date) -> list[dict]:
        if self._actions_by_day is None:
            self._actions_by_day = {}
            if not self._actions.empty:
                for a in self._actions.to_dict("records"):
                    self._actions_by_day.setdefault(a["ex_date"], []).append(a)
        return self._actions_by_day.get(day, [])

    def display_bars(self) -> pd.DataFrame:
        """画图用的全部日线，含以最后一天为基准的前复权因子。不得交给决策来源。"""
        return self._bars.copy()

    def view_at(self, day: date) -> HistoryView:
        """截至 day（含）的视图；day 不是交易日时取之前最近的交易日。"""
        pos = bisect.bisect_right(self._dates, day) - 1
        if pos < 0:
            raise ValueError(f"{self.symbol} 在 {day} 之前没有数据")
        return HistoryView(self, pos)


@dataclass(frozen=True)
class HistoryView:
    _data: SymbolData
    _pos: int

    @property
    def symbol(self) -> str:
        return self._data.symbol

    @property
    def today(self) -> date:
        return self._data._dates[self._pos]

    def __len__(self) -> int:
        return self._pos + 1

    @property
    def dates(self) -> list[date]:
        return self._data._dates[: self._pos + 1]

    @property
    def dates_np(self) -> np.ndarray:
        return self._cut(self._data._dates_np)

    def bars(self, n: int | None = None) -> pd.DataFrame:
        """截至 today 的日线。前复权因子以数据最后一天为基准、含有之后的分红送股，所以不给。"""
        end = self._pos + 1
        start = 0 if n is None else max(0, end - n)
        rows = self._data._bars.iloc[start:end]
        return rows.drop(columns=["adj_factor_fwd"], errors="ignore").copy()

    def _cut(self, arr: np.ndarray) -> np.ndarray:
        return arr[: self._pos + 1]

    @property
    def close_adj(self) -> np.ndarray:
        return self._cut(self._data._close_adj)

    @property
    def high_adj(self) -> np.ndarray:
        return self._cut(self._data._high_adj)

    @property
    def low_adj(self) -> np.ndarray:
        return self._cut(self._data._low_adj)

    @property
    def open_adj(self) -> np.ndarray:
        return self._cut(self._data._open_adj)

    @property
    def trading(self) -> np.ndarray:
        """当天是否正常交易；停牌日为 False（价格是停牌前收盘价，没有真实波动）。"""
        return self._cut(self._data._trading)

    @property
    def close(self) -> float:
        return float(self._data._bars["close"].iat[self._pos])

    def valuation_percentile(self, field: str, window: int, min_samples: int) -> np.ndarray:
        return self._cut(self._data.valuation_percentile(field, window, min_samples))

    def valuation(self, n: int | None = None) -> pd.DataFrame | None:
        v = self._data._valuation
        if v is None:
            return None
        end = self._pos + 1
        start = 0 if n is None else max(0, end - n)
        return v.iloc[start:end].copy()


class Repository:
    def __init__(self, clean_dir: Path = CLEAN_DIR):
        self.root = Path(clean_dir)
        self._cache: dict[str, SymbolData] = {}

    def _path(self, kind: str, market: str, symbol: str) -> Path:
        return self.root / kind / market / f"{symbol}.parquet"

    def write(self, symbol: str, market: str, result: CleanResult) -> None:
        for kind, df in (
            ("bars", result.bars),
            ("actions", result.actions),
            ("valuation", result.valuation),
        ):
            if df is None:
                continue
            path = self._path(kind, market, symbol)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            df.to_parquet(tmp, index=False)
            tmp.replace(path)
        self._cache.pop(symbol, None)

    def write_table(self, kind: str, market: str, symbol: str, df: pd.DataFrame) -> None:
        """单独写一张表（美股的 fundamentals、valuation 在行情之后另算）。"""
        path = self._path(kind, market, symbol)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(path)
        self._cache.pop(symbol, None)

    def has(self, symbol: str, market: str) -> bool:
        return self._path("bars", market, symbol).exists()

    def read_table(self, kind: str, market: str, symbol: str) -> pd.DataFrame:
        """整张清洗表，没有时为空表。只给数据层重算用，回测要经过 load() 和 view_at()。"""
        df = self._read(kind, market, symbol)
        return df if df is not None else pd.DataFrame()

    def _read(self, kind: str, market: str, symbol: str) -> pd.DataFrame | None:
        path = self._path(kind, market, symbol)
        if not path.exists():
            return None
        df = pd.read_parquet(path)
        for col in DATE_COLUMNS:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col]).dt.date
        return df

    def load(self, symbol: str, market: str) -> SymbolData:
        if symbol not in self._cache:
            bars = self._read("bars", market, symbol)
            if bars is None:
                raise FileNotFoundError(f"本地没有 {symbol} 的数据，请先更新数据")
            self._cache[symbol] = SymbolData(
                symbol,
                bars,
                self._read("actions", market, symbol),
                self._read("valuation", market, symbol),
            )
        return self._cache[symbol]

    def data_version(self, symbol: str, market: str) -> dict[str, str]:
        out = {}
        for kind in ("bars", "actions", "valuation"):
            path = self._path(kind, market, symbol)
            if path.exists():
                out[f"{kind}/{symbol}"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return out
