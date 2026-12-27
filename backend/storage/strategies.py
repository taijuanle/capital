"""用户规则（表 user_strategies，data-model.md StrategyDefinition）。

存定义原文；校验在保存前做完。
"""

from __future__ import annotations

import json
from datetime import datetime

from backend.storage.db import Database


class UserStrategyStore:
    def __init__(self, db: Database):
        self.db = db

    def all(self) -> list[dict]:
        rows = self.db.execute("SELECT definition FROM user_strategies ORDER BY created_at, id")
        return [json.loads(r[0]) for r in rows]

    def get(self, strategy_id: str) -> dict | None:
        rows = self.db.execute("SELECT definition FROM user_strategies WHERE id = ?", [strategy_id])
        return json.loads(rows[0][0]) if rows else None

    def insert(self, raw: dict, now: datetime | None = None) -> None:
        now = now or datetime.now()
        self.db.execute(
            "INSERT INTO user_strategies VALUES (?, ?, ?, ?, ?, ?)",
            [raw["id"], raw["name"], raw["version"], _dump(raw), now, now],
        )

    def update(self, raw: dict, now: datetime | None = None) -> None:
        self.db.execute(
            "UPDATE user_strategies SET name = ?, version = ?, definition = ?, updated_at = ? "
            "WHERE id = ?",
            [raw["name"], raw["version"], _dump(raw), now or datetime.now(), raw["id"]],
        )

    def delete(self, strategy_id: str) -> bool:
        if self.get(strategy_id) is None:
            return False
        self.db.execute("DELETE FROM user_strategies WHERE id = ?", [strategy_id])
        return True


def _dump(raw: dict) -> str:
    return json.dumps(raw, ensure_ascii=False)
