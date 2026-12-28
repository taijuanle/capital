from __future__ import annotations

from datetime import date
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.api import data_service
from backend.api.deps import check_store, config, raw_store, repository
from backend.api.errors import ApiError
from backend.api.schemas import BarOut, StockOut
from backend.config import AppConfig
from backend.data.checks import ERROR, WARN, status_of
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.storage.checks import CheckStore

router = APIRouter(prefix="/api", tags=["数据"])


class UpdateIn(BaseModel):
    symbols: list[str] | None = None


def _fmt(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".")


@router.get("/stocks", response_model=list[StockOut])
def list_stocks(
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: CheckStore = Depends(check_store),
):
    out = []
    benchmarks = {b.symbol for b in cfg.universe.benchmarks}
    checks, runs = store.all(), store.runs()
    for s in cfg.universe.all_symbols():
        has = repo.has(s.symbol, s.market)
        first = last = updated = source = val_from = val_filed = None
        if has:
            data = repo.load(s.symbol, s.market)
            bars = data.view_at(data.last_date).bars(1)
            first, last = data.first_date, data.last_date
            updated = bars["downloaded_at"].iloc[-1]
            source = str(bars["source"].iloc[-1])
            val_from, val_filed = data.valuation_from(), data.valuation_latest_filed()
        results = checks.get(s.symbol, [])
        run = runs.get(s.symbol, {})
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
                status=status_of(results) if has else "UNAVAILABLE",
                source=source,
                checked_at=run.get("checked_at"),
                verify_source=run.get("verify_source"),
                verify_note=run.get("verify_note"),
                issues=sum(
                    r["severity"] == ERROR or (r["severity"] == WARN and not r["explanation"])
                    for r in results
                ),
                has_valuation=val_from is not None,
                valuation_from=val_from,
                valuation_latest_filed=val_filed,
                valuation_note=s.valuation_note,
            )
        )
    return out


@router.get("/stocks/{symbol}/checks")
def get_checks(
    symbol: str, cfg: AppConfig = Depends(config), store: CheckStore = Depends(check_store)
):
    try:
        cfg.universe.get(symbol)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {symbol}") from e
    return [
        {k: r[k] for k in ("date", "check", "severity", "detail", "explanation")}
        for r in store.for_symbol(symbol)
    ]


@router.post("/data/update")
def start_update(
    body: UpdateIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    raw: RawStore = Depends(raw_store),
    store: CheckStore = Depends(check_store),
):
    for s in body.symbols or []:
        try:
            cfg.universe.get(s)
        except KeyError as e:
            raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {s}") from e
    job = data_service.start_update(body.symbols, cfg, repo, raw, store)
    if job is None:
        raise ApiError(409, "UPDATE_RUNNING", "已有更新任务在进行，请等它结束")
    return {"job_id": job.job_id}


@router.get("/data/update/{job_id}")
def update_progress(job_id: str):
    job = data_service.get_job(job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "没有这个更新任务，服务重启后进度不保留")
    return job.to_dict()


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
    df = data.display_bars()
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
            volume=None if pd.isna(r.volume) else int(r.volume),
            trade_status=r.trade_status,
        )
        for r, f in zip(df.itertuples(index=False), factors, strict=True)
    ]
