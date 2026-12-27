# 来源：akshare-one（https://github.com/zwldarren/akshare-one）
#      src/akshare_one/modules/historical/sina.py、src/akshare_one/modules/utils.py，
#      提交 8375f9d，MIT License。
# 改动：只保留日线（_get_daily_plus_data）；
#      代码转换（to_market_symbol）改为本项目的 600519.SH 写法；
#      akshare 接口改用 1.20.46 之后的新名字（stock_zh_a_hist_sina、index_zh_daily_sina、
#      stock_us_hist_sina）；新增重试，A 股新浪失败时改用腾讯接口；
#      不做字段统一，原样返回字符串，比对在 checks.py 中完成。

"""akshare 校验源（research.md R2）：A 股、指数用新浪（失败换腾讯），美股用新浪。

只用来和主数据源逐日比对收盘价，不进入回测数据。返回的都是不复权价格。
"""

from __future__ import annotations

import time
from datetime import date

import akshare as ak
import pandas as pd

from backend.data.sources.base import RawBundle, as_text

COLUMNS = ["date", "open", "high", "low", "close", "volume"]
RETRIES = 2


def sina_code(symbol: str) -> str:
    """600519.SH → sh600519；000858.SZ → sz000858。"""
    code, exch = symbol.split(".")
    return f"{exch.lower()}{code}"


def _retry(fn, *args, **kwargs) -> pd.DataFrame:
    err: Exception | None = None
    for i in range(RETRIES):
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # 网络抖动或接口限流，稍等再试
            err = e
            time.sleep(1 + i)
    raise RuntimeError(f"{getattr(fn, '__name__', fn)} 下载失败：{err}") from err


def _bundle(source: str, symbol: str, df: pd.DataFrame, start: date, end: date) -> RawBundle:
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df[(df["date"] >= start) & (df["date"] <= end)]
    df["date"] = df["date"].map(date.isoformat)
    return RawBundle(source, symbol, {"bars": as_text(df[COLUMNS].reset_index(drop=True))})


class AkshareSinaSource:
    """A 股和 A 股指数。"""

    name = "akshare_sina"
    fallbacks = ("akshare_tx",)

    def __init__(self, is_index=lambda symbol: False):
        self.is_index = is_index

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle:
        """返回的 RawBundle.source 是实际用到的来源，换成腾讯时为 akshare_tx。"""
        code = sina_code(symbol)
        if self.is_index(symbol):
            return _bundle(
                self.name, symbol, _retry(ak.index_zh_daily_sina, symbol=code), start, end
            )
        s, e = f"{start:%Y%m%d}", f"{end:%Y%m%d}"
        try:
            df = _retry(ak.stock_zh_a_hist_sina, symbol=code, start_date=s, end_date=e, adjust="")
            return _bundle(self.name, symbol, df, start, end)
        except RuntimeError:
            df = _retry(ak.stock_zh_a_hist_tx, symbol=code, start_date=s, end_date=e, adjust="")
            return _bundle("akshare_tx", symbol, df, start, end)

    def list_date(self, symbol: str) -> date | None:
        return None


class AkshareSinaUSSource:
    name = "akshare_sina_us"
    fallbacks = ()

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle:
        df = _retry(ak.stock_us_hist_sina, symbol=symbol.replace("-", "."), adjust="")
        return _bundle(self.name, symbol, df, start, end)

    def list_date(self, symbol: str) -> date | None:
        return None
