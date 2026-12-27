"""保留底仓：分批卖出卖到底仓为止；不再建仓（reentry=false）时卖空后不会再买。"""

from datetime import date

from backend.engine.constants import Side
from backend.strategies.definition import resolve
from backend.strategies.rule_strategy import RuleStrategy
from tests.conftest import load_fixture
from tests.rules.helpers import make_engine

ALWAYS = {"indicator": "close", "op": ">", "value": 0}


def run(raw, **kw):
    data = load_fixture("cn_600519_2024_q1", "600519.SH")
    eng = make_engine(data, "600519.SH", {}, initial_cash="3000000", **kw)
    eng.source = RuleStrategy(resolve(raw))
    return eng.run()


def raw(**kw):
    d = {
        "id": "user.base",
        "name": "底仓",
        "origin": "USER",
        "entry": {},
        "sizing": {"kind": "SHARES", "value": 1000},
        "exit": [
            {"when": ALWAYS, "sell": {"kind": "POSITION_PERCENT", "value": 0.5}},
            {"when": ALWAYS, "sell": {"kind": "POSITION_PERCENT", "value": 0.5}},
            {"when": ALWAYS, "sell": {"kind": "POSITION_PERCENT", "value": 1.0}},
        ],
    }
    d.update(kw)
    return d


def test_scale_out_stops_at_base_position():
    r = run(raw(keep_base_position=0.3), end=date(2024, 1, 31))
    sells = [f.quantity for f in r.fills if f.side == Side.SELL]
    # 1000 股：先卖 500；第二步 250 但只能卖到底仓 300 → 200；第三步没有可卖的
    assert sells == [500, 200]
    assert r.final_quantity == 300
    assert [f.side for f in r.fills].count(Side.BUY) == 1


def test_without_base_position_sells_everything_then_rebuys():
    r = run(raw(), end=date(2024, 1, 31))
    sides = [f.side for f in r.fills]
    assert sides[:4] == [Side.BUY, Side.SELL, Side.SELL, Side.SELL]
    assert sides.count(Side.BUY) > 1  # 卖空后无条件建仓，又买回来


def test_no_reentry_after_first_round():
    r = run(raw(reentry=False), end=date(2024, 1, 31))
    assert [f.side for f in r.fills] == [Side.BUY, Side.SELL, Side.SELL, Side.SELL]
    assert r.final_quantity == 0
