"""contracts/rest-api.md“数据”一节。用夹具写一个临时的 data/clean，不依赖本机已下载的数据。"""

from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.data.clean import CleanResult
from backend.data.repository import Repository
from tests.conftest import FIXTURES


@pytest.fixture
def client(tmp_path):
    repo = Repository(tmp_path / "clean")
    bars = pd.read_csv(FIXTURES / "cn_600519_2024_q1_bars.csv")
    for col in ("date", "downloaded_at"):
        bars[col] = pd.to_datetime(bars[col]).dt.date
    repo.write("600519.SH", "CN", CleanResult(bars=bars, actions=pd.DataFrame()))
    app.dependency_overrides[deps.repository] = lambda: repo
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_stocks_lists_universe_and_benchmarks(client):
    rows = client.get("/api/stocks").json()
    assert len(rows) == 26
    mt = next(r for r in rows if r["symbol"] == "600519.SH")
    assert mt["status"] == "OK"
    assert mt["first_date"] == "2024-01-02"
    assert mt["source"] == "baostock"
    assert next(r for r in rows if r["symbol"] == "SPY")["role"] == "BENCHMARK"
    assert next(r for r in rows if r["symbol"] == "AAPL")["status"] == "UNAVAILABLE"


def test_bars_until_end(client):
    rows = client.get("/api/stocks/600519.SH/bars", params={"end": "2024-01-05"}).json()
    assert [r["date"] for r in rows] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert rows[1]["open"] == "1681.11"


def test_bars_after_for_stepping(client):
    rows = client.get(
        "/api/stocks/600519.SH/bars", params={"after": "2024-01-05", "limit": 1}
    ).json()
    assert [r["date"] for r in rows] == [date(2024, 1, 8).isoformat()]


def test_unknown_symbol_error_format(client):
    r = client.get("/api/stocks/XXXX/bars")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "UNKNOWN_SYMBOL"


def test_no_data_error(client):
    r = client.get("/api/stocks/AAPL/bars")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NO_DATA"
