from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.api import replay_service as svc
from backend.api.deps import config, replay_store, repository, run_store
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.storage.replays import ReplayStore
from backend.storage.runs import RunStore

router = APIRouter(prefix="/api/replays", tags=["历史重放"])


class ReplayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str | None = None
    start: date | None = None
    random: bool = False
    blind: bool = False
    compare_strategy_id: str | None = None
    initial_cash: Decimal | None = None
    seed: int | None = None


class QuantityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["SHARES", "AMOUNT", "TARGET_PERCENT", "POSITION_PERCENT"]
    value: Decimal = Field(gt=0)


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    side: Literal["BUY", "SELL"]
    order_type: Literal["MARKET_OPEN", "LIMIT"]
    quantity: QuantityIn
    limit_price: Decimal | None = Field(default=None, gt=0)
    valid_days: int = Field(default=1, ge=1, le=60)
    reason: str = ""
    confirm_loss: bool = False


class AdvanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["DAY", "DAYS", "UNTIL_FILL"]
    n: int | None = Field(default=None, ge=1, le=svc.MAX_DAYS)


class JournalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)


@router.get("")
def list_replays(limit: int = Query(20, ge=1, le=100), store: ReplayStore = Depends(replay_store)):
    return svc.list_sessions(store, limit)


@router.post("")
def create_replay(
    body: ReplayIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
):
    return svc.create(
        cfg,
        repo,
        store,
        symbol=body.symbol,
        start=body.start,
        random_start=body.random,
        blind=body.blind,
        compare_strategy_id=body.compare_strategy_id,
        initial_cash=body.initial_cash,
        seed=body.seed,
    )


@router.get("/{session_id}")
def get_replay(
    session_id: str,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
):
    return svc.get(cfg, repo, store, session_id)


@router.post("/{session_id}/orders")
def place_order(
    session_id: str,
    body: OrderIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
):
    intent = body.model_dump(mode="json", exclude={"confirm_loss"})
    return svc.place_order(cfg, repo, store, session_id, intent, body.confirm_loss)


@router.delete("/{session_id}/orders/{order_id}")
def cancel_order(
    session_id: str,
    order_id: str,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
):
    return svc.cancel_order(cfg, repo, store, session_id, order_id)


@router.post("/{session_id}/advance")
def advance(
    session_id: str,
    body: AdvanceIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
    runs: RunStore = Depends(run_store),
):
    return svc.advance(cfg, repo, store, runs, session_id, body.mode, body.n)


@router.post("/{session_id}/journal")
def add_journal(
    session_id: str,
    body: JournalIn,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
):
    return svc.journal(cfg, repo, store, session_id, body.text)


@router.post("/{session_id}/finish")
def finish(
    session_id: str,
    cfg: AppConfig = Depends(config),
    repo: Repository = Depends(repository),
    store: ReplayStore = Depends(replay_store),
    runs: RunStore = Depends(run_store),
):
    return svc.finish(cfg, repo, store, runs, session_id)
