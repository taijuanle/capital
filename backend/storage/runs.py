"""运行记录（表 runs）：保存策略快照、配置快照、数据版本和结果，用于原样读取和重算。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime

from backend.storage.db import Database


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    kind: str
    created_at: datetime
    symbol: str | None
    start: date | None
    end: date | None
    strategy_id: str | None
    strategy_name: str | None
    request: dict
    strategy_snapshot: dict | None
    config_snapshot: dict
    data_version: dict
    engine_version: str
    result: dict
    parent_id: str | None = None


def _dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)


class RunStore:
    def __init__(self, db: Database):
        self.db = db

    def save(self, r: RunRecord) -> None:
        self.db.execute(
            """
            INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                r.run_id,
                r.kind,
                r.created_at,
                r.symbol,
                r.start,
                r.end,
                r.strategy_id,
                r.strategy_name,
                _dumps(r.request),
                _dumps(r.strategy_snapshot) if r.strategy_snapshot is not None else None,
                _dumps(r.config_snapshot),
                _dumps(r.data_version),
                r.engine_version,
                _dumps(r.result),
                r.parent_id,
            ),
        )

    def get(self, run_id: str) -> RunRecord | None:
        rows = self.db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        if not rows:
            return None
        (
            rid,
            kind,
            created,
            symbol,
            start,
            end,
            sid,
            sname,
            req,
            snap,
            cfg,
            dv,
            ver,
            result,
            parent,
        ) = rows[0]
        return RunRecord(
            rid,
            kind,
            created,
            symbol,
            start,
            end,
            sid,
            sname,
            json.loads(req),
            json.loads(snap) if snap else None,
            json.loads(cfg),
            json.loads(dv),
            ver,
            json.loads(result),
            parent,
        )

    def list(
        self, kind: str | None = None, symbol: str | None = None, limit: int = 50
    ) -> list[dict]:
        where, params = [], []
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if symbol:
            where.append("symbol = ?")
            params.append(symbol)
        sql = (
            "SELECT run_id, kind, created_at, symbol, start_date, end_date, strategy_id,"
            " strategy_name, json_extract(result, '$.metrics.strategy') FROM runs"
        )
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        out = []
        for rid, kind_, created, sym, s, e, sid, sname, metrics in self.db.execute(sql, params):
            ms = {m["key"]: m["value"] for m in json.loads(metrics or "[]")}
            out.append(
                {
                    "run_id": rid,
                    "kind": kind_,
                    "created_at": created.isoformat(timespec="seconds"),
                    "symbol": sym,
                    "start": s.isoformat() if s else None,
                    "end": e.isoformat() if e else None,
                    "strategy_id": sid,
                    "strategy_name": sname,
                    "total_return": ms.get("total_return"),
                    "vs_buy_hold": ms.get("vs_buy_hold"),
                    "max_drawdown": ms.get("max_drawdown"),
                }
            )
        return out
