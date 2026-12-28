"""参数网格（spec.md US1、SC-002）：当前参数那一格与单独回测完全一致；前后两段各自独立回测。"""

from datetime import date

import pytest

from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.api.robustness_service import plan_grid, run_grid
from backend.config import get_config
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.runs import RunStore

pytestmark = pytest.mark.data

SYMBOL = "000858.SZ"
AXES = [
    {"param": "drawdown_entry", "from": 0.25, "to": 0.3, "step": 0.05},
    {"param": "drawdown_step", "from": 0.1, "to": 0.15, "step": 0.05},
]


@pytest.fixture(scope="module")
def env():
    repo = Repository()
    if not repo.has(SYMBOL, "CN"):
        pytest.skip("本地没有五粮液的数据")
    db = Database(":memory:")
    yield get_config(), repo, RunStore(db)
    db.close()


@pytest.fixture(scope="module")
def grid(env):
    cfg, repo, store = env
    req = BacktestRequest(SYMBOL, "tpl.my_method", date(2015, 1, 5), date(2024, 12, 31))
    plan = plan_grid(req, AXES, cfg, repo)
    progress = []
    out = run_grid(plan, cfg, repo, store, progress.append)
    return plan, out, progress


def _metric(result: dict, key: str):
    return next(m["value"] for m in result["metrics"]["strategy"] if m["key"] == key)


def test_current_cell_equals_standalone_backtest(env, grid):
    cfg, repo, _ = env
    plan, out, _ = grid
    rows = out["rows"]
    assert len(rows) == 4
    current = [r for r in rows if r["is_current"]]
    assert len(current) == 1
    assert current[0]["params"] == {"drawdown_entry": 0.3, "drawdown_step": 0.1}
    req = BacktestRequest(SYMBOL, "tpl.my_method", date(2015, 1, 5), date(2024, 12, 31))
    _, result, _ = run_backtest(req, cfg, repo, None)
    assert current[0]["total_return"] == _metric(result, "total_return")
    assert current[0]["vs_buy_hold"] == _metric(result, "vs_buy_hold")
    assert current[0]["max_drawdown"] == _metric(result, "max_drawdown")
    assert current[0]["round_trips"] == _metric(result, "rounds")
    assert current[0]["no_money"] == result["diagnostics"]["summary"]["no_money"]["value"]


def test_other_cells_equal_their_standalone_backtests(env, grid):
    cfg, repo, _ = env
    _, out, _ = grid
    row = next(r for r in out["rows"] if r["params"]["drawdown_entry"] == 0.25)
    req = BacktestRequest(
        SYMBOL, "tpl.my_method", date(2015, 1, 5), date(2024, 12, 31), row["params"]
    )
    _, result, _ = run_backtest(req, cfg, repo, None)
    assert row["vs_buy_hold"] == _metric(result, "vs_buy_hold")


def test_halves_are_independent_backtests(env, grid):
    cfg, repo, _ = env
    plan, out, _ = grid
    split = date.fromisoformat(out["halves"]["split_date"])
    days = [d for d in plan.setup.data.dates if date(2015, 1, 5) <= d <= date(2024, 12, 31)]
    assert split == days[len(days) // 2]
    row = next(r for r in out["rows"] if r["is_current"])
    first_end = days[len(days) // 2 - 1]
    req1 = BacktestRequest(SYMBOL, "tpl.my_method", days[0], first_end)
    req2 = BacktestRequest(SYMBOL, "tpl.my_method", split, days[-1])
    _, r1, _ = run_backtest(req1, cfg, repo, None)
    _, r2, _ = run_backtest(req2, cfg, repo, None)
    assert row["first_half"]["vs_buy_hold"] == _metric(r1, "vs_buy_hold")
    assert row["second_half"]["vs_buy_hold"] == _metric(r2, "vs_buy_hold")


def test_summary_yearly_and_record(env, grid):
    _, repo, store = env
    _, out, progress = grid
    assert progress[-1] == 4
    assert out["summary"]["count"] == 4
    assert out["bias_warning"]
    years = [y["year"] for y in out["yearly"]["rows"]]
    assert years == list(range(2015, 2025))
    assert out["neighbors"][0]["where"] == "当前"
    rec = store.get(out["run_id"])
    assert rec.kind == "ROBUSTNESS"
    assert rec.request["axes"][0]["values"] == [0.25, 0.3]
    assert rec.request["current"] == {"drawdown_entry": 0.3, "drawdown_step": 0.1}
    assert rec.result["rows"] == out["rows"]
