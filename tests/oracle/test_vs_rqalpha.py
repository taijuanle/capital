"""与 RQAlpha 对拍 A 股规则：涨跌停价、费用、T+1。

- 涨跌停价：引擎每天算出的价格，对照 RQAlpha 数据包里交易所公布的 limit_up / limit_down。
  顺带对照两边的前收盘价和开高低收，查数据本身有没有问题。
- 费用：四个对拍用例里的每一笔成交，用 RQAlpha 的 StockTransactionCostDecider 算佣金和印花税。
- T+1：同一天买入的股票当天卖不出，下一个交易日才能卖。

数据包要先下载（约 3.4 GB，不提交）：uv run rqalpha download-bundle -d .rqalpha
没有数据包时，只跑费用对拍。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from common import CASES_DIR, cent, load_cases

BUNDLE = Path(__file__).resolve().parent / ".rqalpha" / "bundle"
needs_bundle = pytest.mark.skipif(not BUNDLE.exists(), reason="没有下载 RQAlpha 数据包")

LIMIT_FILES = sorted(CASES_DIR.glob("limits_*.json"))


def rq_symbol(symbol: str) -> str:
    code, ex = symbol.split(".")
    return f"{code}.{'XSHG' if ex == 'SH' else 'XSHE'}"


def _dec(x: float) -> Decimal:
    return Decimal(str(round(float(x), 4))).normalize()


# ---- 涨跌停价 ----


def _bundle_rows(symbol: str) -> dict[str, dict]:
    import h5py

    with h5py.File(BUNDLE / "stocks.h5", "r") as f:
        arr = f[rq_symbol(symbol)][:]
    out = {}
    for r in arr:
        d = str(int(r["datetime"]))[:8]
        out[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = {k: float(r[k]) for k in arr.dtype.names}
    return out


def compare_limits(case: dict) -> dict:
    """返回 {比较天数, 不一致: [(日期, 字段, 我们, RQAlpha)]}"""
    rq = _bundle_rows(case["symbol"])
    days = 0
    diffs = []
    for b in case["bars"]:
        r = rq.get(b["date"])
        if r is None or b["limit_up"] is None or b["trade_status"] != "TRADING":
            continue
        days += 1
        for ours_key, rq_key in (
            ("preclose", "prev_close"),
            ("limit_up", "limit_up"),
            ("limit_down", "limit_down"),
        ):
            a, z = cent(Decimal(b[ours_key])), cent(_dec(r[rq_key]))
            if a != z:
                diffs.append((b["date"], ours_key, a, z))
    return {"days": days, "diffs": diffs}


# 2007 年以前，数据包里有些天涨停价向上、跌停价向下取整（沪深都有），我们统一按现行的四舍五入。
# 前收盘价两边一致，只差 0.01 元且方向朝外，这几天价格都离涨跌停很远。
OLD_ROUNDING_BEFORE = "2007-01-01"


def old_rounding(day: str, key: str, ours: Decimal, theirs: Decimal) -> bool:
    outward = theirs - ours if key == "limit_up" else ours - theirs
    return day < OLD_ROUNDING_BEFORE and outward == Decimal("0.01")


@needs_bundle
@pytest.mark.parametrize("path", LIMIT_FILES, ids=[p.stem for p in LIMIT_FILES])
def test_price_limits_match_rqalpha(path):
    import json

    case = json.loads(path.read_text(encoding="utf-8"))
    res = compare_limits(case)
    assert res["days"] > 1000
    assert not [d for d in res["diffs"] if d[1] == "preclose"], "前收盘价不一致"

    bars = {b["date"]: b for b in case["bars"]}
    unexplained = []
    for day, key, ours, theirs in res["diffs"]:
        b = bars[day]
        far = Decimal(b["high"]) < Decimal(b["limit_up"]) and Decimal(b["low"]) > Decimal(
            b["limit_down"]
        )
        if old_rounding(day, key, ours, theirs) and far:
            continue
        unexplained.append((day, key, ours, theirs))
    assert not unexplained, (
        f"{case['symbol']} 涨跌停价不一致 {len(unexplained)} 天：{unexplained[:5]}"
    )


# 与数据包收盘价不一致的日子，都在 2014 年以前，第一版默认区间（2020 年起）不受影响。
# 这些天新浪的收盘价都与我们（BaoStock）一致，差异在数据包一侧；多只股票集中在同几天。
# 新出现的不一致会让测试失败，需要查清后再登记。
KNOWN_BAR_DIFFS = {
    "000858.SZ": {"2006-12-18", "2006-12-22", "2007-04-19", "2008-07-09", "2011-12-19"},
    "002594.SZ": {"2011-12-19", "2013-11-13"},
    "600276.SH": {"2005-03-14", "2006-11-06", "2007-04-19", "2007-06-13", "2007-11-07"},
    "600809.SH": {"2006-11-27", "2007-04-18", "2007-04-19"},
    "600519.SH": {
        "2005-03-14",
        "2006-12-01",
        "2007-01-22",
        "2007-04-13",
        "2007-04-19",
        "2007-06-13",
        "2007-11-07",
        "2008-08-07",
        "2013-11-13",
    },
}


def compare_bars(case: dict) -> list[tuple]:
    rq = _bundle_rows(case["symbol"])
    diffs = []
    for b in case["bars"]:
        r = rq.get(b["date"])
        if r is None or b["trade_status"] != "TRADING":
            continue
        for k in ("open", "high", "low", "close"):
            if abs(Decimal(b[k]) - _dec(r[k])) > Decimal("0.01"):
                diffs.append((b["date"], k, b[k], r[k]))
    return diffs


@needs_bundle
@pytest.mark.parametrize("path", LIMIT_FILES, ids=[p.stem for p in LIMIT_FILES])
def test_bars_match_rqalpha(path):
    """两家数据源的不复权开高低收应当一致（差 0.01 以内），已登记的旧数据差异除外。"""
    import json

    case = json.loads(path.read_text(encoding="utf-8"))
    known = KNOWN_BAR_DIFFS.get(case["symbol"], set())
    diffs = [d for d in compare_bars(case) if d[0] not in known]
    assert not diffs, f"{case['symbol']} 行情不一致 {len(diffs)} 处：{diffs[:5]}"


# ---- 费用 ----


class _Bus:
    def add_listener(self, *args, **kwargs):
        pass


def rqalpha_fees(side: str, price: Decimal, qty: int, day: date) -> tuple[Decimal, Decimal]:
    from rqalpha.const import INSTRUMENT_TYPE, POSITION_EFFECT, SIDE
    from rqalpha.environment import Environment
    from rqalpha.interface import TransactionCostArgs
    from rqalpha.mod.rqalpha_mod_sys_transaction_cost.deciders import (
        StockTransactionCostDecider,
    )

    # 构造时会取运行环境，但股票费用的计算用不到它
    with patch.object(Environment, "get_instance", return_value=None):
        # RQAlpha 的基准佣金率是万 8，乘以 0.3125 得到万 2.5
        decider = StockTransactionCostDecider(0.3125, 5, 1, True, _Bus())
    decider._update_tax_rate(SimpleNamespace(trading_dt=datetime(day.year, day.month, day.day)))
    args = TransactionCostArgs(
        instrument=SimpleNamespace(type=INSTRUMENT_TYPE.CS),
        price=float(price),
        quantity=qty,
        side=SIDE.BUY if side == "BUY" else SIDE.SELL,
        position_effect=POSITION_EFFECT.OPEN if side == "BUY" else POSITION_EFFECT.CLOSE,
    )
    cost = decider.calc(args)
    return cent(_dec(cost.commission)), cent(_dec(cost.tax))


FILLS = [(c["case"], f) for c in load_cases() for f in c["fills"]]


@pytest.mark.parametrize(
    "fill", [f for _, f in FILLS], ids=[f"{n}-{f['fill_id']}" for n, f in FILLS]
)
def test_fees_match_rqalpha(fill):
    day = date.fromisoformat(fill["date"])
    commission, tax = rqalpha_fees(fill["side"], Decimal(fill["price"]), fill["quantity"], day)
    assert Decimal(fill["fees"]["commission"]) == commission
    assert Decimal(fill["fees"]["stamp_tax"]) == tax
    # RQAlpha 不收过户费；我们按成交额十万分之一收取（2022-04-29 起沪深统一）
    amount = Decimal(fill["price"]) * fill["quantity"]
    assert Decimal(fill["fees"]["transfer_fee"]) == cent(amount * Decimal("0.00001"))


# ---- T+1 ----


def run_rqalpha_t_plus_1(symbol: str, start: str, end: str) -> list[dict]:
    from rqalpha import run_func
    from rqalpha.api import get_position, order_shares

    events: list[dict] = []
    rq = rq_symbol(symbol)

    def init(context):
        context.day = 0

    def handle_bar(context, bar_dict):
        context.day += 1
        today = context.now.date().isoformat()
        if context.day == 1:
            buy = order_shares(rq, 100)
            events.append(
                {"date": today, "side": "BUY", "filled": buy is not None and buy.filled_quantity}
            )
            sell = order_shares(rq, -100)
            events.append(
                {
                    "date": today,
                    "side": "SELL",
                    "filled": 0 if sell is None else sell.filled_quantity,
                    "closable": get_position(rq).closable,
                }
            )
        elif context.day == 2:
            sell = order_shares(rq, -100)
            events.append(
                {
                    "date": today,
                    "side": "SELL",
                    "filled": 0 if sell is None else sell.filled_quantity,
                }
            )

    config = {
        "base": {
            "start_date": start,
            "end_date": end,
            "frequency": "1d",
            "accounts": {"stock": 1_000_000},
            "data_bundle_path": str(BUNDLE),
        },
        "extra": {"log_level": "error"},
        "mod": {"sys_analyser": {"enabled": False}, "sys_progress": {"enabled": False}},
    }
    run_func(init=init, handle_bar=handle_bar, config=config)
    return events


@needs_bundle
def test_t_plus_1_matches_rqalpha():
    import json

    ours = json.loads((CASES_DIR / "t_plus_1.json").read_text(encoding="utf-8"))
    theirs = run_rqalpha_t_plus_1(ours["symbol"], ours["start"], ours["end"])

    day1, day2 = theirs[0]["date"], theirs[2]["date"]
    # RQAlpha：首日买入 100 股成交，当天可卖数量为 0，卖单不成交；第二天卖出 100 股成交
    assert theirs[0]["filled"] == 100
    assert theirs[1]["closable"] == 0 and theirs[1]["filled"] == 0
    assert theirs[2]["filled"] == 100
    # 我们：首日买入成交、卖出未成交；第二天卖出 100 股成交
    by_day = {(f["date"], f["side"]): f["quantity"] for f in ours["fills"]}
    assert by_day.get((day1, "BUY")) == 100
    assert (day1, "SELL") not in by_day
    assert by_day.get((day2, "SELL")) == 100
