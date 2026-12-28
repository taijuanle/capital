"""contracts/rest-api.md：美股估值字段、NO_VALUATION、卖出规则按估值数据显示。"""

import json
from datetime import date

import pytest

from backend.api import deps
from backend.api.main import app
from backend.data.clean import CleanResult
from backend.data.fundamentals import daily_valuation, parse_companyfacts
from tests.conftest import FIXTURES
from tests.conftest import read_table as _read


@pytest.fixture
def repo(client):
    repo = app.dependency_overrides[deps.repository]()
    repo.write(
        "TSM",
        "US",
        CleanResult(
            bars=_read("us_tsm_2024_01", "bars", ("date", "downloaded_at")),
            actions=_read("us_tsm_2024_01", "actions", ("ex_date", "downloaded_at")),
        ),
    )
    return repo


def _add_aapl_valuation(repo):
    raw = json.loads((FIXTURES / "sec_aapl_eps.json").read_text(encoding="utf-8"))
    filings = parse_companyfacts(raw, date(2026, 12, 28))
    bars = repo.read_table("bars", "US", "AAPL")
    actions = repo.read_table("actions", "US", "AAPL")
    repo.write_table("valuation", "US", "AAPL", daily_valuation(bars, actions, filings))


def _stock(client, symbol):
    return next(s for s in client.get("/api/stocks").json() if s["symbol"] == symbol)


def test_stock_valuation_fields(client, repo):
    tsm = _stock(client, "TSM")
    assert tsm["has_valuation"] is False
    assert tsm["valuation_from"] is None
    assert "新台币" in tsm["valuation_note"]
    aapl = _stock(client, "AAPL")
    assert aapl["has_valuation"] is False and aapl["valuation_note"] is None
    _add_aapl_valuation(repo)
    aapl = _stock(client, "AAPL")
    assert aapl["has_valuation"] is True
    assert aapl["valuation_from"] == "2024-01-02"
    assert aapl["valuation_latest_filed"] == "2024-02-02"
    moutai = _stock(client, "600519.SH")
    assert moutai["has_valuation"] is True and moutai["valuation_from"] == "2024-01-02"


def test_valuation_on_a_day_traces_to_the_filing(client, repo):
    _add_aapl_valuation(repo)
    r = client.get("/api/stocks/AAPL/valuation", params={"date": "2024-01-06"})
    assert r.status_code == 200
    v = r.json()
    assert v["date"] == "2024-01-05"
    assert v["eps_period_end"] == "2023-09-30" and v["eps_filed"] == "2023-11-03"
    assert v["eps_filed"] < v["date"]
    assert v["pe_ttm"] > 0 and v["pb_mrq"] is None
    assert "下一个交易日" in v["method"]
    moutai = client.get("/api/stocks/600519.SH/valuation", params={"date": "2024-01-05"}).json()
    assert moutai["pe_ttm"] > 0 and moutai["eps_filed"] is None
    r = client.get("/api/stocks/TSM/valuation", params={"date": "2024-01-05"})
    assert r.status_code == 404
    assert "新台币" in r.json()["error"]["message"]


def test_valuation_template_is_for_all_markets(client):
    rows = {r["id"]: r for r in client.get("/api/strategies").json()}
    assert rows["tpl.valuation_low"]["market_scope"] == "ALL"


def test_valuation_template_without_valuation_says_why(client, repo):
    r = client.post("/api/backtests", json={"symbol": "TSM", "strategy_id": "tpl.valuation_low"})
    assert r.status_code == 400
    e = r.json()["error"]
    assert e["code"] == "NO_VALUATION"
    assert "新台币" in e["message"]
    r = client.post("/api/backtests", json={"symbol": "AAPL", "strategy_id": "tpl.valuation_low"})
    assert r.json()["error"]["code"] == "NO_VALUATION"
    assert "更新数据" in r.json()["error"]["message"]


def test_valuation_template_runs_on_us_stock_with_valuation(client, repo):
    _add_aapl_valuation(repo)
    r = client.post("/api/backtests", json={"symbol": "AAPL", "strategy_id": "tpl.valuation_low"})
    assert r.status_code == 200, r.text
    assert "valuation/AAPL" in r.json()["data_version"]["AAPL"]


def test_exit_variants_marked_by_valuation_need(client):
    rows = {v["id"]: v for v in client.get("/api/compare/exit-variants").json()}
    assert rows["valuation_high"]["needs_valuation"] is True
    assert rows["fixed_10"]["needs_valuation"] is False


def test_exit_comparison_includes_valuation_exit_when_available(client, repo):
    body = {"symbol": "AAPL", "base_strategy_id": "tpl.my_method"}
    r = client.post("/api/compare/exits", json=body)
    assert any("估值回到高位" in s for s in r.json()["skipped"])
    _add_aapl_valuation(repo)
    r = client.post("/api/compare/exits", json=body)
    assert r.status_code == 200, r.text
    labels = [row["label"] for row in r.json()["rows"]]
    assert any("估值回到高位" in x for x in labels)


def test_pb_percentile_only_where_pb_exists(client):
    ind = {i["name"]: i for i in client.get("/api/indicators").json()}
    assert ind["pe_percentile"]["needs_valuation"] == "pe"
    assert ind["pb_percentile"]["needs_valuation"] == "pb"
    assert ind["sma"]["needs_valuation"] is None
