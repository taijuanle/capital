"""参数稳健性接口（contracts/rest-api.md）。"""

import time

from backend.api import robustness_service

BODY = {
    "symbol": "600519.SH",
    "strategy_id": "builtin.ma_cross",
    "start": "2024-01-02",
    "end": "2024-03-29",
    "axes": [
        {"param": "fast", "from": 3, "to": 5, "step": 1},
        {"param": "slow", "from": 10, "to": 20, "step": 10},
    ],
    "params": {"fast": 5, "slow": 10},
}


def _wait(client, job_id: str) -> dict:
    for _ in range(200):
        job = client.get(f"/api/robustness/jobs/{job_id}").json()
        if job["status"] != "RUNNING":
            return job
        time.sleep(0.05)
    raise AssertionError("网格任务没有结束")


def test_grid_job_runs_and_saves_record(client):
    r = client.post("/api/robustness", json=BODY)
    assert r.status_code == 202
    body = r.json()
    assert body["total"] == 6
    job = _wait(client, body["job_id"])
    assert job["status"] == "DONE", job
    assert job["done"] == job["total"] == 6
    run = client.get(f"/api/runs/{job['run_id']}").json()
    assert run["kind"] == "ROBUSTNESS"
    result = run["result"]
    assert len(result["rows"]) == 6
    assert {"summary", "neighbors", "halves", "yearly", "bias_warning", "axes"} <= set(result)
    assert sum(r["is_current"] for r in result["rows"]) == 1


def test_invalid_combinations_are_skipped_and_listed(client):
    body = BODY | {"axes": [{"param": "fast", "from": 5, "to": 15, "step": 5}]}
    job = _wait(client, client.post("/api/robustness", json=body).json()["job_id"])
    result = client.get(f"/api/runs/{job['run_id']}").json()["result"]
    assert [r["params"] for r in result["rows"]] == [{"fast": 5}]
    assert [s["params"] for s in result["skipped"]] == [{"fast": 10}, {"fast": 15}]
    assert "短均线天数要小于长均线天数" in result["skipped"][0]["reason"]
    assert result["summary"]["count"] <= 1


def test_custom_fees_are_noted_in_grid_result(client):
    body = BODY | {"fees": {"commission_rate": 0.001}}
    job = _wait(client, client.post("/api/robustness", json=body).json()["job_id"])
    result = client.get(f"/api/runs/{job['run_id']}").json()["result"]
    assert any("自定义费用" in n for n in result["notes"])


def test_too_many_combinations(client):
    body = BODY | {
        "axes": [
            {"param": "fast", "from": 2, "to": 250, "step": 1},
            {"param": "slow", "from": 5, "to": 10, "step": 1},
        ]
    }
    r = client.post("/api/robustness", json=body)
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "TOO_MANY_COMBINATIONS"
    assert err["count"] == 249 * 6 and err["limit"] == 200


def test_bad_axis(client):
    r = client.post(
        "/api/robustness", json=BODY | {"axes": [{"param": "x", "from": 1, "to": 2, "step": 1}]}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "BAD_AXIS"


def test_busy_when_a_job_is_running(client):
    assert robustness_service.RUNNING.acquire(blocking=False)
    try:
        r = client.post("/api/robustness", json=BODY)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "BUSY"
    finally:
        robustness_service.RUNNING.release()


def test_unknown_job(client):
    r = client.get("/api/robustness/jobs/nope")
    assert r.status_code == 404
