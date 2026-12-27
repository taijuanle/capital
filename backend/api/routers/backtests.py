from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.api.deps import config, repository, run_store
from backend.api.errors import ApiError
from backend.config import AppConfig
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
    fee_overrides: None = None  # 第一版不支持改费率，保留字段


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
    )
    _, _, record = run_backtest(req, cfg, repo, store)
    return _run_out(record)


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
    record = store.get(run_id)
    if record is None:
        raise ApiError(404, "UNKNOWN_RUN", f"没有运行记录 {run_id}")
    return _run_out(record)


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
