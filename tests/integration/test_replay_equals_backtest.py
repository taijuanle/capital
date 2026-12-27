"""重放和回测用同一套成交规则和成本（FR-026）：把回测的订单按日期手动下给重放，成交逐笔相同。"""

from datetime import date

import pytest

from backend.api import replay_service as svc
from backend.api.backtest_service import BacktestRequest, prepare, run_engine
from backend.config import get_config
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.replays import ReplayStore
from backend.storage.runs import RunStore
from backend.storage.serialize import fill_rows, money

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def env():
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    db = Database(":memory:")
    yield get_config(), repo, ReplayStore(db), RunStore(db)
    db.close()


def intent_of(o) -> dict:
    return {
        "side": o.side.value,
        "order_type": o.order_type.value,
        "quantity": {"kind": o.quantity_spec.kind.value, "value": str(o.quantity_spec.value)},
        "limit_price": str(o.limit_price) if o.limit_price else None,
        "valid_days": o.valid_days,
        "reason": o.reason,
    }


def key(f: dict) -> tuple:
    return (f["date"], f["side"], f["price"], f["quantity"], f["fees"]["total"])


@pytest.mark.parametrize("strategy_id", ["builtin.ma_cross", "builtin.rsi"])
def test_manual_orders_fill_exactly_like_backtest(env, strategy_id):
    cfg, repo, store, runs = env
    start, end = date(2021, 2, 18), date(2022, 12, 30)
    s = prepare(BacktestRequest("600519.SH", strategy_id, start, end), cfg, repo)
    _, r = run_engine(s, cfg)
    assert r.fills, "回测应当有成交"
    by_day: dict[date, list] = {}
    for o in r.orders:
        by_day.setdefault(o.created_on, []).append(o)

    # 回测在首日开盘前就能下单（相当于前一天收盘后），重放从前一个交易日开始才对得上
    prev = s.data.dates[s.data.index_of(start) - 1]
    st = svc.create(
        cfg,
        repo,
        store,
        symbol="600519.SH",
        start=prev,
        random_start=False,
        blind=False,
        compare_strategy_id=None,
        initial_cash=s.req.initial_cash,
    )
    sid = st["session_id"]
    today = date.fromisoformat(st["today"]["date"])
    while True:
        for o in by_day.get(today, []):
            svc.place_order(cfg, repo, store, sid, intent_of(o), True)
        if today >= end:
            break
        out = svc.advance(cfg, repo, store, runs, sid, "DAY", None)
        today = date.fromisoformat(out["state"]["today"]["date"])

    got = svc.get(cfg, repo, store, sid)
    assert [key(f) for f in got["fills"]] == [key(f) for f in fill_rows(r.fills)]
    cash_at_end = next(x.cash for x in r.snapshots if x.date == end)
    assert got["account"]["cash"] == money(cash_at_end)
