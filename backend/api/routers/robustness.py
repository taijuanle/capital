from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from backend.api import robustness_service
from backend.api.backtest_service import BacktestRequest
from backend.api.deps import config, repository, run_store
from backend.api.errors import ApiError
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.storage.runs import RunStore

router = APIRouter(prefix="/api/robustness", tags=["参数稳健性"])


class AxisIn(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    param: str
    from_: float = Field(alias="from")
    to: float
    step: float


class GridIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    strategy_id: str
    start: date | None = None
    end: date | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    initial_cash: Decimal | None = None
    fees: dict[str, Any] = Field(default_factory=dict)
    axes: list[AxisIn]


@router.post("", status_code=202)
def start_grid(
    body: GridIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: RunStore = Depends(run_store),
):
    req = BacktestRequest(
        body.symbol,
        body.strategy_id,
        body.start,
        body.end,
        body.params,
        body.initial_cash,
        body.fees,
    )
    axes = [{"param": a.param, "from": a.from_, "to": a.to, "step": a.step} for a in body.axes]
    plan = robustness_service.plan_grid(req, axes, cfg, repo)
    job = robustness_service.start_grid(plan, cfg, repo, store)
    return {"job_id": job.job_id, "total": job.total}


@router.get("/jobs/{job_id}")
def grid_progress(job_id: str):
    job = robustness_service.get_job(job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "没有这个网格任务，服务重启后进度不保留")
    return job.to_dict()
