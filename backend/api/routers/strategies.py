from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from backend.api.errors import ApiError
from backend.strategies import catalog
from backend.strategies.indicators import REGISTRY

router = APIRouter(prefix="/api", tags=["策略"])


def _summary(raw: dict) -> dict:
    d = catalog.load(raw["id"])
    return {
        "id": d.id,
        "name": d.name,
        "origin": d.origin,
        "market_scope": d.market_scope,
        "version": d.version,
        "params": {k: v.model_dump() for k, v in d.params.items()},
        "summary": d.guide.rule,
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
    rows = [_summary(raw) for raw in catalog.builtin_raw().values()]
    order = {sid: i for i, sid in enumerate(FIRST)}
    return sorted(rows, key=lambda r: order.get(r["id"], len(FIRST)))


@router.get("/strategies/{strategy_id}")
def get_strategy(strategy_id: str):
    try:
        raw = catalog.get_raw(strategy_id)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_STRATEGY", f"没有策略 {strategy_id}") from e
    d = catalog.load(strategy_id)
    return {"definition": raw, "resolved": d.model_dump(mode="json"), "guide": d.guide.model_dump()}


@router.get("/indicators")
def list_indicators():
    return [
        {
            "name": s.name,
            "label": s.label,
            "explanation": s.description,
            "params": [asdict(p) for p in s.params],
            "markets": s.markets,
            "kind": s.kind,
            "unit": s.unit,
        }
        for s in REGISTRY.values()
    ]
