from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from backend.analysis.compare import EXIT_VARIANTS
from backend.api import compare_service
from backend.api.deps import config, repository, run_store
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.storage.runs import RunStore

router = APIRouter(prefix="/api/compare", tags=["对比"])


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    base_strategy_id: str
    start: date | None = None
    end: date | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    initial_cash: Decimal | None = None


class ExitsIn(_Base):
    exit_variants: list[str] | None = None


class TiersIn(_Base):
    tiers: list[int] = Field(default_factory=lambda: [1, 3, 5])


@router.get("/exit-variants")
def exit_variants():
    return [{"id": v.id, "label": v.label, "markets": v.markets} for v in EXIT_VARIANTS.values()]


@router.post("/exits")
def compare_exits(
    body: ExitsIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: RunStore = Depends(run_store),
):
    req = compare_service.request_of(body)
    return compare_service.compare_exits(req, body.exit_variants, cfg, repo, store)


@router.post("/tiers")
def compare_tiers(
    body: TiersIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: RunStore = Depends(run_store),
):
    req = compare_service.request_of(body)
    return compare_service.compare_tiers(req, body.tiers, cfg, repo, store)
