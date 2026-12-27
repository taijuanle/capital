from functools import lru_cache

from backend.config import AppConfig, get_config
from backend.data.repository import Repository


def config() -> AppConfig:
    return get_config()


@lru_cache(maxsize=1)
def repository() -> Repository:
    return Repository()
