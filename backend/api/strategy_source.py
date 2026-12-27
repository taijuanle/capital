"""策略原文从哪里来：内置策略和模板读 YAML，用户规则（user. 开头）读数据库。

回测、对比、重放都经这里取原文，用户规则保存后各处立刻能选到。
"""

from __future__ import annotations

from backend.api import deps
from backend.storage.strategies import UserStrategyStore
from backend.strategies import catalog

USER_PREFIX = "user."

_override: UserStrategyStore | None = None


def use_store(store: UserStrategyStore | None) -> None:
    """测试用：换成临时数据库；传 None 恢复默认。"""
    global _override
    _override = store


def user_store() -> UserStrategyStore:
    return _override or UserStrategyStore(deps.database())


def is_user(strategy_id: str) -> bool:
    return strategy_id.startswith(USER_PREFIX)


def get_raw(strategy_id: str) -> dict:
    """找不到时抛 KeyError。"""
    if is_user(strategy_id):
        raw = user_store().get(strategy_id)
        if raw is None:
            raise KeyError(strategy_id)
        return raw
    return catalog.get_raw(strategy_id)


def all_raw() -> list[dict]:
    return [*catalog.builtin_raw().values(), *user_store().all()]
