import threading
from functools import lru_cache

from backend.config import AppConfig, get_config
from backend.data.paths import DB_PATH
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.storage.checks import CheckStore
from backend.storage.db import Database
from backend.storage.replays import ReplayStore
from backend.storage.runs import RunStore


def config() -> AppConfig:
    return get_config()


@lru_cache(maxsize=1)
def repository() -> Repository:
    return Repository()


_db: Database | None = None
_db_lock = threading.Lock()


def database() -> Database:
    # 页面首次加载会同时发出多个请求；两个线程同时建表会冲突，所以只让一个线程打开
    global _db
    with _db_lock:
        if _db is None:
            _db = Database(DB_PATH)
        return _db


def run_store() -> RunStore:
    return RunStore(database())


def replay_store() -> ReplayStore:
    return ReplayStore(database())


def check_store() -> CheckStore:
    return CheckStore(database())


def raw_store() -> RawStore:
    return RawStore()
