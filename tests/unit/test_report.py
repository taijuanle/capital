"""报告和表格导出（spec.md US2）：只用运行记录生成，离线可看，内容与记录一致。"""

import csv
import io
import re
from dataclasses import asdict
from datetime import date, datetime

import pytest

from backend.analysis.compare import BIAS_WARNING
from backend.analysis.report import ExportError, nice_ticks, render_html, to_csv
from backend.api.backtest_service import BacktestRequest, run_backtest
from backend.config import get_config
from backend.data.clean import CleanResult
from backend.data.repository import Repository
from tests.conftest import read_table as _read

STOCK = {"symbol": "600519.SH", "name": "贵州茅台", "market": "CN"}
T1 = datetime(2026, 12, 28, 9, 0, 0)
T2 = datetime(2026, 12, 29, 10, 30, 0)


def as_dict(record) -> dict:
    d = asdict(record)
    d["created_at"] = record.created_at.isoformat(timespec="seconds")
    for k in ("start", "end"):
        d[k] = d[k].isoformat() if d[k] else None
    return d


@pytest.fixture(scope="module")
def record(tmp_path_factory):
    repo = Repository(tmp_path_factory.mktemp("clean"))
    name = "cn_600519_2024_q1"
    repo.write(
        "600519.SH",
        "CN",
        CleanResult(
            bars=_read(name, "bars", ("date", "downloaded_at")),
            actions=_read(name, "actions", ("ex_date", "downloaded_at")),
            valuation=_read(name, "valuation", ("date",)),
        ),
    )
    req = BacktestRequest(
        "600519.SH", "builtin.ma_cross", date(2024, 1, 2), date(2024, 3, 29), {"fast": 3, "slow": 8}
    )
    _, _, rec = run_backtest(req, get_config(), repo, None)
    d = as_dict(rec)
    assert d["result"]["fills"], "样例区间里应当有成交"
    return d


def _strip_time(html: str) -> str:
    return re.sub(r'<span id="exported-at">[^<]*</span>', "", html)


def test_report_contains_the_record(record):
    html = render_html(record, STOCK, T1)
    r = record["result"]
    for text in (
        record["run_id"],
        "贵州茅台",
        record["strategy_name"],
        record["engine_version"],
        "2024-01-02",
        BIAS_WARNING,
        "2026-12-28 09:00",
    ):
        assert text in html, text
    for m in r["metrics"]["strategy"] + r["metrics"]["buy_hold"]:
        assert m["label"] in html and m["explanation"] in html
    for f in r["fills"]:
        assert f["date"] in html and f["price"] in html
    for b in r["blocked"]:
        assert b["reason_text"] in html
    for item in r["diagnostics"]["summary"].values():
        assert item["label"] in html
    for note in r["summary"]["notes"]:
        assert note in html
    assert "commission_rate" not in html and "佣金率" in html
    assert "0.025%" in html  # 现行 A 股佣金率万分之 2.5
    for symbol, files in record["data_version"].items():
        assert symbol in html
        assert next(iter(files.values()))[:12] in html
    assert html.count("<svg") >= 2


def test_report_is_offline_and_stable(record):
    html = render_html(record, STOCK, T1)
    assert "<script" not in html.lower()
    assert "http://" not in html and "https://" not in html
    assert _strip_time(html) == _strip_time(render_html(record, STOCK, T2))


def test_report_escapes_text(record):
    rec = dict(record)
    rec["result"] = dict(record["result"])
    rec["result"]["summary"] = dict(record["result"]["summary"], notes=["<b>注意</b> & 小心"])
    html = render_html(rec, STOCK, T1)
    assert "&lt;b&gt;注意&lt;/b&gt; &amp; 小心" in html
    assert "<b>注意</b>" not in html


def _rows(text: str) -> list[list[str]]:
    assert text.startswith("\ufeff")
    return list(csv.reader(io.StringIO(text[1:])))


