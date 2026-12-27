"""宪章原则 II：历史视图取不到 today 之后的数据；截断数据与完整数据在 today 及以前完全一致。"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.data.repository import SymbolData


def _bars(n=30):
    dates = pd.bdate_range("2024-01-01", periods=n).date
    close = np.linspace(10, 20, n).round(2)
    df = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "preclose": np.r_[np.nan, close[:-1]],
            "volume": 1000,
            "trade_status": "TRADING",
            "is_st": False,
            "adj_factor_back": 1.0,
        }
    )
    df.loc[20:, "adj_factor_back"] = 1.1
    df["adj_factor_fwd"] = df["adj_factor_back"] / df["adj_factor_back"].iloc[-1]
    return df


def test_view_stops_at_today():
    data = SymbolData("X", _bars())
    view = data.view_at(date(2024, 1, 10))
    assert view.today == date(2024, 1, 10)
    assert view.bars()["date"].max() == date(2024, 1, 10)
    assert len(view.close_adj) == len(view.bars())
    assert view.bars(3)["date"].tolist() == list(pd.bdate_range("2024-01-08", periods=3).date)


def test_view_at_non_session_uses_previous_day():
    data = SymbolData("X", _bars())
    assert data.view_at(date(2024, 1, 13)).today == date(2024, 1, 12)


@pytest.mark.parametrize("cut", [5, 19, 20, 25])
def test_truncated_data_gives_same_view(cut):
    full = _bars()
    today = full["date"].iloc[cut]
    a = SymbolData("X", full).view_at(today)
    b = SymbolData("X", full.iloc[: cut + 1].copy()).view_at(today)
    pd.testing.assert_frame_equal(a.bars(), b.bars())
    np.testing.assert_array_equal(a.close_adj, b.close_adj)


def test_view_hides_forward_adjust_factor():
    """前复权因子以最后一天为基准，含有之后的分红送股，决策时不能看到。"""
    view = SymbolData("X", _bars()).view_at(date(2024, 1, 10))
    assert "adj_factor_fwd" not in view.bars().columns


def test_view_arrays_are_read_only():
    view = SymbolData("X", _bars()).view_at(date(2024, 1, 10))
    with pytest.raises(ValueError):
        view.close_adj[0] = 0
