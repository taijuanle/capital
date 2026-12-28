"""报告和表格导出接口（contracts/rest-api.md“报告与表格导出”）。"""

from urllib.parse import unquote

BODY = {
    "symbol": "600519.SH",
    "strategy_id": "builtin.ma_cross",
    "start": "2024-01-02",
    "end": "2024-03-29",
    "params": {"fast": 3, "slow": 8},
}


def _run(client) -> dict:
    r = client.post("/api/backtests", json=BODY)
    assert r.status_code == 200, r.text
    return r.json()


def _filename(resp) -> str:
    cd = resp.headers["content-disposition"]
    assert cd.startswith("attachment;")
    return unquote(cd.split("filename*=UTF-8''", 1)[1])


def test_report_download(client):
    run = _run(client)
    r = client.get(f"/api/runs/{run['run_id']}/report")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert _filename(r) == f"回测报告_600519.SH_双均线_{run['run_id']}.html"
    assert "贵州茅台" in r.text and run["run_id"] in r.text


def test_csv_downloads(client):
    run = _run(client)
    for table, rows in (
        ("fills", len(run["result"]["fills"])),
        ("equity", len(run["result"]["equity"])),
    ):
        r = client.get(f"/api/runs/{run['run_id']}/export", params={"table": table})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/csv")
        assert r.content.startswith(b"\xef\xbb\xbf")
        assert _filename(r) == f"{run['run_id']}_{table}.csv"
        assert len(r.content.decode("utf-8-sig").strip().splitlines()) == 1 + rows


def test_compare_rows_and_not_exportable(client):
    body = {
        "symbol": "600519.SH",
        "base_strategy_id": "builtin.ma_cross",
        "start": "2024-01-02",
        "end": "2024-03-29",
        "params": {"fast": 3, "slow": 8},
        "exit_variants": ["own", "hold"],
    }
    out = client.post("/api/compare/exits", json=body).json()
    pid = out["parent_run_id"]
    r = client.get(f"/api/runs/{pid}/export", params={"table": "rows"})
    assert r.status_code == 200
    assert len(r.content.decode("utf-8-sig").strip().splitlines()) == 1 + len(out["rows"])
    r = client.get(f"/api/runs/{pid}/report")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "NOT_EXPORTABLE"
    run = _run(client)
    r = client.get(f"/api/runs/{run['run_id']}/export", params={"table": "rows"})
    assert r.json()["error"]["code"] == "NOT_EXPORTABLE"


def test_unknown_run(client):
    assert client.get("/api/runs/nope/report").status_code == 404
