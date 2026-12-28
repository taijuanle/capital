"""自定义费用（contracts/rest-api.md“交易费用”，SC-008）。"""

import time
from decimal import ROUND_HALF_UP, Decimal

import pytest

from backend.api.deps import run_store

BODY = {
    "symbol": "600519.SH",
    "strategy_id": "builtin.ma_cross",
    "start": "2024-01-02",
    "end": "2024-03-29",
    "params": {"fast": 3, "slow": 10},
}
CUSTOM = {"commission_rate": "0.001", "commission_min": "0"}
RATE = Decimal("0.001")


def _commission_ok(fills: list[dict], rate: Decimal = RATE) -> None:
    assert fills
    for f in fills:
        amount = Decimal(f["price"]) * f["quantity"]
        expected = (amount * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)
        assert Decimal(f["fees"]["commission"]) == expected, f["date"]


def _fills(client, run_id: str) -> list[dict]:
    return client.get(f"/api/runs/{run_id}").json()["result"]["fills"]


def test_get_fees(client):
    out = client.get("/api/fees").json()
    cn, us = out["CN"], out["US"]
    assert cn["editable"] == ["commission_rate", "commission_min", "slippage"]
    assert cn["fixed"] == ["stamp_tax_sell", "transfer_fee_rate"]
    assert cn["rates"]["commission_rate"] == "0.00025"
    assert cn["rates"]["stamp_tax_sell"] == "0.0005"
    assert cn["limits"]["commission_rate"] == "0.01" and cn["limits"]["commission_min"] is None
    assert cn["labels"]["commission_rate"] == "佣金率"
    assert [s["stamp_tax_sell"] for s in cn["segments"]] == ["0.001", "0.0005"]
    assert "platform_per_share" in us["editable"] and "settlement_per_share" in us["fixed"]


def test_custom_commission_applied_and_noted(client):
    r = client.post("/api/backtests", json=BODY | {"fees": CUSTOM})
    assert r.status_code == 200, r.text
    out = r.json()
    _commission_ok(out["result"]["fills"])
    notes = out["result"]["summary"]["notes"]
    assert "本次使用了自定义费用：佣金率 0.1%（默认 0.025%）、最低佣金 0 元（默认 5 元）" in notes
    assert out["request"]["fees"] == CUSTOM

    again = client.post(f"/api/runs/{out['run_id']}/rerun").json()
    assert again["request"]["fees"] == CUSTOM
    assert again["result"]["fills"] == out["result"]["fills"]


def test_default_fees_have_no_note(client):
    out = client.post("/api/backtests", json=BODY).json()
    assert out["request"]["fees"] == {}
    assert not any("自定义费用" in n for n in out["result"]["summary"]["notes"])
    _commission_ok(
        [f for f in out["result"]["fills"] if Decimal(f["fees"]["commission"]) > 5],
        Decimal("0.00025"),
    )


def test_config_snapshot_records_actual_fees(client):
    out = client.post("/api/backtests", json=BODY | {"fees": CUSTOM}).json()
    rec = client.app.dependency_overrides[run_store]().get(out["run_id"])
    segs = rec.config_snapshot["fees"]["CN"]
    assert {s["commission_rate"] for s in segs} == {"0.001"}
    assert {s["commission_min"] for s in segs} == {"0"}
    assert [s["stamp_tax_sell"] for s in segs] == ["0.001", "0.0005"]


@pytest.mark.parametrize(
    "symbol,fees,field",
    [
        ("600519.SH", {"stamp_tax_sell": "0"}, "stamp_tax_sell"),
        ("600519.SH", {"commission_per_share": "0.01"}, "commission_per_share"),
        ("600519.SH", {"commission_rate": "-0.001"}, "commission_rate"),
        ("600519.SH", {"commission_rate": "0.02"}, "commission_rate"),
        ("600519.SH", {"slippage": "abc"}, "slippage"),
        ("AAPL", {"commission_rate": "0.001"}, "commission_rate"),
    ],
)
def test_bad_fees(client, symbol, fees, field):
    r = client.post("/api/backtests", json=BODY | {"symbol": symbol, "fees": fees})
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "BAD_FEES" and field in err["message"]


def test_comparisons_use_the_same_fees(client):
    body = {k: v for k, v in BODY.items() if k != "strategy_id"} | {"fees": CUSTOM}
    exits = client.post(
        "/api/compare/exits",
        json=body | {"base_strategy_id": "builtin.ma_cross", "exit_variants": ["fixed_10"]},
    )
    assert exits.status_code == 200, exits.text
    for row in exits.json()["rows"]:
        _commission_ok(_fills(client, row["run_id"]))

    tiers = client.post(
        "/api/compare/tiers",
        json=body
        | {
            "base_strategy_id": "tpl.low_scale_in",
            "params": {"drawdown_entry": 0.05, "drawdown_step": 0.02},
            "initial_cash": "1000000",
            "tiers": [1, 3],
        },
    )
    assert tiers.status_code == 200, tiers.text
    for row in tiers.json()["rows"]:
        _commission_ok(_fills(client, row["run_id"]))


def test_grid_uses_the_same_fees(client):
    grid = BODY | {
        "fees": CUSTOM,
        "axes": [{"param": "fast", "from": 3, "to": 4, "step": 1}],
    }
    job_id = client.post("/api/robustness", json=grid).json()["job_id"]
    for _ in range(200):
        job = client.get(f"/api/robustness/jobs/{job_id}").json()
        if job["status"] != "RUNNING":
            break
        time.sleep(0.05)
    assert job["status"] == "DONE", job
    run = client.get(f"/api/runs/{job['run_id']}").json()
    assert run["request"]["fees"] == CUSTOM
    current = next(r for r in run["result"]["rows"] if r["is_current"])

    single = client.post("/api/backtests", json=BODY | {"fees": CUSTOM}).json()
    total = next(m for m in single["result"]["metrics"]["strategy"] if m["key"] == "total_return")
    assert current["total_return"] == pytest.approx(total["value"])
    default = client.post("/api/backtests", json=BODY).json()
    base = next(m for m in default["result"]["metrics"]["strategy"] if m["key"] == "total_return")
    assert current["total_return"] != pytest.approx(base["value"])
