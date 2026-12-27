from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query

from backend.api.deps import config, repository
from backend.api.errors import ApiError
from backend.api.schemas import BarOut, StockOut
from backend.config import AppConfig
from backend.data.repository import Repository

router = APIRouter(prefix="/api", tags=["数据"])


def _fmt(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".")


@router.get("/stocks", response_model=list[StockOut])
def list_stocks(cfg: AppConfig = Depends(config), repo: Repository = Depends(repository)):
    out = []
    benchmarks = {b.symbol for b in cfg.universe.benchmarks}
    for s in cfg.universe.all_symbols():
        has = repo.has(s.symbol, s.market)
        first = last = updated = source = None
        if has:
            data = repo.load(s.symbol, s.market)
            bars = data.view_at(data.last_date).bars(1)
            first, last = data.first_date, data.last_date
            updated = bars["downloaded_at"].iloc[-1]
            source = str(bars["source"].iloc[-1])
        out.append(
            StockOut(
                symbol=s.symbol,
                name=s.name,
                market=s.market,
                board=s.board,
                role="BENCHMARK" if s.symbol in benchmarks else "UNIVERSE",
                first_date=first,
                last_date=last,
                updated_at=updated,
                status="OK" if has else "UNAVAILABLE",
                source=source,
            )
        )
    return out


@router.get("/stocks/{symbol}/bars", response_model=list[BarOut])
def get_bars(
    symbol: str,
    start: date | None = None,
    end: date | None = None,
    after: date | None = Query(None, description="只返回该日期之后的日线，用于逐日推进"),
    limit: int | None = Query(None, ge=1, le=10000),
    adjust: Literal["none", "fwd"] = "none",
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
):
    try:
        stock = cfg.universe.get(symbol)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {symbol}") from e
    if not repo.has(symbol, stock.market):
        raise ApiError(404, "NO_DATA", f"本地没有 {symbol} 的数据，请先更新数据")
    data = repo.load(symbol, stock.market)
    df = data.view_at(data.last_date).bars()
    if start:
        df = df[df["date"] >= start]
    if end:
        df = df[df["date"] <= end]
    if after:
        df = df[df["date"] > after]
        if limit:
            df = df.head(limit)
    elif limit:
        df = df.tail(limit)
    factors = df["adj_factor_fwd"].tolist() if adjust == "fwd" else [1.0] * len(df)
    return [
        BarOut(
            date=r.date,
            open=_fmt(r.open * f),
            high=_fmt(r.high * f),
            low=_fmt(r.low * f),
            close=_fmt(r.close * f),
            volume=int(r.volume),
            trade_status=r.trade_status,
        )
        for r, f in zip(df.itertuples(index=False), factors, strict=True)
    ]
