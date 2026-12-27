"""数据检查结果（表 data_checks，data-model.md DataCheckResult）。每只股票只保留最近一次检查。

data_check_runs 记每只股票最近一次检查的时间和校验源情况，没有问题的股票也有一行。
"""

from __future__ import annotations

import json
from datetime import datetime

from backend.storage.db import Database

_SELECT = 'SELECT symbol, checked_at, "check", date, detail, severity, explanation FROM data_checks'


class CheckStore:
    def __init__(self, db: Database):
        self.db = db

    def replace(
        self,
        symbol: str,
        results: list[dict],
        checked_at: datetime,
        verify_source: str | None = None,
        verify_note: str | None = None,
    ) -> None:
        with self.db.lock:
            con = self.db.con
            con.execute("BEGIN")
            try:
                con.execute("DELETE FROM data_checks WHERE symbol = ?", [symbol])
                con.execute("DELETE FROM data_check_runs WHERE symbol = ?", [symbol])
                for r in results:
                    con.execute(
                        "INSERT INTO data_checks VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [
                            symbol,
                            checked_at,
                            r["check"],
                            r["date"],
                            json.dumps(r["detail"], ensure_ascii=False),
                            r["severity"],
                            r.get("explanation"),
                        ],
                    )
                con.execute(
                    "INSERT INTO data_check_runs VALUES (?, ?, ?, ?)",
                    [symbol, checked_at, verify_source, verify_note],
                )
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

    def for_symbol(self, symbol: str) -> list[dict]:
        rows = self.db.execute(_SELECT + ' WHERE symbol = ? ORDER BY date, "check"', [symbol])
        return [_row(r) for r in rows]

    def all(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for r in self.db.execute(_SELECT + ' ORDER BY symbol, date, "check"'):
            out.setdefault(r[0], []).append(_row(r))
        return out

    def runs(self) -> dict[str, dict]:
        rows = self.db.execute(
            "SELECT symbol, checked_at, verify_source, verify_note FROM data_check_runs"
        )
        return {
            r[0]: {
                "checked_at": r[1].isoformat(timespec="seconds"),
                "verify_source": r[2],
                "verify_note": r[3],
            }
            for r in rows
        }


def _row(r) -> dict:
    return {
        "symbol": r[0],
        "checked_at": r[1].isoformat(timespec="seconds"),
        "check": r[2],
        "date": r[3].isoformat(),
        "detail": json.loads(r[4]),
        "severity": r[5],
        "explanation": r[6],
    }
