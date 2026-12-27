"""契约测试共用：用夹具写一个临时的 data/clean 和内存数据库，不依赖本机已下载的数据。"""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.api import deps, strategy_source
from backend.api.main import app
from backend.data.clean import CleanResult
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.storage.checks import CheckStore
from backend.storage.db import Database
from backend.storage.replays import ReplayStore
from backend.storage.runs import RunStore
from backend.storage.strategies import UserStrategyStore
from tests.conftest import FIXTURES


def _read(name: str, kind: str, date_cols: tuple[str, ...]) -> pd.DataFrame:
    path = FIXTURES / f"{name}_{kind}.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    for col in date_cols:
        if col in df:
            df[col] = pd.to_datetime(df[col]).dt.date
    return df


@pytest.fixture
def client(tmp_path):
    repo = Repository(tmp_path / "clean")
    for symbol, market, name in (
        ("600519.SH", "CN", "cn_600519_2024_q1"),
        ("300750.SZ", "CN", "cn_300750_2018_06"),
        ("AAPL", "US", "us_aapl_2024_q1"),
    ):
        valuation = _read(name, "valuation", ("date",))
        repo.write(
            symbol,
            market,
            CleanResult(
                bars=_read(name, "bars", ("date", "downloaded_at")),
                actions=_read(name, "actions", ("ex_date", "downloaded_at")),
                valuation=valuation if not valuation.empty else None,
            ),
        )
    db = Database(":memory:")
    app.dependency_overrides[deps.repository] = lambda: repo
    app.dependency_overrides[deps.run_store] = lambda: RunStore(db)
    app.dependency_overrides[deps.replay_store] = lambda: ReplayStore(db)
    app.dependency_overrides[deps.check_store] = lambda: CheckStore(db)
    app.dependency_overrides[deps.raw_store] = lambda: RawStore(tmp_path / "raw")
    strategy_source.use_store(UserStrategyStore(db))
    yield TestClient(app)
    app.dependency_overrides.clear()
    strategy_source.use_store(None)
    db.close()
