"""指标库（contracts/strategy-definition.md“第一版指标库”）。

价格类指标一律用后复权价计算（research.md R9），输入只来自 HistoryView，取不到 today 之后的数据。
新指标用 @indicator 登记名称、参数、说明和适用市场后，会自动出现在规则表单里。
"""

from __future__ import annotations

import bisect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import talib

NAN = float("nan")


@dataclass(frozen=True)
class ParamSpec:
    name: str
    label: str
    type: Literal["int", "float", "percent", "choice"]
    default: Any
    min: float | None = None
    max: float | None = None
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class IndicatorInput:
    """计算指标需要的全部输入。state 为决策来源自己记录的本轮状态（profit_pct 等用）。"""

    history: Any  # HistoryView
    benchmark: Any = None  # 基准指数的 HistoryView
    account: Any = None  # AccountSnapshot
    state: Any = None


@dataclass(frozen=True)
class IndicatorSpec:
    name: str
    label: str
    description: str
    params: tuple[ParamSpec, ...]
    fn: Callable[..., np.ndarray]
    # 用到哪项估值数据：pe 市盈率、pb 市净率；所选股票没有这项数据时不能运行
    needs_valuation: Literal["pe", "pb"] | None = None
    # series：返回截至 today 的整段序列，可用于上穿、下穿；state：只有当天一个值
    kind: Literal["series", "state"] = "series"
    unit: str = ""
    extra: dict = field(default_factory=dict)


REGISTRY: dict[str, IndicatorSpec] = {}
VALUATION_FIELD = {"pe": "pe_ttm", "pb": "pb_mrq"}
VALUATION_LABEL = {"pe": "市盈率", "pb": "市净率"}


def indicator(name, label, description, params=(), *, needs_valuation=None, kind="series", unit=""):
    def wrap(fn):
        REGISTRY[name] = IndicatorSpec(
            name, label, description, tuple(params), fn, needs_valuation, kind, unit
        )
        return fn

    return wrap


class IndicatorError(ValueError):
    pass


def resolve_params(name: str, params: dict | None) -> dict:
    spec = REGISTRY.get(name)
    if spec is None:
        raise IndicatorError(f"没有名为 {name} 的指标")
    given = dict(params or {})
    unknown = set(given) - {p.name for p in spec.params}
    if unknown:
        raise IndicatorError(f"指标 {name} 没有参数 {'、'.join(sorted(unknown))}")
    out = {}
    for p in spec.params:
        v = given.get(p.name, p.default)
        if p.type == "int":
            v = int(v)
        elif p.type in ("float", "percent"):
            v = float(v)
        if p.min is not None and v < p.min or p.max is not None and v > p.max:
            raise IndicatorError(f"指标 {name} 的参数 {p.label} 超出范围：{v}")
        if p.type == "choice" and v not in p.choices:
            raise IndicatorError(f"指标 {name} 的参数 {p.label} 只能取 {p.choices}")
        out[p.name] = v
    return out


def compute(name: str, inp: IndicatorInput, params: dict | None = None) -> np.ndarray:
    """返回截至 today 的序列；state 类指标返回长度 1 的数组。数据不足的位置为 NaN。"""
    spec = REGISTRY.get(name)
    if spec is None:
        raise IndicatorError(f"没有名为 {name} 的指标")
    return np.asarray(spec.fn(inp, **resolve_params(name, params)), dtype=float)


# ---- 工具 ----

_FIELDS = ("open", "high", "low", "close")


def _field(h, name: str) -> np.ndarray:
    return {
        "open": h.open_adj,
        "high": h.high_adj,
        "low": h.low_adj,
        "close": h.close_adj,
    }[name]


def _shift(a: np.ndarray, k: int) -> np.ndarray:
    if k <= 0:
        return a
    out = np.full_like(a, NAN)
    out[k:] = a[:-k]
    return out


def _years_to_days(years: float) -> int:
    return max(1, int(round(years * 250)))


N = ParamSpec("n", "天数", "int", 20, 1, 1000)


# ---- 价格类 ----


@indicator("close", "收盘价", "当天收盘价（后复权）", unit="元")
def _close(inp):
    return inp.history.close_adj


@indicator("sma", "简单均线", "最近 N 天收盘价的平均值", [N])
def _sma(inp, n):
    return talib.SMA(inp.history.close_adj, n)


@indicator("ema", "指数均线", "最近 N 天收盘价的加权平均，越近的权重越大", [N])
def _ema(inp, n):
    return talib.EMA(inp.history.close_adj, n)


@indicator(
    "rsi",
    "相对强弱 RSI",
    "最近 N 天上涨力量占涨跌总力量的比例，0 到 100；低于 30 常被看作超卖，高于 70 看作超买",
    [ParamSpec("n", "天数", "int", 14, 2, 200)],
)
def _rsi(inp, n):
    return talib.RSI(inp.history.close_adj, n)


@indicator(
    "atr",
    "平均真实波幅 ATR",
    "最近 N 天每天波动幅度的平均值，用来衡量股价平时波动有多大",
    [ParamSpec("n", "天数", "int", 14, 1, 200)],
)
def _atr(inp, n):
    h = inp.history
    return talib.ATR(h.high_adj, h.low_adj, h.close_adj, n)


_OFFSET = ParamSpec("offset", "往前错开几天", "int", 0, 0, 250)


