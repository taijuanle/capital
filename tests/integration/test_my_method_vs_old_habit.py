"""SC-008：茅台上跑“我的方法”和“我的旧习惯”，诊断能指出卖飞、资金不足的具体日期。"""

from datetime import date

import pytest

from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.config import get_config
from backend.data.repository import Repository

pytestmark = pytest.mark.data


def run(strategy_id: str) -> dict:
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    req = BacktestRequest("600519.SH", strategy_id, date(2005, 1, 1))
    return run_backtest(req, get_config(), repo, None)[1]


@pytest.mark.parametrize("strategy_id", ["tpl.my_method", "tpl.old_habit"])
def test_diagnostics_point_to_dates(strategy_id):
    res = run(strategy_id)
    s = res["diagnostics"]["summary"]
    sell_days = {f["date"] for f in res["fills"] if f["side"] == "SELL"}
    assert s["sold_early"]["value"] == len(s["sold_early"]["dates"]) > 0
    assert set(s["sold_early"]["dates"]) <= sell_days
    assert s["no_money"]["value"] == len(s["no_money"]["dates"]) > 0
    blocked_days = {b["date"] for b in res["blocked"]}
    assert set(s["no_money"]["dates"]) <= blocked_days
    assert len(res["diagnostics"]["sells"]) == len(sell_days) or res["diagnostics"]["sells"]


def test_old_habit_sells_earlier_than_my_method():
    mine = run("tpl.my_method")["diagnostics"]["summary"]
    old = run("tpl.old_habit")["diagnostics"]["summary"]
    # 旧习惯盈利 10% 就开始卖，卖飞的次数更多
    assert old["sold_early"]["value"] > mine["sold_early"]["value"]
