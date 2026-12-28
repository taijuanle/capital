"""美股估值手算核对（spec SC-004，research.md R2、R4）。

每个期望值都按 tests/fixtures/sec_*_eps.json 里的申报原文手算，算式写在注释里；
收盘价来自对应的行情夹具。
"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.data.fundamentals import FundamentalsError, daily_valuation, parse_companyfacts
from tests.conftest import FIXTURES, read_table

D = date.fromisoformat


def filings(sym: str) -> pd.DataFrame:
    raw = json.loads((FIXTURES / f"sec_{sym}_eps.json").read_text(encoding="utf-8"))
    return parse_companyfacts(raw, D("2026-12-28"))


def bars(name: str) -> pd.DataFrame:
    return read_table(name, "bars", ("date", "downloaded_at"))


def actions(name: str) -> pd.DataFrame:
    return read_table(name, "actions", ("ex_date", "downloaded_at"))


def row(val: pd.DataFrame, day: str) -> pd.Series:
    return val.set_index("date").loc[D(day)]


# ---- 解析 ----


def test_parse_keeps_quarters_and_years_from_10q_10k_only():
    f = filings("msft")
    assert set(f["period_kind"]) == {"Q", "FY"}
    assert all(str(x).startswith("10-") for x in f["form"])  # 8-K 里重复的年度数不用
    assert f["filed"].map(type).eq(date).all()
    q = f[(f["period_end"] == D("2024-03-31")) & (f["period_kind"] == "Q")]
    assert sorted(q["eps_diluted"]) == [2.94, 2.94]  # 原报和下一年的对比数各一条
    assert set(q["filed"]) == {D("2024-04-25"), D("2025-04-30")}
    # 半年、九个月累计期间丢弃
    spans = (pd.to_datetime(f["period_end"]) - pd.to_datetime(f["period_start"])).dt.days
    assert spans.between(80, 100).sum() + spans.between(350, 380).sum() == len(f)


def test_parse_falls_back_to_basic_and_diluted_per_filing():
    """基本与摊薄相同时公司只报 BasicAndDiluted；同一份申报两项都有时用摊薄。"""

    def fact(start, end, val, accn):
        return {"start": start, "end": end, "val": val, "filed": "2013-05-01",
                "form": "10-Q", "accn": accn}  # fmt: skip

    raw = {
        "facts": {
            "us-gaap": {
                "EarningsPerShareDiluted": {
                    "units": {"USD/shares": [fact("2013-01-01", "2013-03-31", 1.0, "a")]}
                },
                "EarningsPerShareBasicAndDiluted": {
                    "units": {
                        "USD/shares": [
                            fact("2013-01-01", "2013-03-31", 9.9, "a"),
                            fact("2012-10-01", "2012-12-31", 0.5, "a"),
                        ]
                    }
                },
            }
        }
    }
    f = parse_companyfacts(raw, D("2026-12-28")).set_index("period_end")
    assert f.loc[D("2013-03-31"), "eps_diluted"] == 1.0
    assert f.loc[D("2013-03-31"), "concept"] == "EarningsPerShareDiluted"
    assert f.loc[D("2012-12-31"), "eps_diluted"] == 0.5
    assert f.loc[D("2012-12-31"), "concept"] == "EarningsPerShareBasicAndDiluted"


def test_parse_without_diluted_eps_says_why():
    with pytest.raises(FundamentalsError, match="摊薄每股收益"):
        parse_companyfacts({"facts": {"ifrs-full": {}}}, D("2026-12-28"))


# ---- 手算核对：3 只股票各 3 个以上日期 ----


def test_aapl_filing_day_and_next_day():
    val = daily_valuation(bars("us_aapl_2024_q1"), actions("us_aapl_2024_q1"), filings("aapl"))
    # 区间第一天用的是 2023-11-03 公告的年报
    r = row(val, "2024-01-02")
    assert r["eps_ttm"] == pytest.approx(6.13, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(185.64 / 6.13, abs=1e-4)
    assert r["eps_filed"] == D("2023-11-03")
    # 2024-02-02 公告 2024 财年第一季度，当天还不能用：
    # 2023 财年 Q1 1.88 + Q2 1.52 + Q3 1.26 + Q4（6.13 − 1.88 − 1.52 − 1.26 = 1.47）= 6.13
    r = row(val, "2024-02-02")
    assert r["eps_ttm"] == pytest.approx(6.13, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(185.85 / 6.13, abs=1e-4)
    assert r["eps_period_end"] == D("2023-09-30")
    assert r["eps_filed"] == D("2023-11-03")
    # 下一个交易日起用新季报：1.52 + 1.26 + 1.47 + 2.18 = 6.43
    r = row(val, "2024-02-05")
    assert r["eps_ttm"] == pytest.approx(6.43, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(187.68 / 6.43, abs=1e-4)
    assert r["eps_period_end"] == D("2023-12-30")
    assert r["eps_filed"] == D("2024-02-02")


def test_msft_fourth_quarter_from_annual_report():
    val = daily_valuation(bars("us_msft_2024_07"), actions("us_msft_2024_07"), filings("msft"))
    # 07-24 用的是 2024-04-25 公告的第三季度季报，四季合计与 07-30 相同
    r = row(val, "2024-07-24")
    assert r["eps_ttm"] == pytest.approx(11.54, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(428.90 / 11.54, abs=1e-4)
    assert r["eps_period_end"] == D("2024-03-31")
    assert r["eps_filed"] == D("2024-04-25")
    # 07-30 年报公告当天：2023 财年 Q4（9.68 − 2.35 − 2.20 − 2.45 = 2.68）+ 2.99 + 2.93 + 2.94
    r = row(val, "2024-07-30")
    assert r["eps_ttm"] == pytest.approx(11.54, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(422.92 / 11.54, abs=1e-4)
    # 07-31：2024 财年 Q4 = 11.80 − 2.99 − 2.93 − 2.94 = 2.94，四季合计 11.80
    r = row(val, "2024-07-31")
    assert r["eps_ttm"] == pytest.approx(11.80, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(418.35 / 11.80, abs=1e-4)
    assert r["eps_period_end"] == D("2024-06-30")
    assert r["eps_filed"] == D("2024-07-30")


def test_nvda_split_keeps_pe_continuous():
    val = daily_valuation(bars("us_nvda_2024_06"), actions("us_nvda_2024_06"), filings("nvda"))
    # 拆股前 06-07：2.48 + 3.71 + Q4（11.93 − 0.82 − 2.48 − 3.71 = 4.92）+ 5.98 = 17.09
    before = row(val, "2024-06-07")
    assert before["eps_ttm"] == pytest.approx(17.09, abs=1e-9)
    assert before["pe_ttm"] == pytest.approx(1208.88 / 17.09, abs=1e-4)
    # 06-10 一拆十：这些财报都在拆股前公告，每股收益除以 10
    after = row(val, "2024-06-10")
    assert after["eps_ttm"] == pytest.approx(1.709, abs=1e-9)
    assert after["pe_ttm"] == pytest.approx(121.79 / 1.709, abs=1e-4)
    assert abs(after["pe_ttm"] / before["pe_ttm"] - 1) < 0.02


def test_nvda_restated_comparatives_replace_the_original():
    """08-28 的季报把 2024 财年 Q2 按拆股后口径重报为 0.25；从 08-29 起用重报值，不再除以 10。"""
    acts = pd.concat([actions("us_nvda_2024_06"), actions("us_nvda_2024_08")])
    val = daily_valuation(bars("us_nvda_2024_08"), acts, filings("nvda"))
    # 08-28 当天：0.248 + 0.371 + 0.492 + 0.598 = 1.709（都是拆股前公告，÷10）
    r = row(val, "2024-08-28")
    assert r["eps_ttm"] == pytest.approx(1.709, abs=1e-9)
    # 08-29：2024 财年 Q3 0.371 + Q4（1.193 − 0.082 − 0.25 − 0.371 = 0.49）+ 2025 财年 Q1 0.598
    #        + Q2 0.67 = 2.129
    r = row(val, "2024-08-29")
    assert r["eps_ttm"] == pytest.approx(2.129, abs=1e-9)
    assert r["pe_ttm"] == pytest.approx(117.59 / 2.129, abs=1e-4)
    assert r["eps_filed"] == D("2024-08-28")


# ---- 规则 ----


def _q(start: str, end: str, eps: float, filed: str, kind: str = "Q") -> dict:
    return {
        "period_start": D(start),
        "period_end": D(end),
        "period_kind": kind,
        "eps_diluted": eps,
        "filed": D(filed),
        "form": "10-Q" if kind == "Q" else "10-K",
        "accn": f"x-{end}-{filed}",
        "source": "sec",
        "downloaded_at": D("2026-12-28"),
    }


def _bars(days: list[str], close: float = 100.0) -> pd.DataFrame:
    return pd.DataFrame({"date": [D(d) for d in days], "close": [close] * len(days)})


FOUR = [
    _q("2023-01-01", "2023-03-31", 1.0, "2023-04-20"),
    _q("2023-04-01", "2023-06-30", 1.0, "2023-07-20"),
    _q("2023-07-01", "2023-09-30", 1.0, "2023-10-20"),
    _q("2023-10-01", "2023-12-31", 1.0, "2024-01-20"),
]


def test_four_quarters_give_a_value():
    val = daily_valuation(_bars(["2024-01-22"]), pd.DataFrame(), pd.DataFrame(FOUR))
    assert val["eps_ttm"].iat[0] == pytest.approx(4.0)
    assert val["pe_ttm"].iat[0] == pytest.approx(25.0)


def test_losses_give_no_pe_but_keep_eps():
    rows = [dict(r) for r in FOUR]
    rows[3]["eps_diluted"] = -3.5
    val = daily_valuation(_bars(["2024-01-22"]), pd.DataFrame(), pd.DataFrame(rows))
    assert val["eps_ttm"].iat[0] == pytest.approx(-0.5)
    assert np.isnan(val["pe_ttm"].iat[0])


def test_gap_in_quarters_gives_no_value():
    rows = [FOUR[0], FOUR[1], FOUR[3], _q("2024-01-01", "2024-03-31", 1.0, "2024-04-20")]
    val = daily_valuation(_bars(["2024-04-22"]), pd.DataFrame(), pd.DataFrame(rows))
    assert np.isnan(val["eps_ttm"].iat[0]) and np.isnan(val["pe_ttm"].iat[0])


def test_fourth_quarter_needs_all_three_earlier_quarters():
    fy = _q("2023-01-01", "2023-12-31", 4.4, "2024-02-10", "FY")
    rows = [FOUR[0], FOUR[1], FOUR[2], fy]
    val = daily_valuation(_bars(["2024-02-12"]), pd.DataFrame(), pd.DataFrame(rows))
    assert val["eps_ttm"].iat[0] == pytest.approx(4.4)  # Q4 = 4.4 − 3
    val = daily_valuation(_bars(["2024-02-12"]), pd.DataFrame(), pd.DataFrame([FOUR[0], fy]))
    assert np.isnan(val["eps_ttm"].iat[0])


def test_stale_filings_give_no_value():
    """最近一季的期末已过去 200 天以上（公司停止申报等），不再沿用旧的四季合计。"""
    val = daily_valuation(_bars(["2024-01-22", "2024-08-01"]), pd.DataFrame(), pd.DataFrame(FOUR))
    assert val["eps_ttm"].iat[0] == pytest.approx(4.0)
    assert np.isnan(val["eps_ttm"].iat[1])


def test_no_filings_known_yet():
    val = daily_valuation(_bars(["2023-01-03"]), pd.DataFrame(), pd.DataFrame(FOUR))
    assert np.isnan(val["pe_ttm"].iat[0])
    assert val["eps_filed"].isna().iat[0]
