"""contracts/rest-api.md“策略”“回测”两节。"""

BODY = {"symbol": "600519.SH", "strategy_id": "builtin.buy_hold", "start": "2024-01-02"}

RESULT_KEYS = {
    "summary",
    "metrics",
    "equity",
    "fills",
    "blocked",
    "orders",
    "round_trips",
    "diagnostics",
    "markers",
}


def test_strategies_and_indicators(client):
    rows = client.get("/api/strategies").json()
    ids = {r["id"] for r in rows}
    assert "builtin.ma_cross" in ids and len(rows) >= 6
    ma = next(r for r in rows if r["id"] == "builtin.ma_cross")
    assert ma["params"]["fast"]["default"] == 20
    one = client.get("/api/strategies/builtin.ma_cross").json()
    assert one["guide"]["source"]
    inds = {i["name"]: i for i in client.get("/api/indicators").json()}
    assert {"sma", "rsi", "benchmark_above_sma"} <= set(inds)
    assert inds["sma"]["explanation"]


def test_post_backtest_returns_contract_fields(client):
    r = client.post("/api/backtests", json=BODY)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["run_id"].startswith("R")
    res = out["result"]
    assert set(res) == RESULT_KEYS
    assert res["summary"]["start_effective"] == "2024-01-02"
    assert {m["key"] for m in res["metrics"]["strategy"]} >= {"total_return", "vs_buy_hold"}
    assert res["metrics"]["buy_hold"]
    assert all(
        set(m) == {"key", "label", "value", "unit", "explanation"}
        for m in res["metrics"]["strategy"]
    )
    eq = res["equity"][0]
    assert set(eq) >= {"date", "equity", "buy_hold_equity", "position_pct", "cash"}
    assert isinstance(eq["equity"], str)
    f = res["fills"][0]
    assert f["date"] == "2024-01-02" and f["price"] == "1715.86" and f["side"] == "BUY"
    assert set(f["fees"]) >= {"commission", "stamp_tax", "transfer_fee", "total"}
    assert res["markers"][0]["side"] == "BUY"


def test_saved_run_identical_and_listed(client):
    first = client.post("/api/backtests", json=BODY).json()
    again = client.get(f"/api/runs/{first['run_id']}").json()
    assert again["result"] == first["result"]
    runs = client.get("/api/runs").json()
    assert runs[0]["run_id"] == first["run_id"]
    assert runs[0]["strategy_name"] == "买入持有"
    # 存档记下实际用的区间和初始资金，而不是留空
    assert again["request"]["initial_cash"] == "300000"
    assert again["request"]["start"] == "2024-01-02"
    assert again["request"]["end"] == first["result"]["summary"]["end"]


def test_rerun_reports_data_unchanged(client):
    first = client.post("/api/backtests", json=BODY).json()
    r = client.post(f"/api/runs/{first['run_id']}/rerun").json()
    assert r["data_changed"] is False
    assert r["run_id"] != first["run_id"]
    assert r["result"] == first["result"]


def test_errors(client):
    def err(body):
        r = client.post("/api/backtests", json=body)
        return r.status_code, r.json()["error"]["code"]

    assert err(BODY | {"strategy_id": "nope"}) == (404, "UNKNOWN_STRATEGY")
    assert err(BODY | {"symbol": "XXXX"}) == (404, "UNKNOWN_SYMBOL")
    assert err(BODY | {"strategy_id": "builtin.ma_cross", "params": {"fast": 1}}) == (
        400,
        "INVALID_PARAMS",
    )
    assert err(BODY | {"start": "2024-03-01", "end": "2024-01-15"}) == (400, "BAD_RANGE")
    assert err(BODY | {"start": "2030-01-01"}) == (400, "NO_DATA_IN_RANGE")
    assert err(BODY | {"colour": "red"}) == (400, "BAD_REQUEST")
    assert client.get("/api/runs/nope").status_code == 404