def test_fills_csv(record):
    rows = _rows(to_csv(record, "fills"))
    assert rows[0][:5] == ["日期", "方向", "成交价", "数量", "成交额"]
    assert len(rows) == 1 + len(record["result"]["fills"])
    f = record["result"]["fills"][0]
    assert rows[1][0] == f["date"] and rows[1][2] == f["price"]
    assert rows[1][1] in ("买入", "卖出")
    assert "费用合计" in rows[0]


def test_fills_csv_keeps_only_the_markets_fee_columns(record):
    cn = _rows(to_csv(record, "fills", "CN"))[0]
    assert {"印花税", "过户费"} <= set(cn) and not {"平台费", "交收费"} & set(cn)
    us = _rows(to_csv(record, "fills", "US"))[0]
    assert {"平台费", "交收费"} <= set(us) and not {"印花税", "过户费"} & set(us)


def test_equity_csv(record):
    rows = _rows(to_csv(record, "equity"))
    assert rows[0][:3] == ["日期", "总资产", "买入持有总资产"]
    assert len(rows) == 1 + len(record["result"]["equity"])
    assert rows[-1][1] == record["result"]["equity"][-1]["equity"]


def test_rows_csv_needs_a_comparison(record):
    with pytest.raises(ExportError):
        to_csv(record, "rows")
    with pytest.raises(ExportError):
        to_csv(record, "nope")


def test_compare_rows_csv():
    rec = {
        "kind": "COMPARE",
        "run_id": "R1",
        "result": {
            "rows": [
                {
                    "label": "涨 10% 全部卖出",
                    "vs_buy_hold": 0.1,
                    "metrics": [{"key": "total_return", "value": 0.2}],
                    "buy_count": 2,
                    "sell_count": 1,
                    "avg_buy_price": "10.00",
                    "diagnostics": {"sold_early": 1, "no_money": 0},
                }
            ]
        },
    }
    rows = _rows(to_csv(rec, "rows"))
    assert rows[0][0] == "做法"
    assert rows[1][0] == "涨 10% 全部卖出"
    assert "20.00%" in rows[1] and "10.00%" in rows[1]
    with pytest.raises(ExportError):
        render_html(rec, STOCK, T1)


def test_robustness_rows_csv():
    rec = {
        "kind": "ROBUSTNESS",
        "run_id": "R2",
        "result": {
            "axes": [{"param": "a", "label": "开始建仓的回撤", "type": "percent", "values": [0.3]}],
            "rows": [
                {
                    "params": {"a": 0.3},
                    "is_current": True,
                    "total_return": 0.5,
                    "vs_buy_hold": -0.1,
                    "max_drawdown": -0.2,
                    "round_trips": 3,
                    "no_money": 1,
                    "fills": 6,
                    "first_half": {"total_return": 0.1, "vs_buy_hold": 0.05, "fills": 2},
                    "second_half": {"total_return": 0.2, "vs_buy_hold": -0.02, "fills": 4},
                }
            ],
        },
    }
    rows = _rows(to_csv(rec, "rows"))
    assert rows[0][0] == "开始建仓的回撤"
    assert rows[1][0] == "30%"
    assert "是" in rows[1] and "-10.00%" in rows[1] and "5.00%" in rows[1]


@pytest.mark.parametrize(
    ("lo", "hi", "expected"),
    [
        (-0.542, 0.5462, [-0.6, -0.4, -0.2, 0.0, 0.2, 0.4, 0.6]),
        (0.0, 1.0, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]),
        (101.3, 348.9, [100.0, 150.0, 200.0, 250.0, 300.0, 350.0]),
        (5.0, 5.0, [4.94, 4.96, 4.98, 5.0, 5.02, 5.04, 5.06]),
    ],
)
def test_nice_ticks_cover_range_with_round_steps(lo, hi, expected):
    ticks = nice_ticks(lo, hi)
    assert ticks == pytest.approx(expected)
    assert ticks[0] <= lo and ticks[-1] >= hi
