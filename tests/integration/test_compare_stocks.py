"""多股票、多策略对比（US5）：每只股票一行，上市晚于起始日的有标注，固定返回偏差提醒。"""

from datetime import date

import pytest

from backend.analysis.compare import BIAS_WARNING
from backend.api.compare_service import compare_stocks, compare_strategies
from backend.api.errors import ApiError
from backend.config import get_config
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.runs import RunStore

pytestmark = pytest.mark.data

START, END = date(2021, 6, 1), date(2022, 6, 30)


@pytest.fixture(scope="module")
def env():
    cfg, repo = get_config(), Repository()
    missing = [s.symbol for s in cfg.universe.stocks if not repo.has(s.symbol, s.market)]
    if missing:
        pytest.skip(f"本地缺少 {missing} 的数据")
    db = Database(":memory:")
    yield cfg, repo, RunStore(db)
    db.close()


@pytest.fixture(scope="module")
def all_cn(env):
    cfg, repo, store = env
    return compare_stocks("ALL_CN", "tpl.my_method", START, END, None, cfg, repo, store)


def test_one_row_per_cn_stock(env, all_cn):
    cfg, _, _ = env
    cn = [s.symbol for s in cfg.universe.stocks if s.market == "CN"]
    assert [r["symbol"] for r in all_cn["rows"]] == cn
    assert len(all_cn["rows"]) == 12
    for r in all_cn["rows"]:
        assert r["vs_buy_hold"] is not None
        assert {m["key"] for m in r["metrics"]} >= {"total_return", "max_drawdown", "sharpe"}


def test_late_listing_is_marked(all_cn):
    by = {r["symbol"]: r for r in all_cn["rows"]}
    cm = by["600941.SH"]  # 中国移动 2022-01-05 在 A 股上市
    assert cm["late_start"] is True
    assert cm["start_effective"] == "2022-01-05"
    assert any("起始日早于" in n for n in cm["notes"])
    mt = by["600519.SH"]
    assert mt["late_start"] is False
    assert mt["start_effective"] == "2021-06-01"


def test_bias_warning_and_saved(env, all_cn):
    _, _, store = env
    assert all_cn["bias_warning"] == BIAS_WARNING
    parent = store.get(all_cn["parent_run_id"])
    assert parent.kind == "COMPARE"
    assert parent.result["rows"] == all_cn["rows"]
    item = store.get(all_cn["rows"][0]["run_id"])
    assert item.kind == "COMPARE_ITEM" and item.parent_id == all_cn["parent_run_id"]
    assert set(parent.data_version) >= {r["symbol"] for r in all_cn["rows"]}


def test_explicit_symbols_keep_order(env):
    cfg, repo, store = env
    out = compare_stocks(
        ["AAPL", "600519.SH"], "builtin.buy_hold", START, END, None, cfg, repo, store
    )
    assert [r["symbol"] for r in out["rows"]] == ["AAPL", "600519.SH"]
    assert [r["market"] for r in out["rows"]] == ["US", "CN"]


def test_valuation_strategy_skips_stocks_without_valuation(env):
    cfg, repo, store = env
    out = compare_stocks(
        ["TSM", "600519.SH"], "tpl.valuation_low", START, END, None, cfg, repo, store
    )
    assert [r["symbol"] for r in out["rows"]] == ["600519.SH"]
    assert len(out["skipped"]) == 1 and out["skipped"][0].startswith("台积电")


def test_unknown_symbol_rejected(env):
    cfg, repo, store = env
    with pytest.raises(ApiError) as e:
        compare_stocks(["XXXX"], "tpl.my_method", START, END, None, cfg, repo, store)
    assert e.value.code == "UNKNOWN_SYMBOL"


def test_strategies_on_one_stock(env):
    cfg, repo, store = env
    ids = ["tpl.my_method", "tpl.old_habit", "builtin.buy_hold"]
    out = compare_strategies("600519.SH", ids, START, END, None, cfg, repo, store)
    assert [r["strategy_id"] for r in out["rows"]] == ids
    assert [r["label"] for r in out["rows"]] == [
        "我的方法（组合）",
        "我的旧习惯（对照）",
        "买入持有",
    ]
    assert out["bias_warning"] == BIAS_WARNING
    bh = out["rows"][2]
    assert bh["vs_buy_hold"] == pytest.approx(0, abs=1e-9)


def test_strategies_skip_out_of_scope(env):
    cfg, repo, store = env
    out = compare_strategies(
        "TSM", ["tpl.valuation_low", "tpl.my_method"], START, END, None, cfg, repo, store
    )
    assert [r["strategy_id"] for r in out["rows"]] == ["tpl.my_method"]
    assert len(out["skipped"]) == 1 and "估值低位建仓" in out["skipped"][0]
