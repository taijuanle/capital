"""contracts/rest-api.md“对比”一节：多策略、多股票、卖出规则、资金分档对比。"""

BODY = {"symbol": "600519.SH", "base_strategy_id": "tpl.crash_add", "initial_cash": "1000000"}
ROW_KEYS = {"run_id", "label", "metrics", "vs_buy_hold", "notes"}


def test_compare_exits(client):
    r = client.post("/api/compare/exits", json=BODY | {"exit_variants": ["fixed_10", "hold"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["parent_run_id"].startswith("R")
    assert out["bias_warning"]
    assert [x["label"] for x in out["rows"]] == ["涨 10% 全部卖出", "一直不卖，拿到结束"]
    assert all(ROW_KEYS <= set(x) for x in out["rows"])
    item = client.get(f"/api/runs/{out['rows'][0]['run_id']}").json()
    assert item["kind"] == "COMPARE_ITEM"


def test_compare_exits_unknown_variant(client):
    r = client.post("/api/compare/exits", json=BODY | {"exit_variants": ["nope"]})
    assert r.status_code == 400


def test_compare_tiers(client):
    r = client.post("/api/compare/tiers", json=BODY | {"tiers": [1, 3]})
    assert r.status_code == 200, r.text
    assert [x["label"] for x in r.json()["rows"]] == ["一次买满", "分 3 档买入"]


def test_compare_tiers_needs_fund_plan(client):
    body = BODY | {"base_strategy_id": "builtin.ma_cross"}
    r = client.post("/api/compare/tiers", json=body)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "NO_FUND_PLAN"


def test_compare_strategies(client):
    body = {
        "symbol": "600519.SH",
        "strategy_ids": ["builtin.buy_hold", "tpl.crash_add"],
        "start": "2024-01-02",
    }
    r = client.post("/api/compare/strategies", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert [x["strategy_id"] for x in out["rows"]] == body["strategy_ids"]
    assert all(ROW_KEYS <= set(x) for x in out["rows"])
    assert out["bias_warning"] and out["skipped"] == []
    assert client.get(f"/api/runs/{out['parent_run_id']}").json()["kind"] == "COMPARE"


def test_compare_strategies_needs_one(client):
    r = client.post("/api/compare/strategies", json={"symbol": "600519.SH", "strategy_ids": []})
    assert r.status_code == 400


def test_compare_stocks_skips_missing_data(client):
    body = {"symbols": ["600519.SH", "AAPL", "NVDA"], "strategy_id": "builtin.buy_hold"}
    r = client.post("/api/compare/stocks", json=body | {"start": "2024-01-02"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [x["symbol"] for x in out["rows"]] == ["600519.SH", "AAPL"]
    assert [x["late_start"] for x in out["rows"]] == [False, False]
    assert len(out["skipped"]) == 1 and "NVDA" in out["skipped"][0]
    parent = client.get(f"/api/runs/{out['parent_run_id']}").json()
    assert parent["symbol"] is None


def test_compare_stocks_late_start(client):
    body = {"symbols": ["600519.SH"], "strategy_id": "builtin.buy_hold", "start": "2023-06-01"}
    row = client.post("/api/compare/stocks", json=body).json()["rows"][0]
    assert row["late_start"] is True
    assert row["start_effective"] == "2024-01-02"


def test_compare_stocks_bad_scope(client):
    r = client.post("/api/compare/stocks", json={"symbols": "ALL", "strategy_id": "x"})
    assert r.status_code == 400


def test_exit_variants_listed(client):
    rows = client.get("/api/compare/exit-variants").json()
    assert {"own", "fixed_10", "valuation_high", "hold"} <= {x["id"] for x in rows}
