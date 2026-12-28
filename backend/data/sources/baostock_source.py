"""BaoStock：A 股不复权日线、估值、除权除息、指数日线（research.md R4）。"""

from __future__ import annotations

import contextlib
import io
from collections.abc import Iterator
from datetime import date

import baostock as bs
import pandas as pd

from backend.data.sources.base import RawBundle, as_text

STOCK_FIELDS = "date,code,open,high,low,close,preclose,volume,amount,tradestatus,isST,peTTM,pbMRQ"
INDEX_FIELDS = "date,code,open,high,low,close,preclose,volume,amount"


def to_bs_code(symbol: str) -> str:
    code, exch = symbol.split(".")
    return f"{exch.lower()}.{code}"


@contextlib.contextmanager
def session() -> Iterator[None]:
    with contextlib.redirect_stdout(io.StringIO()):
        lg = bs.login()
    if lg.error_code != "0":
        raise RuntimeError(f"BaoStock 登录失败：{lg.error_msg}")
    try:
        yield
    finally:
        with contextlib.redirect_stdout(io.StringIO()):
            bs.logout()


def _collect(rs) -> pd.DataFrame:
    if rs.error_code != "0":
        raise RuntimeError(f"BaoStock 查询失败：{rs.error_code} {rs.error_msg}")
    rows = []
    while rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=rs.fields)


class BaostockSource:
    name = "baostock"

    def __init__(self, is_index=lambda symbol: False):
        self.is_index = is_index

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle:
        code = to_bs_code(symbol)
        is_index = self.is_index(symbol)
        with session():
            bars = _collect(
                bs.query_history_k_data_plus(
                    code,
                    INDEX_FIELDS if is_index else STOCK_FIELDS,
                    start_date=start.isoformat(),
                    end_date=end.isoformat(),
                    frequency="d",
                    adjustflag="3",
                )
            )
            tables = {"bars": bars}
            if not is_index:
                tables["adjust_factor"] = _collect(
                    bs.query_adjust_factor(
                        code=code, start_date="1990-01-01", end_date=end.isoformat()
                    )
                )
                dividends = [
                    _collect(bs.query_dividend_data(code=code, year=str(y), yearType="operate"))
                    for y in range(start.year, end.year + 1)
                ]
                non_empty = [d for d in dividends if not d.empty]
                tables["dividends"] = (
                    pd.concat(non_empty, ignore_index=True) if non_empty else dividends[0]
                )
        return RawBundle(self.name, symbol, {k: as_text(v) for k, v in tables.items()})

    def list_date(self, symbol: str) -> date | None:
        with session():
            info = _collect(bs.query_stock_basic(code=to_bs_code(symbol)))
        if info.empty or not info.loc[0, "ipoDate"]:
            return None
        return date.fromisoformat(info.loc[0, "ipoDate"])
