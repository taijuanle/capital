"""spec SC-005：美股估值和估值分位在截断数据上的值与完整数据上的同日值相同。

截断到第 k 天：行情只到 k，拆股只到 k，财报只留 k 当天及以前公告的。
"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.data.fundamentals import daily_valuation, parse_companyfacts
from backend.data.raw_store import RawStore
from backend.data.repository import Repository, SymbolData
from backend.strategies.indicators import IndicatorInput, compute
from tests.conftest import FIXTURES, read_table

COLS = ["eps_ttm", "pe_ttm", "eps_period_end", "eps_filed"]


def _filings(sym: str) -> pd.DataFrame:
    raw = json.loads((FIXTURES / f"sec_{sym}_eps.json").read_text(encoding="utf-8"))
    return parse_companyfacts(raw, date(2026, 12, 28))


def _cut(bars, actions, filings, day):
    b = bars[bars["date"] <= day]
    a = actions[actions["ex_date"] <= day] if len(actions) else actions
    f = filings[filings["filed"] <= day]
    return b, a, f


def _same(full: pd.DataFrame, part: pd.DataFrame) -> None:
    head = full.iloc[: len(part)].reset_index(drop=True)
    pd.testing.assert_frame_equal(head[COLS], part[COLS].reset_index(drop=True))


@pytest.mark.parametrize(
    ("sym", "name"),
    [("nvda", "us_nvda_2024_06"), ("aapl", "us_aapl_2024_q1"), ("msft", "us_msft_2024_07")],
)
def test_valuation_same_on_truncated_fixture(sym, name):
    bars = read_table(name, "bars", ("date",))
    actions = read_table(name, "actions", ("ex_date",))
    filings = _filings(sym)
    full = daily_valuation(bars, actions, filings)
    for day in bars["date"]:
        _same(full, daily_valuation(*_cut(bars, actions, filings, day)))


def _local(symbol: str):
    repo, raw = Repository(), RawStore()
    files = raw.list_json("sec", symbol, "companyfacts")
    if not repo.has(symbol, "US") or not files:
        pytest.skip(f"本地没有 {symbol} 的行情或财报")
    d, path = files[-1]
    filings = parse_companyfacts(json.loads(path.read_bytes()), d)
    return repo.read_table("bars", "US", symbol), repo.read_table("actions", "US", symbol), filings


@pytest.mark.data
@pytest.mark.parametrize("symbol", ["NVDA", "AAPL", "META"])
def test_valuation_same_on_truncated_history(symbol):
    bars, actions, filings = _local(symbol)
    full = daily_valuation(bars, actions, filings)
    days = list(bars["date"])
    for day in days[len(days) // 5 :: len(days) // 6]:
        _same(full, daily_valuation(*_cut(bars, actions, filings, day)))


@pytest.mark.data
def test_pe_percentile_same_on_truncated_us_history():
    bars, actions, filings = _local("NVDA")
    full_val = daily_valuation(bars, actions, filings)
    data = SymbolData("NVDA", bars, actions, full_val)
    days = [date(2016, 3, 1), date(2021, 7, 20), date(2024, 6, 10), date(2024, 8, 29)]
    for day in days:
        b, a, f = _cut(bars, actions, filings, day)
        cut = SymbolData("NVDA", b, a, daily_valuation(b, a, f))
        x = compute("pe_percentile", IndicatorInput(data.view_at(day)), {"years": 3})
        y = compute("pe_percentile", IndicatorInput(cut.view_at(day)), {"years": 3})
        assert np.array_equal(x, y, equal_nan=True), f"{day} 截断前后不同"
        assert np.isfinite(x[-1])
