"""内置策略和模板：读取 backend/strategies/templates/*.yaml。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from backend.strategies.definition import StrategyDefinition, StrategyError, resolve

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


@lru_cache(maxsize=1)
def builtin_raw() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in sorted(TEMPLATES_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        sid = raw.get("id")
        if not sid:
            raise StrategyError(f"{path.name} 缺少 id")
        if sid in out:
            raise StrategyError(f"策略 ID 重复：{sid}")
        resolve(raw)  # 启动时就校验
        out[sid] = raw
    return out


def get_raw(strategy_id: str) -> dict:
    raw = builtin_raw().get(strategy_id)
    if raw is None:
        raise KeyError(strategy_id)
    return raw


def load(strategy_id: str, overrides: dict | None = None) -> StrategyDefinition:
    return resolve(get_raw(strategy_id), overrides)
