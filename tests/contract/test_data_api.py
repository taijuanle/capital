"""contracts/rest-api.md“数据”一节。"""

from datetime import date


def test_stocks_lists_universe_and_benchmarks(client):
    rows = client.get("/api/stocks").json()
    assert len(rows) == 26
    mt = next(r for r in rows if r["symbol"] == "600519.SH")
    assert mt["status"] == "OK"
    assert mt["first_date"] == "2024-01-02"
    assert mt["source"] == "baostock"
    assert next(r for r in rows if r["symbol"] == "SPY")["role"] == "BENCHMARK"
    assert next(r for r in rows if r["symbol"] == "AAPL")["status"] == "OK"
    assert next(r for r in rows if r["symbol"] == "NVDA")["status"] == "UNAVAILABLE"


def test_bars_until_end(client):
    rows = client.get("/api/stocks/600519.SH/bars", params={"end": "2024-01-05"}).json()
    assert [r["date"] for r in rows] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert rows[1]["open"] == "1681.11"


def test_bars_after_for_stepping(client):
    rows = client.get(
        "/api/stocks/600519.SH/bars", params={"after": "2024-01-05", "limit": 1}
    ).json()
    assert [r["date"] for r in rows] == [date(2024, 1, 8).isoformat()]


def test_unknown_symbol_error_format(client):
    r = client.get("/api/stocks/XXXX/bars")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "UNKNOWN_SYMBOL"


def test_no_data_error(client):
    r = client.get("/api/stocks/NVDA/bars")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NO_DATA"
