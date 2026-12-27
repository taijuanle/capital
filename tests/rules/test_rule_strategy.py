"""规则策略的行为：建仓、按顺序分批卖出、止损单、回落止盈、定投每月一次。"""

from datetime import date
from decimal import Decimal

from backend.engine.constants import OrderType, Side
from backend.strategies.catalog import load
from backend.strategies.definition import resolve
from backend.strategies.rule_strategy import RuleStrategy
from tests.conftest import load_fixture
from tests.rules.helpers import make_engine

D = Decimal


def run(defn, fixture="cn_600519_2024_q1", symbol="600519.SH", **kw):
    data = load_fixture(fixture, symbol)
    eng = make_engine(data, symbol, {}, **kw)
    eng.source = RuleStrategy(defn)
    return eng, eng.run()


def test_buy_hold_strategy_equals_buy_hold_reference():
    _, r = run(load("builtin.buy_hold"))
    assert len(r.fills) == 1 and r.fills[0].date == date(2024, 1, 2)
    assert all(s.equity == s.buy_hold_equity for s in r.snapshots)


def test_ma_cross_buys_when_fast_above_slow_and_sells_when_below():
    _, r = run(load("builtin.ma_cross", {"fast": 3, "slow": 10}))
    sides = [f.side for f in r.fills]
    assert sides[0] == Side.BUY
    assert sides == [Side.BUY, Side.SELL] * (len(sides) // 2) + [Side.BUY] * (len(sides) % 2)
    assert all(f.reason for f in r.fills)


def _raw(**kw):
    d = {
        "id": "user.t",
        "name": "测试",
        "origin": "USER",
        "entry": {},
        "sizing": {"kind": "SHARES", "value": 200},
    }
    d.update(kw)
    return d


def test_exit_steps_trigger_in_order_once_each():
    # 第 1 步：持有即卖一半；第 2 步：再卖剩下全部
    raw = _raw(
        exit=[
            {
                "when": {"indicator": "close", "op": ">", "value": 0},
                "sell": {"kind": "POSITION_PERCENT", "value": 0.5},
            },
            {
                "when": {"indicator": "close", "op": ">", "value": 0},
                "sell": {"kind": "POSITION_PERCENT", "value": 1.0},
            },
        ]
    )
    eng, r = run(resolve(raw), end=date(2024, 1, 10), initial_cash="1000000")
    sells = [f.quantity for f in r.fills if f.side == Side.SELL]
    assert sells[:2] == [100, 100]
    assert [o.reason for o in r.orders if o.side == Side.SELL][:2] == ["卖出第 1 步", "卖出第 2 步"]


def test_keep_base_position_limits_sells():
    raw = _raw(
        exit=[
            {
                "when": {"indicator": "close", "op": ">", "value": 0},
                "sell": {"kind": "POSITION_PERCENT", "value": 1.0},
            }
        ],
        keep_base_position=0.5,
        sizing={"kind": "SHARES", "value": 200},
    )
    _, r = run(resolve(raw), end=date(2024, 1, 10), initial_cash="1000000")
    assert [f.quantity for f in r.fills if f.side == Side.SELL] == [100]
    assert r.final_quantity == 100


def test_sell_below_one_lot_blocked_once_not_every_day():
    raw = _raw(
        exit=[
            {
                "when": {"indicator": "close", "op": ">", "value": 0},
                "sell": {"kind": "POSITION_PERCENT", "value": 0.5},
            }
        ],
        sizing={"kind": "SHARES", "value": 100},
    )
    _, r = run(resolve(raw), end=date(2024, 1, 10))
    assert [b.reason.value for b in r.blocked] == ["LESS_THAN_LOT"]


def test_stop_loss_order_placed_at_cost_minus_pct():
    raw = _raw(stop_loss={"value": 0.1}, sizing={"kind": "SHARES", "value": 100})
    _, r = run(resolve(raw), end=date(2024, 1, 5))
    stops = [o for o in r.orders if o.order_type == OrderType.STOP]
    assert stops
    buy = r.fills[0]
    cost = (buy.price * 100 + buy.fees.total) / 100
    assert stops[0].stop_price == (cost * D("0.9")).quantize(D("0.01"))


def test_dca_buys_once_a_month():
    _, r = run(load("builtin.dca", {"monthly_pct": 0.3}), initial_cash="2000000")
    months = [(f.date.year, f.date.month) for f in r.fills]
    assert len(months) == len(set(months))
    assert len(months) == 3  # 2024 年 1、2、3 月
