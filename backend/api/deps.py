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


@lru_cache(maxsize=1)
def database() -> Database:
    return Database(DB_PATH)


def run_store() -> RunStore:
    return RunStore(database())


def replay_store() -> ReplayStore:
    return ReplayStore(database())


def check_store() -> CheckStore:
    return CheckStore(database())


def raw_store() -> RawStore:
    return RawStore()
