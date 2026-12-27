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


class BarOut(BaseModel):
    date: date
    open: str
    high: str
    low: str
    close: str
    volume: int
    trade_status: str


class ErrorBody(BaseModel):
    code: str
    message: str
