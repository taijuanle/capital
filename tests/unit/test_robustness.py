"""参数网格的展开和汇总（spec.md US1）。数字都按手算核对。"""

from datetime import date
from decimal import Decimal

import pytest

from backend.analysis.robustness import (
    MAX_COMBOS,
    AxisError,
    TooManyCombos,
    combos,
    expand_axes,
    halves,
    neighbors,
    summarize,
    yearly,
)
from backend.engine.objects import DailySnapshot

SPECS = {
    "drawdown_entry": {"label": "开始建仓的回撤", "type": "percent", "min": 0.05, "max": 0.8},
    "drawdown_step": {"label": "每再跌多少加一档", "type": "percent", "min": 0.02, "max": 0.5},
    "lookback_years": {"label": "高点回看年数", "type": "int", "min": 1, "max": 10},
    "mode": {"label": "方式", "type": "choice", "choices": ["a", "b"]},
}
CURRENT = {"drawdown_entry": 0.3, "drawdown_step": 0.1, "lookback_years": 3, "mode": "a"}


def _axis(param, a, b, step):
    return {"param": param, "from": a, "to": b, "step": step}


def test_expand_percent_axis_has_exact_values():
    (ax,) = expand_axes([_axis("drawdown_entry", 0.2, 0.4, 0.05)], SPECS, CURRENT)
    assert ax.values == [0.2, 0.25, 0.3, 0.35, 0.4]
    assert ax.label == "开始建仓的回撤"


def test_current_value_is_added_and_sorted():
    (ax,) = expand_axes([_axis("drawdown_entry", 0.2, 0.4, 0.15)], SPECS, CURRENT)
    assert ax.values == [0.2, 0.3, 0.35]


def test_int_axis_rounds_and_dedupes():
    (ax,) = expand_axes([_axis("lookback_years", 1, 4, 0.5)], SPECS, CURRENT)
    assert ax.values == [1, 2, 3, 4]
    assert all(isinstance(v, int) for v in ax.values)


def test_int_axis_tiny_step_counts_after_rounding():
    (ax,) = expand_axes([_axis("lookback_years", 1, 10, 0.001)], SPECS, CURRENT)
    assert ax.values == list(range(1, 11))


def test_combos_cover_the_product_in_order():
    axes = expand_axes(
        [_axis("drawdown_entry", 0.2, 0.3, 0.1), _axis("lookback_years", 2, 3, 1)], SPECS, CURRENT
    )
    assert combos(axes) == [
        {"drawdown_entry": 0.2, "lookback_years": 2},
        {"drawdown_entry": 0.2, "lookback_years": 3},
        {"drawdown_entry": 0.3, "lookback_years": 2},
        {"drawdown_entry": 0.3, "lookback_years": 3},
    ]


def test_too_many_combinations_reports_count():
    with pytest.raises(TooManyCombos) as e:
        expand_axes(
            [_axis("drawdown_entry", 0.05, 0.8, 0.01), _axis("drawdown_step", 0.02, 0.5, 0.01)],
            SPECS,
            CURRENT,
        )
    assert e.value.count == 76 * 49
    assert e.value.limit == MAX_COMBOS


@pytest.mark.parametrize(
    "axes,word",
    [
        ([], "1 到 2"),
        ([_axis("lookback_years", 1, 2, 1)] * 2, "重复"),
        ([_axis("nope", 1, 2, 1)], "nope"),
        ([_axis("mode", 1, 2, 1)], "数值"),
        ([_axis("lookback_years", 3, 2, 1)], "起点"),
        ([_axis("lookback_years", 1, 2, 0)], "步长"),
        ([_axis("drawdown_entry", 0.01, 0.3, 0.1)], "0.05"),
        (
            [
                _axis("lookback_years", 1, 2, 1),
                _axis("drawdown_entry", 0.2, 0.3, 0.1),
                _axis("drawdown_step", 0.1, 0.2, 0.1),
            ],
            "1 到 2",
        ),
    ],
)
def test_bad_axes(axes, word):
    with pytest.raises(AxisError, match=word):
        expand_axes(axes, SPECS, CURRENT)


def _row(a, b, vs, first=0.0, second=0.0, trades=1):
    return {
        "params": {"x": a, "y": b},
        "total_return": vs + 0.1,
        "vs_buy_hold": vs,
        "first_half": {"total_return": first, "vs_buy_hold": first, "fills": trades},
        "second_half": {"total_return": second, "vs_buy_hold": second, "fills": trades},
    }


