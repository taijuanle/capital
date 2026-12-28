"""历史重放接口（contracts/rest-api.md“历史重放”）。夹具：茅台 2024-01-02 至 2024-03-29。"""

import json
import re
from datetime import date

import pytest

ISO = re.compile(r"\d{4}-\d{2}-\d{2}")

BUY = {
    "side": "BUY",
    "order_type": "MARKET_OPEN",
    "quantity": {"kind": "TARGET_PERCENT", "value": "0.9"},
}
SELL_ALL = {
    "side": "SELL",
    "order_type": "MARKET_OPEN",
    "quantity": {"kind": "POSITION_PERCENT", "value": "1"},
}


def create(client, **kw):
    body = {"symbol": "600519.SH", "start": "2024-01-02"} | kw
    r = client.post("/api/replays", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def dates_in(x) -> list[date]:
    return [date.fromisoformat(s) for s in ISO.findall(json.dumps(x, ensure_ascii=False))]


def test_create_and_get(client):
    st = create(client)
    assert st["status"] == "ACTIVE"
    assert st["today"] == {"t": 1, "date": "2024-01-02"}
    assert st["symbol"] == "600519.SH" and st["name"]
    assert st["account"]["cash"] == "300000.00"
    assert st["bars"][-1]["date"] == "2024-01-02"
    assert max(dates_in(st)) == date(2024, 1, 2)
    again = client.get(f"/api/replays/{st['session_id']}").json()
    assert again == st
    listed = client.get("/api/replays").json()
    assert listed[0]["session_id"] == st["session_id"]


def test_max_buy_quantity_includes_slippage_and_fees(client):
    acct = create(client)["account"]
    q, p = acct["max_buy_quantity"], float(acct["max_buy_price"])
    # 估计成交价 = 收盘价加 0.05% 滑点后按分向上取整
    assert p == pytest.approx(float(acct["close"]) * 1.0005, abs=0.01)
    assert q > 0 and q % 100 == 0
    assert q * p <= 300000 < (q + 100) * p


def test_create_errors(client):
    assert client.post("/api/replays", json={"symbol": "600519.SH"}).status_code == 400
    r = client.post("/api/replays", json={"symbol": "XXXX", "start": "2024-01-02"})
    assert r.status_code == 404
    r = client.post("/api/replays", json={"symbol": "600519.SH", "random": True})
    assert r.status_code == 400 and r.json()["error"]["code"] == "NO_DATA_IN_RANGE"
    r = client.post("/api/replays", json={"symbol": "600519.SH", "start": "2024-03-29"})
    assert r.json()["error"]["code"] == "NO_DATA_IN_RANGE"
    assert client.get("/api/replays/P-none").json()["error"]["code"] == "UNKNOWN_REPLAY"


def test_market_open_order_fills_next_open_with_fees(client):
    sid = create(client)["session_id"]
    r = client.post(f"/api/replays/{sid}/orders", json=BUY)
    assert r.status_code == 200
    assert r.json()["order"]["status"] == "SUBMITTED"
    out = client.post(f"/api/replays/{sid}/advance", json={"mode": "DAY"}).json()
    assert [b["date"] for b in out["bars"]] == ["2024-01-03"]
    (f,) = out["fills"]
    assert f["date"] == "2024-01-03" and f["quantity"] == 100
    # 开盘价 1681.11 加上滑点，和回测同样的成交规则
    assert float(f["price"]) == round(1681.11 + float(f["slippage_cost"]) / 100, 2)
    assert float(f["slippage_cost"]) > 0 and float(f["fees"]["total"]) > 0
    assert out["state"]["account"]["quantity"] == 100


def test_only_open_and_limit_orders(client):
    sid = create(client)["session_id"]
    stop = SELL_ALL | {"order_type": "STOP"}
    assert client.post(f"/api/replays/{sid}/orders", json=stop).status_code == 400


def test_loss_sell_needs_confirmation_with_reference(client):
    sid = create(client)["session_id"]
    client.post(f"/api/replays/{sid}/orders", json=BUY)
    client.post(f"/api/replays/{sid}/advance", json={"mode": "DAYS", "n": 5})
    st = client.get(f"/api/replays/{sid}").json()
    assert st["today"]["date"] == "2024-01-09"
    assert float(st["account"]["close"]) < float(st["account"]["avg_cost"])

    r = client.post(f"/api/replays/{sid}/orders", json=SELL_ALL)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "LOSS_SELL"
    ref = err["reference"]
    for k in ("similar_drawdowns", "after_120d", "after_250d", "data_until", "explanation"):
        assert k in ref
    assert date.fromisoformat(ref["data_until"]["date"]) < date(2024, 1, 9)

    r = client.post(f"/api/replays/{sid}/orders", json=SELL_ALL | {"confirm_loss": True})
    assert r.status_code == 200 and r.json()["order"]["side"] == "SELL"


def test_cancel_order(client):
    sid = create(client)["session_id"]
    limit = {
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": {"kind": "SHARES", "value": "100"},
        "limit_price": "1000",
        "valid_days": 20,
    }
    oid = client.post(f"/api/replays/{sid}/orders", json=limit).json()["order"]["order_id"]
    client.post(f"/api/replays/{sid}/advance", json={"mode": "DAY"})
    r = client.delete(f"/api/replays/{sid}/orders/{oid}")
    assert r.status_code == 200
    assert r.json()["orders"][0]["status"] == "CANCELLED"
    assert client.delete(f"/api/replays/{sid}/orders/{oid}").status_code == 404


def test_advance_modes(client):
    sid = create(client)["session_id"]
    r = client.post(f"/api/replays/{sid}/advance", json={"mode": "UNTIL_FILL"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "NO_OPEN_ORDERS"
    out = client.post(f"/api/replays/{sid}/advance", json={"mode": "DAYS", "n": 5}).json()
    assert len(out["bars"]) == 5 and out["state"]["today"]["t"] == 6

    limit = {
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": {"kind": "SHARES", "value": "100"},
        "limit_price": "1600",
        "valid_days": 30,
    }
    client.post(f"/api/replays/{sid}/orders", json=limit)
    out = client.post(f"/api/replays/{sid}/advance", json={"mode": "UNTIL_FILL"}).json()
    assert out["state"]["today"]["date"] == "2024-01-17"  # 当天最低价第一次低于 1600
    assert len(out["fills"]) == 1


def test_journal(client):
    sid = create(client)["session_id"]
    rows = client.post(f"/api/replays/{sid}/journal", json={"text": "先观察"}).json()
    assert rows == [{"date": "2024-01-02", "text": "先观察", "t": 1}]
    assert client.post(f"/api/replays/{sid}/journal", json={"text": ""}).status_code == 400


def test_finish_gives_three_way_comparison(client):
    sid = create(client)["session_id"]
    client.post(f"/api/replays/{sid}/orders", json=BUY)
    client.post(f"/api/replays/{sid}/advance", json={"mode": "DAYS", "n": 20})
    out = client.post(f"/api/replays/{sid}/finish").json()
    labels = [r["label"] for r in out["rows"]]
    assert labels[:2] == ["我的操作", "同期买入持有"] and labels[2].startswith("同期策略")
    assert out["diagnostics"]["summary"]
    assert out["reveal"]["symbol"] == "600519.SH"
    run = client.get(f"/api/runs/{out['run_id']}").json()
    assert run["kind"] == "REPLAY" and run["strategy_name"] == "手动重放"
    for table in ("fills", "equity", "rows"):
        r = client.get(f"/api/runs/{out['run_id']}/export", params={"table": table})
        assert r.status_code == 200, table
    rows = client.get(f"/api/runs/{out['run_id']}/export", params={"table": "rows"})
    assert len(rows.content.decode("utf-8-sig").strip().splitlines()) == 1 + len(out["rows"])

    assert client.post(f"/api/replays/{sid}/orders", json=BUY).status_code == 409
    assert client.post(f"/api/replays/{sid}/finish").json()["run_id"] == out["run_id"]
    assert client.get(f"/api/replays/{sid}").json()["status"] == "FINISHED"


def test_advance_to_last_day_finishes(client):
    sid = create(client, start="2024-03-20")["session_id"]
    out = client.post(f"/api/replays/{sid}/advance", json={"mode": "DAYS", "n": 50}).json()
    assert out["state"]["at_end"] and out["state"]["status"] == "FINISHED"
    assert out["finish"]["run_id"]


def test_blind_hides_identity_and_dates(client):
    st = create(client, blind=True)
    sid = st["session_id"]
    client.post(f"/api/replays/{sid}/orders", json=BUY)
    out = client.post(f"/api/replays/{sid}/advance", json={"mode": "DAYS", "n": 3}).json()
    client.post(f"/api/replays/{sid}/journal", json={"text": "盲测"})
    text = json.dumps([st, out, client.get(f"/api/replays/{sid}").json()], ensure_ascii=False)
    assert not ISO.search(text)
    assert "600519" not in text and "茅台" not in text
    assert st["symbol"] is None and st["today"] == {"t": 1, "date": None}
    done = client.post(f"/api/replays/{sid}/finish").json()
    assert done["reveal"] == {
        "symbol": "600519.SH",
        "name": done["reveal"]["name"],
        "start": "2024-01-02",
        "end": "2024-01-05",
    }
