"""DuckDB 连接与表结构（data-model.md 第 6 节）。只在本机，单进程使用。"""

from __future__ import annotations

import threading
from pathlib import Path

import duckdb

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id VARCHAR PRIMARY KEY,
        kind VARCHAR NOT NULL,
        created_at TIMESTAMP NOT NULL,
        symbol VARCHAR,
        start_date DATE,
        end_date DATE,
        strategy_id VARCHAR,
        strategy_name VARCHAR,
        request JSON NOT NULL,
        strategy_snapshot JSON,
        config_snapshot JSON NOT NULL,
        data_version JSON NOT NULL,
        engine_version VARCHAR NOT NULL,
        result JSON NOT NULL,
        parent_id VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS replay_sessions (
        session_id VARCHAR PRIMARY KEY,
        created_at TIMESTAMP NOT NULL,
        symbol VARCHAR NOT NULL,
        start_date DATE NOT NULL,
        today_date DATE NOT NULL,
        end_date DATE NOT NULL,
        blind BOOLEAN NOT NULL,
        compare_strategy_id VARCHAR NOT NULL,
        initial_cash VARCHAR NOT NULL,
        seed BIGINT,
        status VARCHAR NOT NULL,
        events JSON NOT NULL,
        journal JSON NOT NULL,
        run_id VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS data_checks (
        symbol VARCHAR NOT NULL,
        checked_at TIMESTAMP NOT NULL,
        "check" VARCHAR NOT NULL,
        date DATE NOT NULL,
        detail JSON NOT NULL,
        severity VARCHAR NOT NULL,
        explanation VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS data_check_runs (
        symbol VARCHAR PRIMARY KEY,
        checked_at TIMESTAMP NOT NULL,
        verify_source VARCHAR,
        verify_note VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_strategies (
        id VARCHAR PRIMARY KEY,
        name VARCHAR NOT NULL,
        version INTEGER NOT NULL,
        definition JSON NOT NULL,
        created_at TIMESTAMP NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
]


class Database:
    """一个连接加一把锁；DuckDB 的同一连接不能被多个线程同时使用。"""

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(path))
        self.lock = threading.Lock()
        with self.lock:
            for stmt in SCHEMA:
                self.con.execute(stmt)

    def execute(self, sql: str, params: list | tuple = ()):
        with self.lock:
            return self.con.execute(sql, params).fetchall()

    def close(self) -> None:
        self.con.close()
