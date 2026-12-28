"""接口返回结构（contracts/rest-api.md）。金额和价格以字符串返回。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel


class StockOut(BaseModel):
    symbol: str
    name: str
    market: Literal["CN", "US"]
    board: str
    role: Literal["UNIVERSE", "BENCHMARK"]
    first_date: date | None
    last_date: date | None
    updated_at: date | None
    status: Literal["OK", "CHECK", "UNAVAILABLE"]
    source: str | None
    checked_at: str | None = None
    verify_source: str | None = None
    verify_note: str | None = None
    issues: int = 0  # 未解释的 WARN 和 ERROR 条数
    has_valuation: bool = False  # 有没有市盈率（A 股来自 BaoStock，美股由 SEC 财报算出）
    valuation_from: date | None = None  # 第一个有市盈率的交易日
    valuation_latest_filed: date | None = None  # 美股：估值用到的最近一份财报的公告日
    valuation_note: str | None = None  # 没有估值数据的原因


class BarOut(BaseModel):
    date: date
    open: str
    high: str
    low: str
    close: str
    volume: int | None  # 数据源没有给成交量时为空
    trade_status: str


class ErrorBody(BaseModel):
    code: str
    message: str
