"""yfinance：美股日线、分红、拆股（research.md R2、R3）。

注意：`auto_adjust=False` 只去掉分红调整，价格、成交量、每股分红仍按下载当天已知的全部拆股调整过，
包括下载区间之后发生的拆股。所以每次下载都另存一份完整的拆股记录（kind=splits），
还原成真实成交价在 clean.py 中完成。

返回 history() 与 splits 的原样字段（Date、Open、…、Stock Splits），不改名、不删列、不删行。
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
        bars = as_text(hist.reset_index())
        splits = as_text(ticker.splits.reset_index())
        return RawBundle(self.name, symbol, {"bars": bars, "splits": splits})

    def info(self, symbol: str) -> dict:
        """Yahoo 当前的公司信息，含 trailingPE、trailingEps；只用来核对美股估值。"""
        return dict(yf.Ticker(symbol).info or {})

    def list_date(self, symbol: str) -> date | None:
        meta = yf.Ticker(symbol).history_metadata or {}
        ts = meta.get("firstTradeDate")
        if ts is None:
            return None
        return pd.Timestamp(ts, unit="s").date()
