"""US2 检查点：茅台上跑“我的方法”，每轮最多 4 档，买入后现金不低于总资产 10%，
资金计划拦下的加仓出现在阻挡记录里。"""

from datetime import date
from decimal import Decimal

import pytest

from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.config import get_config
from backend.data.repository import Repository

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def result():
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    req = BacktestRequest("600519.SH", "tpl.my_method", date(2005, 1, 1))
    _, res, _ = run_backtest(req, get_config(), repo, None)
    return res


def test_at_most_four_tiers_per_round(result):
    rounds = result["fund_plan"]["rounds"]
    assert rounds
    assert all(len(r) <= 4 for r in rounds)
    assert any(len(r) == 4 for r in rounds)


def test_cash_after_each_buy_at_least_reserve(result):
    qty = {e["date"]: e["quantity"] for e in result["equity"]}
    for f in result["fills"]:
        if f["side"] != "BUY":
            continue
        cash = Decimal(f["cash_after"])
        equity = cash + Decimal(f["price"]) * qty[f["date"]]
        assert cash >= equity * Decimal("0.10"), f["date"]


def test_fund_plan_blocks_recorded(result):
    reasons = {b["reason"] for b in result["blocked"]}
    assert "FUND_PLAN_EXHAUSTED" in reasons
    assert result["fund_plan"]["blocked"]["FUND_PLAN_EXHAUSTED"] >= 1
