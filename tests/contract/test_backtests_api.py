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
    "fund_plan",
    "markers",
}

TEMPLATES = {
    "tpl.low_scale_in",
    "tpl.valuation_low",
    "tpl.crash_add",
    "tpl.scale_out",
    "tpl.trailing_tp",
    "tpl.my_method",
    "tpl.old_habit",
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


def test_transfer_fee_note_before_2022(client):
    old = client.post("/api/backtests", json={**BODY, "symbol": "300750.SZ", "start": "2018-06-11"})
    assert any("过户费" in n for n in old.json()["result"]["summary"]["notes"])
    new = client.post("/api/backtests", json=BODY).json()
    assert not any("过户费" in n for n in new["result"]["summary"]["notes"])


def test_rsi_sells_after_holding_days(client):
    """RSI 迟迟不到超买线时，持有满 N 个交易日的第二天开盘卖出。"""
    params = {"n": 2, "oversold": 20, "overbought": 95, "hold_days": 3}
    body = {**BODY, "strategy_id": "builtin.rsi", "params": params}
    res = client.post("/api/backtests", json=body).json()["result"]
    days = [e["date"] for e in res["equity"]]
    fills = res["fills"]
    assert any(f["side"] == "SELL" for f in fills)
    for buy, sell in zip(fills[::2], fills[1::2], strict=False):
        assert (buy["side"], sell["side"]) == ("BUY", "SELL")
        assert days.index(sell["date"]) - days.index(buy["date"]) == 4


def test_no_trading_in_first_days_after_listing(client):
    """宁德时代 2018-06-11 上市，前 5 个交易日不设涨跌幅，这几天不交易（上市日来自股票池配置）。"""
    body = {"symbol": "300750.SZ", "strategy_id": "builtin.buy_hold", "start": "2018-06-11"}
    res = client.post("/api/backtests", json=body).json()["result"]
    assert {b["reason"] for b in res["blocked"] if b["date"] <= "2018-06-15"} == {"NOT_LISTED"}
    assert all(f["date"] > "2018-06-15" for f in res["fills"])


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


def test_templates_listed_with_market_scope(client):
    rows = {r["id"]: r for r in client.get("/api/strategies").json()}
    assert TEMPLATES <= set(rows)
    assert rows["tpl.valuation_low"]["market_scope"] == "CN"
    assert rows["tpl.my_method"]["origin"] == "TEMPLATE"


def test_valuation_template_on_us_stock_rejected(client):
    r = client.post("/api/backtests", json={"symbol": "AAPL", "strategy_id": "tpl.valuation_low"})
    assert r.status_code == 400
    e = r.json()["error"]
    assert e["code"] == "MARKET_SCOPE"
    assert "按价格判断" in e["message"]


def test_fund_plan_section(client):
    body = BODY | {"strategy_id": "tpl.crash_add", "initial_cash": "1000000"}
    res = client.post("/api/backtests", json=body).json()["result"]
    fp = res["fund_plan"]
    assert fp["tiers"] == 4 and fp["tier_weights"] == [0.25] * 4
    assert set(fp["blocked"]) == {"FUND_PLAN_EXHAUSTED", "RESERVE_CASH"}
    plain = client.post("/api/backtests", json=BODY).json()["result"]
    assert plain["fund_plan"] is None
