from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Body

from backend.api import strategy_source
from backend.api.errors import ApiError
from backend.strategies.definition import StrategyError, resolve, valuation_needs
from backend.strategies.indicators import REGISTRY
from backend.strategies.validation import NeedsConfirm, prepare_user

router = APIRouter(prefix="/api", tags=["策略"])


def _summary(raw: dict) -> dict:
    d = resolve(raw)
    return {
        "id": d.id,
        "name": d.name,
        "origin": d.origin,
        "market_scope": d.market_scope,
        "version": d.version,
        "params": {k: v.model_dump() for k, v in d.params.items()},
        "summary": d.guide.rule,
        "needs_valuation": valuation_needs(d),
    }


FIRST = [
    "builtin.buy_hold",
    "tpl.my_method",
    "tpl.old_habit",
    "tpl.low_scale_in",
    "tpl.valuation_low",
    "tpl.crash_add",
    "tpl.scale_out",
    "tpl.trailing_tp",
]


@router.get("/strategies")
def list_strategies():
    rows = [_summary(raw) for raw in strategy_source.all_raw()]
    order = {sid: i for i, sid in enumerate(FIRST)}
    # 用户规则排在最后，按创建先后
    return sorted(rows, key=lambda r: (r["origin"] == "USER", order.get(r["id"], len(FIRST))))


def _raw_or_404(strategy_id: str) -> dict:
    try:
        return strategy_source.get_raw(strategy_id)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_STRATEGY", f"没有策略 {strategy_id}") from e


@router.get("/strategies/{strategy_id}")
def get_strategy(strategy_id: str):
    raw = _raw_or_404(strategy_id)
    d = resolve(raw)
    return {"definition": raw, "resolved": d.model_dump(mode="json"), "guide": d.guide.model_dump()}


def _validated(raw: dict, strategy_id: str, version: int, confirm_no_exit: bool) -> dict:
    try:
        out, _ = prepare_user(raw, strategy_id, version, confirm_no_exit=confirm_no_exit)
    except NeedsConfirm as e:
        raise ApiError(409, "NO_EXIT", str(e), {"warnings": e.messages}) from e
    except StrategyError as e:
        raise ApiError(400, "INVALID_STRATEGY", str(e)) from e
    return out


Definition = Annotated[dict, Body()]


@router.post("/strategies", status_code=201)
def create_strategy(definition: Definition, confirm_no_exit: bool = False):
    sid = strategy_source.USER_PREFIX + uuid.uuid4().hex[:12]
    raw = _validated(definition, sid, 1, confirm_no_exit)
    strategy_source.user_store().insert(raw)
    return _summary(raw)


def _user_raw(strategy_id: str) -> dict:
    raw = _raw_or_404(strategy_id)
    if not strategy_source.is_user(strategy_id):
        raise ApiError(403, "READ_ONLY", "内置策略和模板不能修改或删除，可以复制后另存为自己的规则")
    return raw


@router.put("/strategies/{strategy_id}")
def update_strategy(strategy_id: str, definition: Definition, confirm_no_exit: bool = False):
    old = _user_raw(strategy_id)
    raw = _validated(definition, strategy_id, int(old["version"]) + 1, confirm_no_exit)
    strategy_source.user_store().update(raw)
    return _summary(raw)


@router.delete("/strategies/{strategy_id}", status_code=204)
def delete_strategy(strategy_id: str):
    _user_raw(strategy_id)
    strategy_source.user_store().delete(strategy_id)


@router.get("/indicators")
def list_indicators():
    return [
        {
            "name": s.name,
            "label": s.label,
            "explanation": s.description,
            "params": [asdict(p) for p in s.params],
            "needs_valuation": s.needs_valuation,
            "kind": s.kind,
            "unit": s.unit,
        }
        for s in REGISTRY.values()
    ]
