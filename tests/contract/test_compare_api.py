"""contracts/rest-api.md“对比”一节：卖出规则对比、资金分档对比。"""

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


def test_exit_variants_listed(client):
    rows = client.get("/api/compare/exit-variants").json()
    assert {"own", "fixed_10", "valuation_high", "hold"} <= {x["id"] for x in rows}