@indicator(
    "highest",
    "N 日最高",
    "最近 N 天的最高价；往前错开 1 天表示不含今天，用于判断“突破前 N 日高点”",
    [N, ParamSpec("field", "价格", "choice", "high", choices=_FIELDS), _OFFSET],
)
def _highest(inp, n, field, offset):
    return _shift(talib.MAX(_field(inp.history, field), n), offset)


@indicator(
    "lowest",
    "N 日最低",
    "最近 N 天的最低价；往前错开 1 天表示不含今天",
    [N, ParamSpec("field", "价格", "choice", "low", choices=_FIELDS), _OFFSET],
)
def _lowest(inp, n, field, offset):
    return _shift(talib.MIN(_field(inp.history, field), n), offset)


@indicator(
    "drawdown_from_high",
    "距近 N 年高点的回撤",
    "当前收盘价比近 N 年最高收盘价低了多少，0.3 表示跌了 30%",
    [ParamSpec("years", "回看年数", "float", 3, 0.25, 20)],
    unit="%",
)
def _drawdown_from_high(inp, years):
    c = inp.history.close_adj
    w = _years_to_days(years)
    peak = talib.MAX(c, w) if len(c) >= w else np.empty_like(c)
    # 上市不满 N 年时用已有的全部历史
    head = min(w - 1, len(c))
    peak[:head] = np.maximum.accumulate(c[:head])
    return 1 - c / peak


@indicator(
    "drop_in_days",
    "近 N 日累计跌幅",
    "当前收盘价比 N 天前的收盘价跌了多少，0.15 表示跌了 15%；上涨时为负数",
    [ParamSpec("days", "天数", "int", 5, 1, 250)],
    unit="%",
)
def _drop_in_days(inp, days):
    c = inp.history.close_adj
    return 1 - c / _shift(c, days)


@indicator(
    "benchmark_above_sma",
    "大盘在均线上方",
    "基准指数（A 股为沪深 300，美股为 SPY）收盘价是否在 N 日均线上方；是为 1，否为 0",
    [ParamSpec("n", "天数", "int", 200, 5, 500)],
)
def _benchmark_above_sma(inp, n):
    h, b = inp.history, inp.benchmark
    if b is None:
        return np.full(len(h), NAN)
    c = b.close_adj
    s = talib.SMA(c, n)
    above = np.where(np.isnan(s), NAN, (c > s).astype(float))
    # 对齐到个股的交易日：取当天或之前最近一个指数交易日的值
    idx = np.searchsorted(b.dates_np, h.dates_np, side="right") - 1
    return np.where(idx >= 0, above[np.maximum(idx, 0)], NAN)


# ---- 估值类（A 股来自 BaoStock；美股市盈率由 SEC 财报算出，没有市净率） ----

PE_MIN_SAMPLES = 250


@indicator(
    "pe_percentile",
    "市盈率历史分位",
    "今天的市盈率（TTM）在近 N 年里排在什么位置，0.2 表示比近 N 年 80% 的日子都便宜；"
    "亏损（市盈率为负）的日子不参与统计，有效数据不足 250 天时无值",
    [ParamSpec("years", "回看年数", "float", 5, 1, 20)],
    needs_valuation="pe",
    unit="%",
)
def _pe_percentile(inp, years):
    h = inp.history
    return h.valuation_percentile("pe_ttm", _years_to_days(years), PE_MIN_SAMPLES)


@indicator(
    "pb_percentile",
    "市净率历史分位",
    "今天的市净率（最近一期）在近 N 年里排在什么位置，0.2 表示比近 N 年 80% 的日子都便宜；"
    "净资产为负的日子不参与统计，有效数据不足 250 天时无值。只有 A 股有市净率",
    [ParamSpec("years", "回看年数", "float", 5, 1, 20)],
    needs_valuation="pb",
    unit="%",
)
def _pb_percentile(inp, years):
    h = inp.history
    return h.valuation_percentile("pb_mrq", _years_to_days(years), PE_MIN_SAMPLES)


# ---- 账户类（只有当天一个值） ----


@indicator(
    "profit_pct",
    "持仓盈利",
    "当前收盘价相对平均持仓成本的盈利，0.3 表示赚了 30%；没有持仓时无值",
    kind="state",
    unit="%",
)
def _profit_pct(inp):
    acc = inp.account
    if acc is None or not acc.quantity or not acc.avg_cost:
        return np.array([NAN])
    return np.array([inp.history.close / float(acc.avg_cost) - 1])


@indicator(
    "peak_profit_drawdown",
    "盈利从最高点回落",
    "本轮持仓期间最高盈利之后，盈利回落了多少；例如最高赚 50%，现在赚 30%，回落为 0.2",
    kind="state",
    unit="%",
)
def _peak_profit_drawdown(inp):
    st = inp.state
    profit = _profit_pct(inp)[0]
    if st is None or np.isnan(profit) or st.peak_profit is None:
        return np.array([NAN])
    return np.array([max(st.peak_profit, profit) - profit])


@indicator(
    "holding_days",
    "持有天数",
    "本轮第一笔买入成交到今天过了多少个交易日，买入当天为 0；没有持仓时无值",
    kind="state",
    unit="天",
)
def _holding_days(inp):
    st, acc = inp.state, inp.account
    first = getattr(st, "first_buy_day", None)
    if acc is None or not acc.quantity or first is None:
        return np.array([NAN])
    dates = inp.history.dates
    return np.array([len(dates) - 1 - bisect.bisect_left(dates, first)], dtype=float)
