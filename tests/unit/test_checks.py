"""数据检查（data-model.md DataCheckResult）：每种检查一个用例，加状态汇总。"""

from datetime import date, timedelta

import pandas as pd

from backend.config import get_config
from backend.data.checks import (
    check_duplicates,
    check_jumps,
    check_missing_days,
    check_ohlc,
    check_source_diff,
    check_valuation,
    explain,
    run_checks,
    status_of,
)

D0 = date(2024, 1, 2)
CN = get_config().markets["CN"].limit_pct


def _bars(closes, start=D0, **cols) -> pd.DataFrame:
    days = [start + timedelta(days=i) for i in range(len(closes))]
    df = pd.DataFrame(
        {
            "date": days,
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "trade_status": "TRADING",
            "is_st": False,
            "adj_factor_back": 1.0,
        }
    )
    for k, v in cols.items():
        df[k] = v
    return df


def _sessions(n, start=D0):
    return [start + timedelta(days=i) for i in range(n)]


def test_missing_day_merges_consecutive_days():
    bars = _bars([10.0] * 10).drop(index=[3, 4, 7]).reset_index(drop=True)
    r = check_missing_days("X", bars, _sessions(10))
    assert [(x.check, x.severity) for x in r] == [("MISSING_DAY", "WARN")] * 2
    assert r[0].date == D0 + timedelta(days=3)
    assert r[0].detail == {"to": (D0 + timedelta(days=4)).isoformat(), "days": 2}
    assert r[1].detail["days"] == 1


def test_missing_day_ignores_days_outside_data_range():
    bars = _bars([10.0] * 5, start=D0 + timedelta(days=2))
    assert check_missing_days("X", bars, _sessions(10)) == []


def test_ohlc_order():
    bars = _bars([10.0, 10.0, 10.0])
    bars.loc[1, "high"] = 9.5  # 最高价低于收盘价
    r = check_ohlc("X", bars)
    assert len(r) == 1
    assert (r[0].check, r[0].severity, r[0].date) == ("OHLC_ORDER", "ERROR", D0 + timedelta(1))


def test_ohlc_empty_price_and_suspended_day():
    bars = _bars([10.0, 10.0, 10.0])
    bars.loc[1, "close"] = float("nan")
    bars.loc[2, ["high", "low"]] = [0.0, 0.0]
    bars.loc[2, "trade_status"] = "SUSPENDED"  # 停牌日不检查价格
    r = check_ohlc("X", bars)
    assert [(x.date, x.detail) for x in r] == [(D0 + timedelta(1), {"note": "价格为空"})]


def test_missing_preclose_is_reported():
    bars = _bars([10.0, 10.0, 10.0], preclose=[float("nan"), float("nan"), 10.0])
    r = check_ohlc("X", bars)
    # 第一天没有前收盘价是正常的，只报第二天
    assert [(x.date, x.severity) for x in r] == [(D0 + timedelta(1), "WARN")]
    assert "按没有除权除息处理" in r[0].detail["note"]


def test_abnormal_jump_on_non_limit_day():
    closes = [10.0] * 8 + [11.5] + [11.5] * 3  # 主板单日涨 15%，超过 10% 涨停
    r = check_jumps("X", _bars(closes), "MAIN", CN)
    assert len(r) == 1
    assert (r[0].check, r[0].severity) == ("ABNORMAL_JUMP", "WARN")
    assert r[0].detail["change"] == 0.15


def test_limit_up_day_is_not_a_jump():
    closes = [10.0] * 8 + [11.0, 12.1]  # 两个涨停
    assert check_jumps("X", _bars(closes), "MAIN", CN) == []
    assert check_jumps("X", _bars([10.0] * 8 + [11.9]), "CHINEXT", CN) == []


