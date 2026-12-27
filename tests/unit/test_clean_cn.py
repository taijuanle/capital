"""A 股清洗（clean.build_cn）：字段统一、缺失不补、复权因子、多次下载合并。"""

from datetime import date

import pandas as pd
import pytest

from backend.data.clean import build_cn

COLS = ["date", "open", "high", "low", "close", "preclose", "volume", "amount"]
COLS += ["tradestatus", "isST", "peTTM", "pbMRQ"]


def _raw(rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=COLS).astype(str)


ROWS = [
    ["2024-06-03", "10", "10.5", "9.8", "10", "9.9", "1000", "10000", "1", "0", "20", "3"],
    # 除息日：前一日收盘 10，前收盘价 9.5（每股分红 0.5）
    ["2024-06-04", "9.6", "9.8", "9.4", "9.5", "9.5", "", "9000", "1", "0", "19", "2.9"],
    ["2024-06-05", "9.5", "9.5", "9.5", "9.5", "9.5", "0", "0", "0", "0", "", ""],
]


def test_fields_and_missing_values_are_kept_missing():
    r = build_cn("X.SH", [(date(2024, 6, 6), _raw(ROWS), None)])
    b = r.bars
    assert list(b["date"]) == [date(2024, 6, d) for d in (3, 4, 5)]
    # 成交量缺失保留为空，不填 0
    assert pd.isna(b.loc[1, "volume"]) and b.loc[0, "volume"] == 1000
    assert list(b["trade_status"]) == ["TRADING", "TRADING", "SUSPENDED"]
    assert set(b["source"]) == {"baostock"} and set(b["downloaded_at"]) == {date(2024, 6, 6)}
    assert pd.isna(r.valuation.loc[2, "pe_ttm"])


def test_adjust_factor_from_preclose():
    b = build_cn("X.SH", [(date(2024, 6, 6), _raw(ROWS), None)]).bars
    # 除息日比例 = 前一日收盘 10 / 前收盘价 9.5；之后的日子不再变化
    ratio = 10 / 9.5
    assert list(b["adj_factor_back"]) == pytest.approx([1, ratio, ratio])
    # 后复权收盘价：除息不算下跌
    assert b.loc[1, "close"] * b.loc[1, "adj_factor_back"] == pytest.approx(10)


def test_earliest_download_wins():
    later = [list(r) for r in ROWS]
    later[0][4] = "99"  # 后来的下载把同一天的收盘价改了
    r = build_cn(
        "X.SH",
        [(date(2024, 6, 6), _raw(ROWS), None), (date(2024, 7, 1), _raw(later), None)],
    )
    assert r.bars.loc[0, "close"] == 10
    assert r.bars.loc[0, "downloaded_at"] == date(2024, 6, 6)
