"""性能（SC-005）：单只股票 6 年回测，从读数据到出结果不超过 5 秒。"""

import time
from datetime import date

import pytest

from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.config import get_config
from backend.data.repository import Repository

pytestmark = pytest.mark.data

LIMIT_SECONDS = 5.0


@pytest.mark.parametrize(
    ("symbol", "market", "strategy_id"),
    [
        ("600519.SH", "CN", "tpl.my_method"),
        ("300750.SZ", "CN", "builtin.ma_market_filter"),
        ("NVDA", "US", "tpl.my_method"),
    ],
)
def test_six_year_backtest_under_five_seconds(symbol, market, strategy_id):
    cfg, repo = get_config(), Repository()
    if not repo.has(symbol, market):
        pytest.skip(f"本地缺少 {symbol} 的数据")
    req = BacktestRequest(symbol, strategy_id, date(2020, 8, 3), date(2026, 7, 31), {}, None)
    t0 = time.perf_counter()
    _, result, _ = run_backtest(req, cfg, repo, None)
    elapsed = time.perf_counter() - t0
    assert result["equity"], "应当有逐日记录"
    assert elapsed < LIMIT_SECONDS, f"{symbol} {strategy_id} 用了 {elapsed:.2f} 秒"


def test_grid_within_budget():
    """v2 SC-001：100 个组合 60 秒内，即每个组合（三次引擎）不超过 0.6 秒；这里跑 25 个。"""
    from backend.api.robustness_service import plan_grid, run_grid

    cfg, repo = get_config(), Repository()
    if not repo.has("NVDA", "US"):
        pytest.skip("本地缺少 NVDA 的数据")
    axes = [
        {"param": "drawdown_entry", "from": 0.2, "to": 0.4, "step": 0.05},
        {"param": "drawdown_step", "from": 0.06, "to": 0.14, "step": 0.02},
    ]
    req = BacktestRequest("NVDA", "tpl.my_method", date(2020, 8, 3), date(2026, 7, 31), {}, None)
    plan = plan_grid(req, axes, cfg, repo)
    t0 = time.perf_counter()
    run_grid(plan, cfg, repo, None)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.6 * len(plan.cells), f"{len(plan.cells)} 个组合用了 {elapsed:.1f} 秒"
