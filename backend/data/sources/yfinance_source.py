"""yfinance：美股日线、分红、拆股（research.md R2、R3）。

注意：`auto_adjust=False` 只去掉分红调整，价格、成交量、每股分红仍按下载当天已知的全部拆股调整过，
包括下载区间之后发生的拆股。所以每次下载都另存一份完整的拆股记录（kind=splits），
还原成真实成交价在 clean.py 中完成。
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from backend.data.sources.base import RawBundle, as_text


class YfinanceSource:
    name = "yfinance"

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False,
            actions=True,
            raise_errors=True,
        )
        if hist.empty:
            bars = pd.DataFrame(
                columns=["date", "open", "high", "low", "close", "volume", "dividends", "splits"]
            )
        else:
            bars = pd.DataFrame(
                {
                    "date": [d.date().isoformat() for d in hist.index],
                    "open": hist["Open"].map(repr).to_numpy(),
                    "high": hist["High"].map(repr).to_numpy(),
                    "low": hist["Low"].map(repr).to_numpy(),
                    "close": hist["Close"].map(repr).to_numpy(),
                    "volume": hist["Volume"].astype("int64").to_numpy(),
                    "dividends": hist["Dividends"].map(repr).to_numpy(),
                    "splits": hist["Stock Splits"].map(repr).to_numpy(),
                }
            )
        all_splits = ticker.splits
        splits = pd.DataFrame(
            {
                "date": [d.date().isoformat() for d in all_splits.index],
                "ratio": all_splits.map(repr).to_numpy(),
            }
        )
        return RawBundle(self.name, symbol, {"bars": as_text(bars), "splits": as_text(splits)})

    def list_date(self, symbol: str) -> date | None:
        meta = yf.Ticker(symbol).history_metadata or {}
        ts = meta.get("firstTradeDate")
        if ts is None:
            return None
        return pd.Timestamp(ts, unit="s").date()