def test_summary_counts_and_quartiles():
    rows = [_row(1, 1, -0.2), _row(1, 2, 0.1), _row(2, 1, 0.3), _row(2, 2, 0.0)]
    s = summarize(rows)
    assert s["count"] == 4
    assert s["beat_count"] == 2  # 0 不算跑赢
    assert s["beat_ratio"] == 0.5
    assert s["vs_buy_hold_median"] == pytest.approx(0.05)
    assert s["vs_buy_hold_q1"] == pytest.approx(-0.05)
    assert s["vs_buy_hold_q3"] == pytest.approx(0.15)
    assert s["best"]["params"] == {"x": 2, "y": 1}


class _Ax:
    def __init__(self, param, label, values):
        self.param, self.label, self.values = param, label, values


def test_neighbors_two_axes():
    axes = [_Ax("x", "甲", [1, 2, 3]), _Ax("y", "乙", [1, 2, 3])]
    rows = [_row(a, b, a * 10 + b) for a in (1, 2, 3) for b in (1, 2, 3)]
    out = neighbors(rows, axes, {"x": 2, "y": 3})
    got = {n["where"]: n["vs_buy_hold"] for n in out}
    assert got == {"当前": 23, "甲 小一档": 13, "甲 大一档": 33, "乙 小一档": 22}


def test_neighbors_one_axis_at_edge():
    axes = [_Ax("x", "甲", [1, 2, 3])]
    rows = [{"params": {"x": a}, "vs_buy_hold": a, "total_return": a} for a in (1, 2, 3)]
    got = {n["where"]: n["vs_buy_hold"] for n in neighbors(rows, axes, {"x": 1})}
    assert got == {"当前": 1, "甲 大一档": 2}


def test_halves_rank_first_best_in_second_half():
    rows = [
        _row(1, 1, 0, first=0.5, second=-0.1),
        _row(1, 2, 0, first=0.2, second=0.3),
        _row(2, 1, 0, first=0.1, second=0.0),
    ]
    h = halves(rows, date(2023, 1, 3))
    assert h["split_date"] == "2023-01-03"
    assert h["first_best"] == {"x": 1, "y": 1}
    assert h["first_best_first"]["vs_buy_hold"] == 0.5
    assert h["first_best_second"]["vs_buy_hold"] == -0.1
    assert h["second_rank"] == 3
    assert h["second_count"] == 3


def test_halves_without_any_trade_in_first_half():
    rows = [_row(1, 1, 0, trades=0), _row(1, 2, 0, trades=0)]
    h = halves(rows, date(2023, 1, 3))
    assert h["first_best"] is None
    assert "没有成交" in h["note"]


def test_halves_and_summary_without_any_result():
    rows = [{"params": {"x": 1, "y": 1}, "vs_buy_hold": None, "total_return": None}]
    assert summarize(rows)["count"] == 0
    h = halves(rows, date(2023, 1, 3))
    assert h["first_best"] is None
    assert "无法比较" in h["note"]


def _snap(d, eq, bh):
    return DailySnapshot(
        date=d,
        close=Decimal(1),
        cash=Decimal(eq),
        quantity=0,
        market_value=Decimal(0),
        equity=Decimal(eq),
        position_pct=Decimal(0),
        buy_hold_equity=Decimal(bh),
    )


def test_yearly_chains_from_previous_year_end():
    snaps = [
        _snap(date(2021, 8, 2), 100, 100),
        _snap(date(2021, 12, 31), 110, 120),
        _snap(date(2022, 1, 4), 110, 120),
        _snap(date(2022, 12, 30), 99, 150),
        _snap(date(2023, 1, 3), 99, 150),
        _snap(date(2023, 6, 30), 99, 150),
    ]
    y = yearly(snaps, Decimal(100))
    rows = {r["year"]: r for r in y["rows"]}
    assert rows[2021]["strategy_return"] == pytest.approx(0.10)
    assert rows[2021]["buy_hold_return"] == pytest.approx(0.20)
    assert rows[2021]["partial"] and rows[2021]["days"] == 2
    assert rows[2022]["strategy_return"] == pytest.approx(-0.1)
    assert rows[2022]["buy_hold_return"] == pytest.approx(0.25)
    assert not rows[2022]["partial"]
    assert rows[2023]["strategy_return"] == 0.0
    assert rows[2023]["partial"]
    assert y["years"] == 3 and y["beat_years"] == 0
