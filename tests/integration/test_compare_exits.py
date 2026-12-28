"""卖出规则对比：买入规则固定，各种卖出规则的买入成交完全相同；资金分档对比按档数生效。"""

from datetime import date

import pytest

from backend.api.backtest_service import BacktestRequest
from backend.api.compare_service import compare_exits, compare_tiers
from backend.config import get_config
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.runs import RunStore

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def env():
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    db = Database(":memory:")
    yield get_config(), repo, RunStore(db)
    db.close()


def buys(store: RunStore, run_id: str) -> list[tuple]:
    fills = store.get(run_id).result["fills"]
    return [(f["date"], f["price"], f["quantity"]) for f in fills if f["side"] == "BUY"]


def test_buys_identical_across_exit_rules(env):
    cfg, repo, store = env
    req = BacktestRequest("600519.SH", "tpl.my_method", date(2005, 1, 1))
    out = compare_exits(req, ["fixed_10", "scale_out", "trailing", "hold"], cfg, repo, store)
    rows = out["rows"]
    assert [r["variant"] for r in rows] == ["fixed_10", "scale_out", "trailing", "hold"]
    first = buys(store, rows[0]["run_id"])
    assert len(first) == out["fixed_buys"] > 0
    for r in rows[1:]:
        assert buys(store, r["run_id"]) == first
    # 卖出规则不同，结果应当不同；一直不卖时没有卖出
    assert all(r["sell_count"] > 0 for r in rows[:-1])
    assert rows[-1]["sell_count"] == 0
    returns = {r["vs_buy_hold"] for r in rows}
    assert len(returns) == len(rows)
    assert out["bias_warning"]
    parent = store.get(out["parent_run_id"])
    assert parent.kind == "COMPARE"


def test_valuation_exit_skipped_without_valuation(env):
    cfg, repo, store = env
    if not repo.has("TSM", "US"):
        pytest.skip("本地没有 TSM 的数据")
    req = BacktestRequest("TSM", "tpl.my_method", date(2015, 1, 1))
    out = compare_exits(req, ["valuation_high", "fixed_30"], cfg, repo, None)
    assert [r["variant"] for r in out["rows"]] == ["fixed_30"]
    assert out["skipped"] and "新台币" in out["skipped"][0]


def test_valuation_exit_runs_for_us_with_valuation(env):
    cfg, repo, store = env
    if not repo.load("AAPL", "US").has_valuation("pe_ttm"):
        pytest.skip("本地没有 AAPL 的估值数据")
    req = BacktestRequest("AAPL", "tpl.my_method", date(2015, 1, 1))
    out = compare_exits(req, ["valuation_high", "fixed_30"], cfg, repo, None)
    assert [r["variant"] for r in out["rows"]] == ["valuation_high", "fixed_30"]
    assert not out["skipped"]


def test_tiers_comparison_uses_requested_tier_counts(env):
    cfg, repo, store = env
    req = BacktestRequest("600519.SH", "tpl.low_scale_in", date(2005, 1, 1))
    out = compare_tiers(req, [1, 3, 5], cfg, repo, store)
    assert [r["label"] for r in out["rows"]] == ["一次买满", "分 3 档买入", "分 5 档买入"]
    for r in out["rows"]:
        fp = store.get(r["run_id"]).result["fund_plan"]
        assert fp["tiers"] == r["tiers"]
        assert all(len(x) <= r["tiers"] for x in fp["rounds"])
