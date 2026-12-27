"""contracts/rest-api.md“数据”一节。"""

import time
from datetime import date, datetime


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


def _store_checks(results):
    from backend.api import deps
    from backend.api.main import app

    store = app.dependency_overrides[deps.check_store]()
    store.replace("600519.SH", results, datetime(2024, 4, 1, 9), "akshare_sina", None)


def _warn(explanation=None):
    return {
        "check": "SOURCE_DIFF",
        "date": "2024-01-03",
        "severity": "WARN",
        "detail": {"to": "2024-01-03", "days": 1, "max_diff": 0.01},
        "explanation": explanation,
    }


def test_checks_and_status(client):
    assert client.get("/api/stocks/600519.SH/checks").json() == []
    _store_checks([_warn()])
    rows = client.get("/api/stocks/600519.SH/checks").json()
    assert rows == [{k: _warn()[k] for k in ("date", "check", "severity", "detail", "explanation")}]
    mt = next(r for r in client.get("/api/stocks").json() if r["symbol"] == "600519.SH")
    assert (mt["status"], mt["issues"], mt["verify_source"]) == ("CHECK", 1, "akshare_sina")
    assert mt["checked_at"] == "2024-04-01T09:00:00"

    _store_checks([_warn("两家数据源对除权日的处理不同")])
    mt = next(r for r in client.get("/api/stocks").json() if r["symbol"] == "600519.SH")
    assert (mt["status"], mt["issues"]) == ("OK", 0)

    _store_checks([_warn("x"), {**_warn(), "check": "DUPLICATE", "severity": "ERROR"}])
    mt = next(r for r in client.get("/api/stocks").json() if r["symbol"] == "600519.SH")
    assert mt["status"] == "UNAVAILABLE"


def test_checks_unknown_symbol(client):
    r = client.get("/api/stocks/XXXX/checks")
    assert r.status_code == 404


def test_update_job_progress(client, monkeypatch):
    from backend.api import data_service

    calls = []

    def fake_update(stock, cfg, raw, repo, now, source=None, sessions=None):
        # 带上交易日历，中间缺少的交易日也会补下载
        assert date(2024, 1, 2) in sessions(date(2024, 1, 1), date(2024, 1, 5))
        calls.append(stock.symbol)
        return {"symbol": stock.symbol, "status": "UP_TO_DATE", "new_rows": 0}

    monkeypatch.setattr(data_service, "update_symbol", fake_update)
    monkeypatch.setattr(data_service, "check_symbol", lambda *a, **k: [])
    r = client.post("/api/data/update", json={"symbols": ["600519.SH", "AAPL"]})
    job_id = r.json()["job_id"]
    for _ in range(100):
        job = client.get(f"/api/data/update/{job_id}").json()
        if job["status"] == "DONE":
            break
        time.sleep(0.02)
    assert job["status"] == "DONE" and (job["done"], job["total"]) == (2, 2)
    assert calls == ["600519.SH", "AAPL"]
    assert job["messages"][0] == "贵州茅台（600519.SH）：已是最新，检查正常"


def test_update_errors(client):
    assert client.post("/api/data/update", json={"symbols": ["XXXX"]}).status_code == 404
    assert client.get("/api/data/update/nope").json()["error"]["code"] == "NOT_FOUND"
