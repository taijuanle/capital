"""BaoStock 按配置的 board: INDEX 判断指数（FR-023）。"""

import contextlib
from datetime import date

import pandas as pd

from backend.config import load_config
from backend.data.sources import baostock_source
from backend.data.update import primary_source


def _fake_baostock(monkeypatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(baostock_source, "session", contextlib.nullcontext)
    monkeypatch.setattr(baostock_source, "_collect", lambda rs: pd.DataFrame({"x": []}))

    def k_data(code, fields, **kw):
        calls.append(f"bars:{fields}")

    monkeypatch.setattr(baostock_source.bs, "query_history_k_data_plus", k_data)
    monkeypatch.setattr(
        baostock_source.bs, "query_adjust_factor", lambda **kw: calls.append("adjust")
    )
    monkeypatch.setattr(
        baostock_source.bs, "query_dividend_data", lambda **kw: calls.append("dividend")
    )
    return calls


def test_index_uses_index_fields(monkeypatch):
    calls = _fake_baostock(monkeypatch)
    src = baostock_source.BaostockSource(is_index=lambda s: s == "000905.SH")
    bundle = src.fetch("000905.SH", date(2024, 1, 2), date(2024, 1, 5))
    assert calls == [f"bars:{baostock_source.INDEX_FIELDS}"]
    assert set(bundle.tables) == {"bars"}


def test_stock_uses_stock_fields(monkeypatch):
    calls = _fake_baostock(monkeypatch)
    src = baostock_source.BaostockSource(is_index=lambda s: False)
    bundle = src.fetch("000300.SH", date(2024, 1, 2), date(2024, 1, 5))
    assert calls[0] == f"bars:{baostock_source.STOCK_FIELDS}"
    assert "adjust" in calls and "dividend" in calls
    assert {"bars", "adjust_factor", "dividends"} <= set(bundle.tables)


def test_update_passes_board_from_config():
    cfg = load_config()
    index_src = primary_source(cfg.universe.get("000300.SH"), cfg)
    stock_src = primary_source(cfg.universe.get("600519.SH"), cfg)
    assert index_src.is_index("000300.SH")
    assert not stock_src.is_index("600519.SH")
    assert not hasattr(baostock_source, "INDEX_SYMBOLS")
