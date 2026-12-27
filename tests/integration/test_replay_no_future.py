"""历史重放不泄露未来（FR-022）；盲测时不返回股票代码、名称和真实日期（FR-025）。"""

import json
import re
from datetime import date

import pytest

from backend.api import replay_service as svc
from backend.config import get_config
from backend.data.repository import Repository
from backend.storage.db import Database
from backend.storage.replays import ReplayStore
from backend.storage.runs import RunStore

pytestmark = pytest.mark.data

ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


@pytest.fixture(scope="module")
def env():
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    db = Database(":memory:")
    yield get_config(), repo, ReplayStore(db), RunStore(db)
    db.close()


def all_dates(x) -> list[date]:
    return [date.fromisoformat(s) for s in ISO.findall(json.dumps(x, ensure_ascii=False))]


BUY = {
    "side": "BUY",
    "order_type": "MARKET_OPEN",
    "quantity": {"kind": "TARGET_PERCENT", "value": "0.9"},  # 茅台一手约 25 万
}
SELL_ALL = {
    "side": "SELL",
    "order_type": "MARKET_OPEN",
    "quantity": {"kind": "POSITION_PERCENT", "value": "1"},
}


def test_every_response_stops_at_today(env):
    cfg, repo, store, runs = env
    st = svc.create(
        cfg,
        repo,
        store,
        symbol="600519.SH",
        start=date(2021, 2, 18),
        random_start=False,
        blind=False,
        compare_strategy_id=None,
        initial_cash=None,
    )
    sid = st["session_id"]
    assert st["today"]["date"] == "2021-02-18"
    assert max(all_dates(st)) == date(2021, 2, 18)

    svc.place_order(cfg, repo, store, sid, BUY, False)
    out = svc.advance(cfg, repo, store, runs, sid, "DAY", None)
    today = date.fromisoformat(out["state"]["today"]["date"])
    assert len(out["state"]["fills"]) == 1
    assert max(all_dates(out)) == today

    svc.journal(cfg, repo, store, sid, "跌了不少，先买一半")
    for _ in range(3):
        out = svc.advance(cfg, repo, store, runs, sid, "DAYS", 20)
        today = date.fromisoformat(out["state"]["today"]["date"])
        assert max(all_dates(out)) == today
        full = svc.get(cfg, repo, store, sid)
        assert max(all_dates(full)) == today
        assert full["bars"][-1]["date"] == today.isoformat()

    # 2021-02-19 高位买入，之后一路下跌：卖出会亏损，先返回历史参考，所用数据早于今天
    with pytest.raises(svc.ApiError) as e:
        svc.place_order(cfg, repo, store, sid, SELL_ALL, False)
    assert e.value.status == 409
    ref = e.value.extra["reference"]
    assert date.fromisoformat(ref["data_until"]["date"]) < today
    assert all(d < today for d in all_dates(ref))
    assert not any(o["side"] == "SELL" for o in svc.get(cfg, repo, store, sid)["orders"])
    svc.place_order(cfg, repo, store, sid, SELL_ALL, True)


def test_blind_hides_symbol_name_and_dates(env):
    cfg, repo, store, runs = env
    st = svc.create(
        cfg,
        repo,
        store,
        symbol=None,
        start=None,
        random_start=True,
        blind=True,
        compare_strategy_id=None,
        initial_cash=None,
        seed=7,
    )
    sid = st["session_id"]
    assert st["symbol"] is None and st["name"] is None
    assert st["today"] == {"t": 1, "date": None}
    svc.place_order(cfg, repo, store, sid, BUY, False)
    out = svc.advance(cfg, repo, store, runs, sid, "DAYS", 10)
    svc.journal(cfg, repo, store, sid, "盲测第一笔")

    text = json.dumps(svc.get(cfg, repo, store, sid), ensure_ascii=False)
    text += json.dumps(out, ensure_ascii=False)
    assert not ISO.search(text)
    names = [(s.symbol, s.name) for s in cfg.universe.stocks]
    for symbol, name in names:
        assert symbol not in text and name not in text
    assert out["state"]["today"]["t"] == 11
    assert all(f["date"] is None and f["t"] >= 2 for f in out["state"]["fills"])

    done = svc.finish(cfg, repo, store, runs, sid)
    assert done["reveal"]["symbol"] in [s for s, _ in names]
    after = svc.get(cfg, repo, store, sid)
    assert after["status"] == "FINISHED" and after["symbol"] == done["reveal"]["symbol"]
    assert after["today"]["date"] == done["reveal"]["end"]


def test_same_seed_same_start(env):
    cfg, repo, store, _ = env
    kw = dict(
        start=None,
        random_start=True,
        blind=False,
        compare_strategy_id=None,
        initial_cash=None,
        seed=123,
    )
    a = svc.create(cfg, repo, store, symbol="600519.SH", **kw)
    b = svc.create(cfg, repo, store, symbol="600519.SH", **kw)
    assert a["seed"] == b["seed"] == 123
    assert a["start"] == b["start"]


def test_rebuilt_session_matches_live(env):
    """服务重启后按保存的操作顺序重放，结果和重启前一样。"""
    cfg, repo, store, runs = env
    st = svc.create(
        cfg,
        repo,
        store,
        symbol="600519.SH",
        start=date(2021, 2, 18),
        random_start=False,
        blind=False,
        compare_strategy_id=None,
        initial_cash=None,
    )
    sid = st["session_id"]
    svc.place_order(cfg, repo, store, sid, BUY, False)
    limit = {
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": {"kind": "SHARES", "value": "100"},
        "limit_price": "1.00",
        "valid_days": 30,
    }
    svc.advance(cfg, repo, store, runs, sid, "DAY", None)
    o = svc.place_order(cfg, repo, store, sid, limit, False)["order"]
    svc.advance(cfg, repo, store, runs, sid, "DAYS", 3)
    svc.cancel_order(cfg, repo, store, sid, o["order_id"])
    svc.advance(cfg, repo, store, runs, sid, "DAYS", 5)
    before = svc.get(cfg, repo, store, sid)
    svc._LIVE.pop(sid)
    after = svc.get(cfg, repo, store, sid)
    assert after == before
    assert [x["status"] for x in after["orders"]] == ["FILLED", "CANCELLED"]
