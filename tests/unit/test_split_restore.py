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


def test_split_on_closed_day_goes_to_next_session():
    """2001-09-12 英伟达 1 拆 2，当天因 9·11 休市；yfinance 把拆股标在 09-10 那一行。

    数值取自 2026-12-27 下载的原始文件（已按之后的全部拆股调整）。
    """
    bars = pd.DataFrame(
        {
            "date": ["2001-09-07", "2001-09-10", "2001-09-17"],
            "open": ["0.31666699051856995", "0.3223330080509186", "0.29600000381469727"],
            "high": ["0.33000001311302185", "0.32729199528694153", "0.3032500147819519"],
            "low": ["0.3149999976158142", "0.30912500619888306", "0.2818329930305481"],
            "close": ["0.3250829875469208", "0.3156670033931732", "0.28325000405311584"],
            "volume": ["1970256000", "1872360000", "1138596000"],
            "dividends": ["0.0", "0.0", "0.0"],
            "splits": ["0.0", "2.0", "0.0"],
        }
    )
    splits = pd.DataFrame(
        {
            "date": ["2001-09-12", "2006-04-07", "2007-09-11", "2021-07-20", "2024-06-10"],
            "ratio": ["2.0", "2.0", "1.5", "4.0", "10.0"],
        }
    )
    r = build_us("NVDA", [(date(2026, 12, 27), bars, splits)])
    b = r.bars.set_index("date")
    assert b.loc[date(2001, 9, 10), "preclose"] == pytest.approx(b.loc[date(2001, 9, 7), "close"])
    assert b.loc[date(2001, 9, 17), "preclose"] == pytest.approx(
        b.loc[date(2001, 9, 10), "close"] / 2
    )
    assert list(r.actions["ex_date"]) == [date(2001, 9, 17)]
    adj = b["close"] * b["adj_factor_back"]
    assert abs(adj[date(2001, 9, 17)] / adj[date(2001, 9, 10)] - 1) < 0.15


def test_raw_yfinance_fields_give_same_result(nvda):
    """2026-12-28 起原始文件保存 yfinance 原样字段；早期文件为小写字段名，两种都能读。"""
    bars = pd.read_csv(FIX / "nvda_2024_06_bars.csv", dtype=str, keep_default_na=False)
    splits = pd.read_csv(FIX / "nvda_2024_06_splits.csv", dtype=str, keep_default_na=False)
    raw_bars = pd.DataFrame(
        {
            "Date": bars["date"] + " 00:00:00-04:00",
            "Open": bars["open"],
            "High": bars["high"],
            "Low": bars["low"],
            "Close": bars["close"],
            "Adj Close": bars["close"],
            "Volume": bars["volume"],
            "Dividends": bars["dividends"],
            "Stock Splits": bars["splits"],
        }
    )
    raw_splits = pd.DataFrame(
        {"Date": splits["date"] + " 00:00:00-04:00", "Stock Splits": splits["ratio"]}
    )
    r = build_us("NVDA", [(date(2026, 12, 27), raw_bars, raw_splits)])
    pd.testing.assert_frame_equal(r.bars, nvda.bars)
    pd.testing.assert_frame_equal(r.actions, nvda.actions)


def test_source_and_download_date(nvda):
    assert set(nvda.bars["source"]) == {"yfinance+split_restore"}
    assert set(nvda.bars["downloaded_at"]) == {date(2026, 12, 27)}
