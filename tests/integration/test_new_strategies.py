"""SC-007：宁德时代上跑 MACD、布林带、RSRS，抽查成交：信号日的指标满足说明页的条件，
成交在信号日的下一个交易日；RSRS 的结果说明写明信号起始日。"""

from datetime import date

import pytest

from backend.api.backtest_service import BacktestRequest, prepare, run_engine
from backend.config import get_config
from backend.data.repository import Repository
from backend.engine.constants import Side
from backend.strategies.indicators import IndicatorInput, compute

pytestmark = pytest.mark.data

SYMBOL = "300750.SZ"


@pytest.fixture(scope="module")
def env():
    repo = Repository()
    if not repo.has(SYMBOL, "CN"):
        pytest.skip("本地没有宁德时代的数据")
    return get_config(), repo


def run(env, strategy_id):
    cfg, repo = env
    s = prepare(BacktestRequest(SYMBOL, strategy_id, date(2018, 6, 1)), cfg, repo)
    _, r = run_engine(s, cfg)
    return s, r


def samples(s, r):
    """首、中、末三笔成交，各带信号日的历史视图。"""
    fills = r.fills
    assert len(fills) >= 6
    orders = {o.order_id: o for o in r.orders}
    dates = s.data.dates
    out = []
    for f in (fills[0], fills[len(fills) // 2], fills[-1]):
        signal = orders[f.order_id].created_on
        assert f.date == dates[dates.index(signal) + 1], f"{f.date} 不是 {signal} 的下一个交易日"
        out.append((f, IndicatorInput(s.data.view_at(signal))))
    return out


def test_macd(env):
    s, r = run(env, "builtin.macd")
    p = {"fast": 12, "slow": 26, "signal": 9}
    for f, inp in samples(s, r):
        dif = compute("macd", inp, {**p, "line": "dif"})
        dea = compute("macd", inp, {**p, "line": "dea"})
        if f.side == Side.BUY:
            assert dif[-2] <= dea[-2] and dif[-1] > dea[-1], f.date
        else:
            assert dif[-1] < dea[-1], f.date


def test_bollinger(env):
    s, r = run(env, "builtin.bollinger")
    for f, inp in samples(s, r):
        close = inp.history.close_adj[-1]
        if f.side == Side.BUY:
            assert close < compute("bollinger", inp, {"band": "lower"})[-1], f.date
        else:
            assert close > compute("bollinger", inp, {"band": "middle"})[-1], f.date


def test_rsrs(env):
    s, r = run(env, "builtin.rsrs")
    for f, inp in samples(s, r):
        z = compute("rsrs", inp)[-1]
        assert z > 0.7 if f.side == Side.BUY else z < -0.7, f.date
    first_ready = [n for n in s.notes if "阻力支撑相对强度" in n]
    assert len(first_ready) == 1 and "此前不会产生买入信号" in first_ready[0]
    ready = date.fromisoformat(first_ready[0].split("从 ")[1][:10])
    # 上市后 18 + 600 − 1 个交易日才有第一个标准分
    assert ready == s.data.dates[617 - 1]
    assert r.fills[0].date > ready
