"""contracts/rest-api.md“策略”一节：保存、修改、删除用户规则，以及“只会买不会卖”的确认流程。"""

import copy


def _copy(client, sid="tpl.my_method", name="我的方法 50%") -> dict:
    raw = copy.deepcopy(client.get(f"/api/strategies/{sid}").json()["definition"])
    raw["name"] = name
    return raw


def test_copy_template_save_and_backtest(client):
    raw = _copy(client)
    raw["exit"][0]["sell"]["value"] = 0.5
    r = client.post("/api/strategies", json=raw)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["id"].startswith("user.")
    assert (saved["origin"], saved["version"], saved["name"]) == ("USER", 1, "我的方法 50%")

    rows = client.get("/api/strategies").json()
    assert rows[-1]["id"] == saved["id"], "用户规则排在最后"
    one = client.get(f"/api/strategies/{saved['id']}").json()
    assert one["definition"]["exit"][0]["sell"]["value"] == 0.5

    body = {"symbol": "600519.SH", "strategy_id": saved["id"], "initial_cash": "1000000"}
    run = client.post("/api/backtests", json=body)
    assert run.status_code == 200, run.text
    assert run.json()["strategy_name"] == "我的方法 50%"


def test_no_exit_needs_confirm(client):
    raw = _copy(client) | {"exit": [], "trailing_take_profit": None}
    r = client.post("/api/strategies", json=raw)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "NO_EXIT"
    assert err["warnings"] == ["只会买不会卖：没有设置卖出、回落止盈或止损"]
    assert all(x["origin"] != "USER" for x in client.get("/api/strategies").json())

    r = client.post("/api/strategies", params={"confirm_no_exit": "true"}, json=raw)
    assert r.status_code == 201, r.text


def test_invalid_rule_rejected(client):
    raw = _copy(client)
    raw["fund_plan"]["tiers"] = 3
    r = client.post("/api/strategies", json=raw)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "INVALID_STRATEGY"


def test_update_bumps_version(client):
    sid = client.post("/api/strategies", json=_copy(client)).json()["id"]
    raw = client.get(f"/api/strategies/{sid}").json()["definition"]
    raw["name"] = "改过的名字"
    r = client.put(f"/api/strategies/{sid}", json=raw)
    assert r.status_code == 200, r.text
    assert (r.json()["version"], r.json()["name"]) == (2, "改过的名字")
    assert client.get(f"/api/strategies/{sid}").json()["definition"]["version"] == 2


def test_update_no_exit_needs_confirm(client):
    sid = client.post("/api/strategies", json=_copy(client)).json()["id"]
    raw = _copy(client) | {"exit": [], "trailing_take_profit": None}
    assert client.put(f"/api/strategies/{sid}", json=raw).status_code == 409
    r = client.put(f"/api/strategies/{sid}", params={"confirm_no_exit": True}, json=raw)
    assert r.status_code == 200


def test_delete_user_rule(client):
    sid = client.post("/api/strategies", json=_copy(client)).json()["id"]
    assert client.delete(f"/api/strategies/{sid}").status_code == 204
    assert client.get(f"/api/strategies/{sid}").status_code == 404
    assert client.delete(f"/api/strategies/{sid}").status_code == 404


def test_builtins_are_read_only(client):
    for sid in ("tpl.my_method", "builtin.buy_hold"):
        assert client.delete(f"/api/strategies/{sid}").status_code == 403
        r = client.put(f"/api/strategies/{sid}", json=_copy(client))
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "READ_ONLY"


def test_unknown_strategy(client):
    assert client.put("/api/strategies/user.nope", json=_copy(client)).status_code == 404
    assert client.get("/api/strategies/user.nope").status_code == 404