def test_chinext_limit_follows_the_date():
    """创业板 2020-08-24 起涨跌幅从 10% 改为 20%：之前涨 15% 是异常，之后不是。"""
    closes = [10.0] * 8 + [11.5]
    before = check_jumps("X", _bars(closes, start=date(2020, 6, 1)), "CHINEXT", CN)
    assert [r.detail["limit"] for r in before] == [0.105]
    assert check_jumps("X", _bars(closes, start=date(2020, 9, 1)), "CHINEXT", CN) == []


def test_jump_respects_adjustment_and_new_listing():
    # 10 送 10：价格减半，后复权因子翻倍，不算跳变
    bars = _bars([20.0] * 8 + [10.0] * 2)
    bars.loc[8:, "adj_factor_back"] = 2.0
    assert check_jumps("X", bars, "MAIN", CN) == []
    # 上市前 5 天不设涨跌幅
    assert check_jumps("X", _bars([10.0, 14.4, 20.0, 25.0, 30.0, 30.0]), "MAIN", CN) == []


def test_st_and_us_thresholds():
    st = _bars([10.0] * 6 + [10.8], is_st=True)
    assert len(check_jumps("X", st, "MAIN", CN)) == 1
    # 2020-08-24 之后创业板 ST 也是 20%
    st_chinext = _bars([10.0] * 6 + [11.5], start=date(2024, 1, 2), is_st=True)
    assert check_jumps("X", st_chinext, "CHINEXT", CN) == []
    assert check_jumps("X", _bars([10.0, 14.0]), "US") == []
    assert len(check_jumps("X", _bars([10.0, 16.0]), "US")) == 1


def test_source_diff_over_half_percent():
    bars = _bars([10.0] * 6)
    verify = pd.DataFrame(
        {
            "date": [d.isoformat() for d in bars["date"]],
            "close": ["10.0", "10.04", "10.06", "10.08", "10.0", "9.9"],
        }
    )
    r = check_source_diff("X", bars, verify, "akshare_sina")
    assert [(x.check, x.severity, x.date) for x in r] == [
        ("SOURCE_DIFF", "WARN", D0 + timedelta(2)),
        ("SOURCE_DIFF", "WARN", D0 + timedelta(5)),
    ]
    assert r[0].detail["days"] == 2
    assert r[0].detail["at"] == (D0 + timedelta(3)).isoformat()
    assert r[0].detail["close_verify"] == 10.08
    assert r[0].detail["source"] == "akshare_sina"


def _verify_from(bars: pd.DataFrame) -> pd.DataFrame:
    v = bars[["date", "open", "high", "low", "close"]].copy()
    v["date"] = v["date"].map(date.isoformat)
    return v


def test_source_diff_shifted_day_is_info():
    # 2014-07-15 新浪的微软日线是 07-16 那一天的，07-16 本身缺失
    bars = _bars([100.0, 101.0, 102.0, 106.0, 107.0])
    verify = _verify_from(bars)
    verify.loc[2, ["open", "high", "low", "close"]] = bars.loc[
        3, ["open", "high", "low", "close"]
    ].to_numpy()
    verify = verify.drop(index=3)
    r = check_source_diff("X", bars, verify, "s")
    assert [(x.severity, x.date, x.detail["reason"]) for x in r] == [
        ("INFO", D0 + timedelta(2), "SHIFTED")
    ]
    assert r[0].explanation
    assert status_of([x.to_dict() for x in r]) == "OK"


def test_source_diff_repeated_bar_is_info():
    # 2010-10-12 到 10-14 新浪的英伟达日线三天完全相同
    bars = _bars([100.0, 101.0, 104.0, 106.0, 107.0])
    verify = _verify_from(bars)
    for i in (2, 3):
        verify.loc[i, ["open", "high", "low", "close"]] = verify.loc[
            1, ["open", "high", "low", "close"]
        ].to_numpy()
    r = check_source_diff("X", bars, verify, "s")
    assert [(x.severity, x.date, x.detail["days"], x.detail["reason"]) for x in r] == [
        ("INFO", D0 + timedelta(2), 2, "REPEATED")
    ]


