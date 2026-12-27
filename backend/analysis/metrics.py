"""结果指标与白话解释（docs/product-plan.md 第 9 节；data-model.md Metrics）。

每个指标是 {key, label, value, unit, explanation}。策略和买入持有用同一套函数计算，页面并排显示。
公式与 QuantStats 一致（夏普按每年 252 个交易日、样本标准差），tests/unit/test_metrics.py 用它核对。
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from backend.analysis.roundtrips import RoundTrip
from backend.engine.objects import BlockedEvent, DailySnapshot, Fill

TRADING_DAYS = 252


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    value: float | int | None
    unit: str  # "%"、"天"、"次"、"元"、"" 等；% 类的 value 为小数，0.1 表示 10%
    explanation: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Drawdown:
    max_dd: float  # 负数，-0.3 表示最多回撤 30%
    peak_date: date | None
    trough_date: date | None
    recovery_date: date | None
    recovery_days: int | None  # 从最低点回到前高用了多少个交易日；没回到为 None


def total_return(equity: np.ndarray) -> float:
    return float(equity[-1] / equity[0] - 1)


def cagr(equity: np.ndarray, dates: list[date]) -> float | None:
    days = (dates[-1] - dates[0]).days
    if days <= 0 or equity[0] <= 0 or equity[-1] <= 0:
        return None
    return float((equity[-1] / equity[0]) ** (365.25 / days) - 1)


def sharpe(equity: np.ndarray, rf: float = 0.0) -> float | None:
    r = np.diff(equity) / equity[:-1]
    if len(r) < 2:
        return None
    excess = r - rf / TRADING_DAYS
    sd = excess.std(ddof=1)
    if sd == 0 or math.isnan(sd):
        return None
    return float(excess.mean() / sd * math.sqrt(TRADING_DAYS))


def drawdown(equity: np.ndarray, dates: list[date]) -> Drawdown:
    peaks = np.maximum.accumulate(equity)
    dd = equity / peaks - 1
    t = int(np.argmin(dd))
    if dd[t] >= 0:
        return Drawdown(0.0, None, None, None, None)
    p = int(np.argmax(equity[: t + 1]))
    rec = None
    for i in range(t + 1, len(equity)):
        if equity[i] >= peaks[t]:
            rec = i
            break
    return Drawdown(
        float(dd[t]),
        dates[p],
        dates[t],
        dates[rec] if rec is not None else None,
        (rec - t) if rec is not None else None,
    )


def _arr(xs) -> np.ndarray:
    return np.array([float(x) for x in xs], dtype=float)


def equity_metrics(
    equity: np.ndarray, dates: list[date], rf: float, compare: np.ndarray | None
) -> list[Metric]:
    dd = drawdown(equity, dates)
    out = [
        Metric("total_return", "总收益", total_return(equity), "%", "从开始到结束一共赚了多少"),
        Metric(
            "cagr", "年化收益", cagr(equity, dates), "%", "平均每年赚多少，方便比较不同长度的区间"
        ),
    ]
    if compare is not None:
        diff = total_return(equity) - total_return(compare)
        out.append(
            Metric(
                "vs_buy_hold",
                "相对买入持有",
                diff,
                "%",
                "比直接拿着这只股票多赚或少赚多少（总收益之差）",
            )
        )
    rec_text = (
        "从最大亏损里爬回前高花了多少个交易日"
        if dd.recovery_days is not None
        else "从最大亏损里爬回前高花了多少个交易日；区间结束时还没回到前高"
    )
    out += [
        Metric(
            "max_drawdown",
            "最大回撤",
            dd.max_dd,
            "%",
            "从最高点最多亏回去多少；这通常是实际拿不住的原因",
        ),
        Metric("recovery_days", "回撤恢复时间", dd.recovery_days, "天", rec_text),
        Metric(
            "sharpe",
            "夏普比率",
            sharpe(equity, rf),
            "",
            "收益相对波动是否划算；大于 1 通常算不错",
        ),
    ]
    return out


def trade_metrics(
    rounds: list[RoundTrip],
    fills: list[Fill],
    blocked: list[BlockedEvent],
    snapshots: list[DailySnapshot],
    currency: str = "元",
) -> list[Metric]:
    closed = [r for r in rounds if r.closed]
    wins = [r for r in closed if r.pnl > 0]
    losses = [r for r in closed if r.pnl <= 0]
    win_rate = len(wins) / len(closed) if closed else None
    avg_win = sum(float(r.pnl) for r in wins) / len(wins) if wins else None
    avg_loss = -sum(float(r.pnl) for r in losses) / len(losses) if losses else None
    payoff = avg_win / avg_loss if avg_win is not None and avg_loss else None
    avg_pos = float(np.mean([float(s.position_pct) for s in snapshots])) if snapshots else None
    costs = sum((f.fees.total + f.slippage_cost for f in fills), Decimal("0"))
    n_open = len(rounds) - len(closed)
    rounds_text = "一共完成多少轮建仓到清仓；太少说明结论不可靠，太多说明成本压力大"
    if n_open:
        rounds_text += f"（另有 {n_open} 轮到区间结束仍未清仓，未计入）"
    return [
        Metric("rounds", "交易轮数", len(closed), "轮", rounds_text),
        Metric("win_rate", "胜率", win_rate, "%", "已完成的轮次里，赚钱的占多少"),
        Metric("payoff_ratio", "盈亏比", payoff, "", "平均赚一轮和平均亏一轮的金额之比"),
        Metric(
            "avg_position",
            "平均仓位",
            avg_pos,
            "%",
            "平均有多少资金在股票里；仓位低时，收益和风险都不能直接和满仓持有比",
        ),
        Metric("costs", "交易成本合计", float(costs), currency, "佣金、税费和滑点一共花了多少"),
        Metric(
            "blocked",
            "规则阻挡次数",
            len(blocked),
            "次",
            "因涨跌停、停牌、不够一手、限价未触及、超出资金计划而没能成交的次数",
        ),
    ]


def compute(
    snapshots: list[DailySnapshot],
    fills: list[Fill],
    blocked: list[BlockedEvent],
    rounds: list[RoundTrip],
    initial_cash: Decimal,
    rf: float = 0.0,
    currency: str = "元",
) -> dict[str, list[Metric]]:
    """返回 {"strategy": [...], "buy_hold": [...]}；买入持有只有资金曲线类指标。

    资金曲线以初始资金开头（记在第一天），首日的买入费用和当天涨跌都计入收益。
    """
    if not snapshots:
        return {"strategy": [], "buy_hold": []}
    dates = [snapshots[0].date] + [s.date for s in snapshots]
    eq = _arr([initial_cash] + [s.equity for s in snapshots])
    bh = None
    if snapshots[0].buy_hold_equity is not None:
        bh = _arr([initial_cash] + [s.buy_hold_equity for s in snapshots])
    strategy = equity_metrics(eq, dates, rf, bh) + trade_metrics(
        rounds, fills, blocked, snapshots, currency
    )
    buy_hold = equity_metrics(bh, dates, rf, None) if bh is not None else []
    return {"strategy": strategy, "buy_hold": buy_hold}
