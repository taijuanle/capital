"""条件求值：比较、上穿、下穿、数据不足时的结果（宪章原则 IV）。"""

import numpy as np
import pandas as pd
import pytest

from backend.data.repository import SymbolData
from backend.strategies.components import Evaluator
from backend.strategies.definition import Condition, ConditionGroup
from backend.strategies.indicators import IndicatorInput


def _ev(close) -> Evaluator:
    close = np.asarray(close, dtype=float)
    bars = pd.DataFrame(
        {
            "date": list(pd.bdate_range("2024-01-01", periods=len(close)).date),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "preclose": np.r_[np.nan, close[:-1]],
            "volume": 1000,
            "trade_status": "TRADING",
            "is_st": False,
            "adj_factor_back": 1.0,
        }
    )
    data = SymbolData("X", bars)
    return Evaluator(IndicatorInput(data.view_at(data.last_date)))


def _c(op, value, indicator="close", params=None) -> Condition:
    return Condition(indicator=indicator, params=params or {}, op=op, value=value)


@pytest.mark.parametrize(
    "op,value,expected",
    [
        (">", 10, False),
        (">", 9.99, True),
        (">=", 10, True),
        ("<", 10, False),
        ("<=", 10, True),
        ("<", 10.01, True),
    ],
)
def test_compare_with_number(op, value, expected):
    assert _ev([8, 10]).check(_c(op, value)) is expected


@pytest.mark.parametrize(
    "close,op,expected",
    [
        ([9, 11], "cross_above", True),
        ([10, 11], "cross_above", True),  # 昨天刚好碰到也算从下方穿上
        ([11, 12], "cross_above", False),  # 昨天已经在上方
        ([9, 10], "cross_above", False),  # 今天只碰到、没有超过
        ([11, 9], "cross_below", True),
        ([10, 9], "cross_below", True),
        ([9, 8], "cross_below", False),
        ([11, 10], "cross_below", False),
    ],
)
def test_cross_number(close, op, expected):
    assert _ev(close).check(_c(op, 10)) is expected


def test_cross_needs_two_days():
    assert _ev([11]).check(_c("cross_above", 10)) is False


def test_cross_another_indicator():
    # 收盘价 [10,10,10,13]，3 日均线 [-,-,10,11]：最后一天收盘价从等于均线变成高于均线
    ev = _ev([10, 10, 10, 13])
    sma3 = {"indicator": "sma", "params": {"n": 3}}
    assert ev.check(_c("cross_above", sma3)) is True
    assert ev.check(_c("cross_below", sma3)) is False
    assert ev.check(_c(">", sma3)) is True


def test_missing_value_is_false():
    # 均线还算不出来时，任何比较都不成立
    ev = _ev([10, 11])
    assert ev.check(_c(">", 0, "sma", {"n": 5})) is False
    assert ev.check(_c("<", 1e9, "sma", {"n": 5})) is False
    assert ev.check(_c("cross_above", {"indicator": "sma", "params": {"n": 5}})) is False


def test_group_all_and_any():
    ev = _ev([8, 10])
    yes, no = _c(">", 5), _c(">", 50)
    assert ev.check_group(ConditionGroup(all=[yes], any=[])) is True
    assert ev.check_group(ConditionGroup(all=[yes, no])) is False
    assert ev.check_group(ConditionGroup(all=[yes], any=[no, yes])) is True
    assert ev.check_group(ConditionGroup(all=[yes], any=[no])) is False
    # 两者都为空表示无条件
    assert ev.check_group(ConditionGroup()) is True