def test_source_diff_constant_ratio_stays_warn():
    # 校验源早期价格按之后的拆股调整过：比值恒为 2，不能证明是谁的错
    bars = _bars([20.0, 21.0, 22.0])
    verify = _verify_from(bars)
    verify[["open", "high", "low", "close"]] = verify[["open", "high", "low", "close"]] / 2
    r = check_source_diff("X", bars, verify, "s")
    assert [
        (x.severity, x.detail["days"], x.detail["ratio"], x.detail["verify_in_range"]) for x in r
    ] == [("WARN", 3, 2.0, 0.0)]


def test_source_diff_only_compares_common_days():
    bars = _bars([10.0] * 3)
    verify = pd.DataFrame({"date": ["2023-12-29", D0.isoformat()], "close": ["50", "10"]})
    assert check_source_diff("X", bars, verify, "s") == []
    assert check_source_diff("X", bars, None, "s") == []


def test_duplicate_date():
    bars = pd.concat([_bars([10.0, 10.0]), _bars([10.0], start=D0 + timedelta(1))])
    r = check_duplicates("X", bars.reset_index(drop=True))
    assert [(x.check, x.severity, x.date) for x in r] == [("DUPLICATE", "ERROR", D0 + timedelta(1))]


def test_explain_matches_symbol_check_and_range():
    bars = _bars([10.0] * 8 + [11.5, 11.5, 13.3])
    notes = [
        {
            "symbol": "X",
            "check": "ABNORMAL_JUMP",
            "date": str(D0 + timedelta(8)),
            "explanation": "复牌",
        },
        {"symbol": "Y", "check": "ABNORMAL_JUMP", "explanation": "别的股票"},
    ]
    r = run_checks("X", "MAIN", bars, _sessions(11), notes=notes, limit_rules=CN)
    assert [x.explanation for x in r] == ["复牌", None]
    ranged = [
        {
            "symbol": "X",
            "check": "ABNORMAL_JUMP",
            "from": "2024-01-01",
            "to": "2024-12-31",
            "explanation": "全年",
        }
    ]
    assert [x.explanation for x in explain(r, ranged)] == ["全年", "全年"]


def test_status_rules():
    ok = {"severity": "WARN", "explanation": "已解释"}
    assert status_of([]) == "OK"
    assert status_of([ok]) == "OK"
    assert status_of([ok, {"severity": "WARN", "explanation": None}]) == "CHECK"
    assert status_of([ok, {"severity": "ERROR", "explanation": "x"}]) == "UNAVAILABLE"
    assert status_of([{"severity": "INFO", "explanation": None}]) == "OK"


def _val(pe, eps=1.0):
    return pd.DataFrame(
        {
            "date": [D0, D0 + timedelta(days=1)],
            "pe_ttm": [30.0, pe],
            "eps_ttm": [eps, eps],
            "eps_filed": [date(2023, 11, 3)] * 2,
        }
    )


def test_valuation_close_to_reference_passes():
    assert check_valuation("AAPL", _val(30.0), {"trailingPE": 31.5, "trailingEps": 6.0}, "yf") == []


def test_valuation_far_from_reference_warns_on_last_day():
    (r,) = check_valuation("AAPL", _val(30.0), {"trailingPE": 40.0, "trailingEps": 6.0}, "yf")
    assert (r.check, r.severity, r.date) == ("VALUATION_DIFF", "WARN", D0 + timedelta(days=1))
    assert r.detail["diff"] == 0.25 and r.detail["pe_verify"] == 40.0
    assert r.detail["eps_filed"] == "2023-11-03"


def test_valuation_missing_on_one_side_warns():
    (r,) = check_valuation("AAPL", _val(float("nan"), -1.0), {"trailingPE": 40.0}, "yf")
    assert r.detail["note"] == "本地没有市盈率，核对源有"
    assert check_valuation("AAPL", _val(float("nan"), -1.0), {"trailingEps": -1.0}, "yf") == []
    assert check_valuation("AAPL", _val(30.0), None, "yf") == []
