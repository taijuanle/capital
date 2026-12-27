"""美股拆股还原（research.md R3）。

夹具：tests/fixtures/nvda_2024_06_*.csv，yfinance 2026-12-27 下载。
"""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from backend.data.clean import build_us

FIX = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture(scope="module")
def nvda():
    bars = pd.read_csv(FIX / "nvda_2024_06_bars.csv", dtype=str, keep_default_na=False)
    splits = pd.read_csv(FIX / "nvda_2024_06_splits.csv", dtype=str, keep_default_na=False)
    return build_us("NVDA", [(date(2026, 12, 27), bars, splits)])


def _row(df, d):
    return df.set_index("date").loc[date.fromisoformat(d)]


def test_prices_before_split_restored(nvda):
    r = _row(nvda.bars, "2024-06-07")
    assert r["close"] == pytest.approx(1208.88)
    assert r["open"] == pytest.approx(1197.70)


def test_prices_on_and_after_split_unchanged(nvda):
    assert _row(nvda.bars, "2024-06-10")["close"] == pytest.approx(121.79)
    assert _row(nvda.bars, "2024-06-13")["close"] == pytest.approx(129.61)


def test_volume_restored(nvda):
    assert _row(nvda.bars, "2024-06-07")["volume"] == 41_238_600
    assert _row(nvda.bars, "2024-06-10")["volume"] == 313_434_100


def test_preclose_on_split_day_is_adjusted(nvda):
    assert _row(nvda.bars, "2024-06-10")["preclose"] == pytest.approx(120.888)


def test_actions(nvda):
    acts = nvda.actions.set_index("ex_date")
    assert acts.loc[date(2024, 6, 10), "share_ratio"] == pytest.approx(10.0)
    assert acts.loc[date(2024, 6, 11), "cash_dividend_per_share"] == pytest.approx(0.01)
    assert acts.loc[date(2024, 6, 11), "share_ratio"] == pytest.approx(1.0)


def test_back_factor_has_no_jump_on_split(nvda):
    b = nvda.bars.set_index("date")
    adj = b["close"] * b["adj_factor_back"]
    ret = adj[date(2024, 6, 10)] / adj[date(2024, 6, 7)] - 1
    assert ret == pytest.approx(121.79 / 120.888 - 1, abs=1e-4)


def test_source_and_download_date(nvda):
    assert set(nvda.bars["source"]) == {"yfinance+split_restore"}
    assert set(nvda.bars["downloaded_at"]) == {date(2026, 12, 27)}
