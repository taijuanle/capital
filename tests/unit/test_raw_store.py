from datetime import date

import pandas as pd
import pytest

from backend.data.raw_store import RawFileExists, RawStore


@pytest.fixture
def store(tmp_path):
    return RawStore(tmp_path / "raw")


def _df():
    return pd.DataFrame({"date": ["2024-01-02"], "close": ["1685.01"]})


def test_path_layout(store, tmp_path):
    p = store.path_for("baostock", date(2026, 12, 27), "600519.SH", "bars")
    assert p == tmp_path / "raw" / "baostock" / "2026-12-27" / "600519.SH_bars.csv"


def test_save_writes_text_as_is(store):
    p = store.save(_df(), "baostock", date(2026, 12, 27), "600519.SH", "bars")
    assert p.read_text(encoding="utf-8").splitlines() == ["date,close", "2024-01-02,1685.01"]


def test_existing_file_is_never_overwritten(store):
    store.save(_df(), "baostock", date(2026, 12, 27), "600519.SH", "bars")
    changed = _df().assign(close="9999")
    with pytest.raises(RawFileExists):
        store.save(changed, "baostock", date(2026, 12, 27), "600519.SH", "bars")
    p = store.path_for("baostock", date(2026, 12, 27), "600519.SH", "bars")
    assert "9999" not in p.read_text(encoding="utf-8")


def test_list_files_sorted_by_download_date(store):
    store.save(_df(), "yfinance", date(2026, 12, 28), "AAPL", "bars")
    store.save(_df(), "yfinance", date(2026, 12, 27), "AAPL", "bars")
    files = store.list_files("yfinance", "AAPL", "bars")
    assert [d for d, _ in files] == [date(2026, 12, 27), date(2026, 12, 28)]


def test_read_returns_strings(store):
    store.save(_df(), "baostock", date(2026, 12, 27), "600519.SH", "bars")
    df = store.read("baostock", date(2026, 12, 27), "600519.SH", "bars")
    assert df.loc[0, "close"] == "1685.01"
