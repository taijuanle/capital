"""重放会话（表 replay_sessions，data-model.md ReplaySession）。

events 按发生顺序记下用户的每一次下单和撤单，连同当时的日期；
从起点重新推进并按原顺序重放这些操作，就能还原出完全相同的会话。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from backend.storage.db import Database

ACTIVE = "ACTIVE"
FINISHED = "FINISHED"


@dataclass
class ReplaySession:
    session_id: str
    created_at: datetime
    symbol: str
    start_date: date
    current_date: date
    end_date: date
    blind: bool
    compare_strategy_id: str
    initial_cash: Decimal
    seed: int | None = None
    status: str = ACTIVE
    events: list[dict] = field(default_factory=list)  # {date, type: ORDER|CANCEL, ...}
    journal: list[dict] = field(default_factory=list)  # {date, text}
    run_id: str | None = None


_COLUMNS = (
    "session_id, created_at, symbol, start_date, today_date, end_date, blind,"
    " compare_strategy_id, initial_cash, seed, status, events, journal, run_id"
)


class ReplayStore:
    def __init__(self, db: Database):
        self.db = db

    def save(self, s: ReplaySession) -> None:
        self.db.execute("DELETE FROM replay_sessions WHERE session_id = ?", (s.session_id,))
        marks = ", ".join("?" * 14)
        self.db.execute(
            f"INSERT INTO replay_sessions ({_COLUMNS}) VALUES ({marks})",
            (
                s.session_id,
                s.created_at,
                s.symbol,
                s.start_date,
                s.current_date,
                s.end_date,
                s.blind,
                s.compare_strategy_id,
                str(s.initial_cash),
                s.seed,
                s.status,
                json.dumps(s.events, ensure_ascii=False),
                json.dumps(s.journal, ensure_ascii=False),
                s.run_id,
            ),
        )

    def get(self, session_id: str) -> ReplaySession | None:
        rows = self.db.execute(
            f"SELECT {_COLUMNS} FROM replay_sessions WHERE session_id = ?", (session_id,)
        )
        if not rows:
            return None
        r = rows[0]
        return ReplaySession(
            session_id=r[0],
            created_at=r[1],
            symbol=r[2],
            start_date=r[3],
            current_date=r[4],
            end_date=r[5],
            blind=r[6],
            compare_strategy_id=r[7],
            initial_cash=Decimal(r[8]),
            seed=r[9],
            status=r[10],
            events=json.loads(r[11]),
            journal=json.loads(r[12]),
            run_id=r[13],
        )

    def list(self, limit: int = 20) -> list[ReplaySession]:
        rows = self.db.execute(
            "SELECT session_id FROM replay_sessions ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        return [s for (sid,) in rows if (s := self.get(sid)) is not None]
