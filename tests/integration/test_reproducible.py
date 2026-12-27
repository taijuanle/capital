"""复现（SC-009）：同一条运行记录打开 10 次完全一致；数据没变时重算结果相同。

走真实接口和本机数据；数据库用临时文件，验证关掉再打开后读出的结果也不变。
"""

import copy

import pytest
from fastapi.testclient import TestClient

from backend.api import deps, strategy_source
from backend.api.main import app
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.runs import RunStore
from backend.storage.strategies import UserStrategyStore

pytestmark = pytest.mark.data

BODY = {"symbol": "600519.SH", "strategy_id": "tpl.my_method", "start": "2018-01-02"}


@pytest.fixture
def env(tmp_path):
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地缺少 600519.SH 的数据")
    state = {"db": Database(tmp_path / "runs.duckdb")}
    app.dependency_overrides[deps.repository] = lambda: repo
    app.dependency_overrides[deps.run_store] = lambda: RunStore(state["db"])
    strategy_source.use_store(UserStrategyStore(state["db"]))

    def reopen():
        state["db"].close()
        state["db"] = Database(tmp_path / "runs.duckdb")
        strategy_source.use_store(UserStrategyStore(state["db"]))

    yield TestClient(app), reopen
    app.dependency_overrides.clear()
    strategy_source.use_store(None)
    state["db"].close()


def test_same_record_opened_ten_times(env):
    client, reopen = env
    created = client.post("/api/backtests", json=BODY)
    assert created.status_code == 200, created.text
    first = created.json()
    assert first["result"]["fills"], "这段区间应当有成交，否则比较没有意义"

    reopen()
    opened = [client.get(f"/api/runs/{first['run_id']}").json() for _ in range(10)]
    assert all(o == opened[0] for o in opened)
    assert opened[0]["result"] == first["result"]
    assert opened[0]["request"] == first["request"]


def test_rerun_with_unchanged_data_gives_same_result(env):
    client, _ = env
    first = client.post("/api/backtests", json=BODY).json()
    again = client.post(f"/api/runs/{first['run_id']}/rerun").json()
    assert again["data_changed"] is False
    assert again["run_id"] != first["run_id"]
    assert again["result"] == first["result"]


def test_rerun_uses_saved_rule_after_it_is_deleted(env):
    client, _ = env
    raw = copy.deepcopy(client.get("/api/strategies/tpl.my_method").json()["definition"])
    raw["name"] = "复现用"
    raw["exit"][0]["sell"]["value"] = 0.5
    sid = client.post("/api/strategies", json=raw).json()["id"]
    first = client.post("/api/backtests", json=BODY | {"strategy_id": sid}).json()
    assert client.delete(f"/api/strategies/{sid}").status_code == 204

    again = client.post(f"/api/runs/{first['run_id']}/rerun")
    assert again.status_code == 200, again.text
    assert again.json()["result"] == first["result"]
