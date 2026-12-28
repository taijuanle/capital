from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.analysis.report import ExportError, render_html, to_csv
from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.api.deps import config, repository, run_store
from backend.api.errors import ApiError
from backend.config import EDITABLE_FEES, FEE_LABELS, FIXED_FEES, AppConfig
from backend.data.repository import Repository
from backend.storage.runs import RunStore

router = APIRouter(prefix="/api", tags=["回测"])


class BacktestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    strategy_id: str
    start: date | None = None
    end: date | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    initial_cash: Decimal | None = None
    fees: dict[str, Any] = Field(default_factory=dict)


def _run_out(record) -> dict:
    return {
        "run_id": record.run_id,
        "kind": record.kind,
        "created_at": record.created_at.isoformat(timespec="seconds"),
        "symbol": record.symbol,
        "strategy_id": record.strategy_id,
        "strategy_name": record.strategy_name,
        "request": record.request,
        "data_version": record.data_version,
        "engine_version": record.engine_version,
        "result": record.result,
    }


@router.post("/backtests")
def create_backtest(
    body: BacktestIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: RunStore = Depends(run_store),
):
    req = BacktestRequest(
        symbol=body.symbol,
        strategy_id=body.strategy_id,
        start=body.start,
        end=body.end,
        params=body.params,
        initial_cash=body.initial_cash,
        fees=body.fees,
    )
    _, _, record = run_backtest(req, cfg, repo, store)
    return _run_out(record)


@router.get("/fees")
def fee_defaults(cfg: AppConfig = Depends(config)):
    """各市场现行默认费率；editable 可在回测页改，fixed 由规定决定只显示。"""
    snap = cfg.fees.snapshot()
    out = {}
    for market in ("CN", "US"):
        current = cfg.fees.current(market).model_dump(mode="json")
        out[market] = {
            "rates": current,
            "editable": list(EDITABLE_FEES[market]),
            "limits": {
                k: (None if v is None else str(v)) for k, v in EDITABLE_FEES[market].items()
            },
            "fixed": list(FIXED_FEES[market]),
            "labels": FEE_LABELS[market],
            "segments": snap[market],
        }
    return out


@router.get("/runs")
def list_runs(
    kind: str | None = None,
    symbol: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    store: RunStore = Depends(run_store),
):
    return store.list(kind, symbol, limit)


@router.get("/runs/{run_id}")
def get_run(run_id: str, store: RunStore = Depends(run_store)):
    return _run_out(_get(store, run_id))


def _get(store: RunStore, run_id: str):
    record = store.get(run_id)
    if record is None:
        raise ApiError(404, "UNKNOWN_RUN", f"没有运行记录 {run_id}")
    return record


def _record_dict(record) -> dict:
    d = asdict(record)
    d["created_at"] = record.created_at.isoformat(timespec="seconds")
    for k in ("start", "end"):
        d[k] = d[k].isoformat() if d[k] else None
    return d


def _stock_info(cfg: AppConfig, symbol: str | None) -> dict:
    try:
        s = cfg.universe.get(symbol)
    except KeyError:
        market = "CN" if symbol and symbol.endswith((".SH", ".SZ")) else "US"
        return {"symbol": symbol, "name": symbol, "market": market}
    return {"symbol": s.symbol, "name": s.name, "market": s.market}


def _attachment(filename: str, fallback: str) -> dict:
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", filename)
    return {
        "Content-Disposition": (
            f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(safe)}"
        )
    }


@router.get("/runs/{run_id}/report")
def run_report(run_id: str, cfg: AppConfig = Depends(config), store: RunStore = Depends(run_store)):
    record = _get(store, run_id)
    try:
        html = render_html(_record_dict(record), _stock_info(cfg, record.symbol), datetime.now())
    except ExportError as e:
        raise ApiError(400, "NOT_EXPORTABLE", str(e)) from e
    name = f"回测报告_{record.symbol}_{record.strategy_name}_{record.run_id}.html"
    return Response(
        html,
        media_type="text/html; charset=utf-8",
        headers=_attachment(name, f"report_{record.run_id}.html"),
    )


@router.get("/runs/{run_id}/export")
def run_export(
    run_id: str,
    table: str = Query(..., pattern="^(fills|equity|rows)$"),
    cfg: AppConfig = Depends(config),
    store: RunStore = Depends(run_store),
):
    record = _get(store, run_id)
    market = _stock_info(cfg, record.symbol)["market"] if record.symbol else None
    try:
        text = to_csv(_record_dict(record), table, market)
    except ExportError as e:
        raise ApiError(400, "NOT_EXPORTABLE", str(e)) from e
    name = f"{record.run_id}_{table}.csv"
    return Response(
        text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers=_attachment(name, name),
    )


@router.post("/runs/{run_id}/rerun")
def rerun(
    run_id: str,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: RunStore = Depends(run_store),
):
    old = store.get(run_id)
    if old is None:
        raise ApiError(404, "UNKNOWN_RUN", f"没有运行记录 {run_id}")
    req = BacktestRequest.from_dict(old.request)
    raw = (old.strategy_snapshot or {}).get("raw")
    _, _, record = run_backtest(req, cfg, repo, store, raw=raw)
    out = _run_out(record)
    out["data_changed"] = record.data_version != old.data_version
    out["rerun_of"] = run_id
    return out
