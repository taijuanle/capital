"""把策略定义解释成订单意图的决策来源（contracts/strategy-definition.md）。

每天收盘后按优先级判断一次：
  空仓：环境过滤 + 建仓条件 → 买第 1 档。
  持仓：回落止盈 → 分批卖出（按顺序各一次）→ 都没有卖时，加仓和挂止损单。
一轮从空仓买入开始，到再次空仓结束；分批卖出、档位、最高盈利每轮重置。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from backend.engine.constants import BlockReason, OrderType, Side
from backend.engine.interfaces import DayContext, StartContext
from backend.engine.objects import AccountSnapshot, Fill, FundPlan, OrderIntent, QuantitySpec
from backend.strategies.components import Evaluator
from backend.strategies.definition import StrategyDefinition
from backend.strategies.indicators import IndicatorInput

CENT = Decimal("0.01")
_NO_MONEY = (
    BlockReason.FUND_PLAN_EXHAUSTED,
    BlockReason.RESERVE_CASH,
    BlockReason.INSUFFICIENT_CASH,
    BlockReason.LESS_THAN_LOT,
)
RETRY_DROP = 0.10  # 没钱买之后，加仓规则不是按跌幅时，再跌多少才再试


@dataclass
class RoundState:
    tiers_bought: int = 0
    first_buy_day: date | None = None  # 本轮第一笔买入成交的日子
    last_buy_price: Decimal | None = None
    last_buy_value: float | None = None  # indicator_step：上一档下单时的指标值
    last_buy_day: date | None = None
    exits_done: set[int] = field(default_factory=set)
    max_quantity: int = 0
    peak_profit: float | None = None
    base_equity: Decimal | None = None


def _d(x: float) -> Decimal:
    return Decimal(repr(float(x)))


def _round(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


def fund_plan_of(d: StrategyDefinition) -> FundPlan | None:
    """策略定义里的资金计划，交给引擎在撮合时检查。"""
    fp = d.fund_plan
    if fp is None:
        return None
    return FundPlan(
        tiers=fp.tiers,
        tier_weights=tuple(_d(w) for w in fp.tier_weights),
        reserve_cash_pct=_d(fp.reserve_cash_pct),
        base_on=fp.base_on,
    )


class RuleStrategy:
    def __init__(self, definition: StrategyDefinition):
        self.d = definition
        self.state = RoundState()
        self.initial_cash: Decimal | None = None
        self._pending_exit: int | None = None
        self._pending_buy: tuple[Decimal, float | None] | None = None  # 信号日收盘价、指标值
        self._in_round = False
        self._rounds_done = 0
        self._retry_below: Decimal | None = None
        self._last_try: date | None = None
        self.buying = True  # False：只按定义卖出，买入由子类给出（卖出规则对比用）

    # ---- DecisionSource ----

    def on_start(self, ctx: StartContext) -> list[OrderIntent]:
        self.initial_cash = ctx.account.cash
        if not self.buying:
            return []
        if ctx.history is None:
            # 区间从数据第一天开始：只有无条件建仓（如买入持有、定投）才能在首日买入
            if self.d.environment or self.d.entry.conditions():
                return []
            return self._buy(ctx.account, None, ctx.first_day)
        return self._decide(ctx.history, ctx.benchmark, ctx.account, ctx.first_day, ())

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]:
        return self._decide(ctx.history, ctx.benchmark, ctx.account, ctx.today, ctx.open_orders)

    def on_fill(self, fill: Fill, ctx: DayContext) -> None:
        st = self.state
        if fill.side == Side.BUY:
            self._retry_below = None
            if st.first_buy_day is None:
                st.first_buy_day = fill.date
            st.tiers_bought += 1
            st.last_buy_price = fill.price
            st.last_buy_day = fill.date
            if self._pending_buy is not None:
                st.last_buy_value = self._pending_buy[1]
        elif self._pending_exit is not None:
            st.exits_done.add(self._pending_exit)

    def on_blocked(self, event, ctx: DayContext) -> None:
        # 这一步卖不足一手：留一条阻挡记录后不再重复下单
        if event.reason == BlockReason.LESS_THAN_LOT and self._pending_exit is not None:
            self.state.exits_done.add(self._pending_exit)
        # 想买但没钱买：留一条阻挡记录，之后股价再跌一档才再试，不每天重复下单
        if (
            event.reason in _NO_MONEY
            and self._pending_buy is not None
            and not event.actual_quantity
            and not self._scheduled
        ):
            close, value = self._pending_buy
            self._retry_below = close * (1 - _d(self._retry_step))
            if value is not None and self.state.tiers_bought > 0:
                self.state.last_buy_value = value

    # ---- 判断 ----

    def _decide(self, history, benchmark, account: AccountSnapshot, today, open_orders):
        st = self.state
        qty = account.quantity
        if qty == 0 and self._in_round:
            self.state = st = RoundState()
            self._in_round = False
            self._rounds_done += 1
            self._retry_below = None
        if qty > 0:
            self._in_round = True
            st.max_quantity = max(st.max_quantity, qty)
        if open_orders:
            return []
        # 挂着的单子都已了结，成交、阻挡回调已处理完
        self._pending_exit = None
        self._pending_buy = None

        ev = Evaluator(IndicatorInput(history, benchmark, account, st))
        if qty > 0:
            profit = ev.value("profit_pct")
            if not math.isnan(profit):
                st.peak_profit = profit if st.peak_profit is None else max(st.peak_profit, profit)

        if qty == 0:
            if not self.buying or not self.d.reentry and self._rounds_done:
                return []
            if self._scheduled and not self._schedule_due(today):
                return []
            if (
                self._may_retry(history)
                and ev.check_all(self.d.environment)
                and ev.check_group(self.d.entry)
            ):
                st.base_equity = account.equity
                return self._buy(account, history, today, ev)
            return []

        sell = self._trailing(ev, account) or self._exit_step(ev, account, history)
        if sell:
            return sell
        out = []
        if (
            self.buying
            and self.d.add
            and self._may_retry(history)
            and self._add_triggered(ev, history, today)
        ):
            out += self._buy(account, history, today, ev)
        out += self._stop(account)
        return out

    def _trailing(self, ev: Evaluator, account) -> list[OrderIntent]:
        t = self.d.trailing_take_profit
        st = self.state
        if t is None or st.peak_profit is None or st.peak_profit < t.activate_profit:
            return []
        dd = ev.value("peak_profit_drawdown")
        if math.isnan(dd) or dd < t.drawdown_from_peak:
            return []
        reason = f"回落止盈：最高盈利 {st.peak_profit:.1%}，已回落 {dd:.1%}"
        return self._sell(account, 1.0, reason, None)

    def _exit_step(self, ev: Evaluator, account, history) -> list[OrderIntent]:
        for i, step in enumerate(self.d.exit):
            if i in self.state.exits_done:
                continue
            if ev.check_group(step.when):
                pct = step.sell.value if step.sell.kind == "POSITION_PERCENT" else None
                shares = int(step.sell.value) if step.sell.kind == "SHARES" else None
                out = self._sell(account, pct, f"卖出第 {i + 1} 步", shares, history)
                if out:
                    self._pending_exit = i
                return out
            break  # 按顺序：前一步没有触发，后面的不看
        return []

    def _add_triggered(self, ev: Evaluator, history, today: date) -> bool:
        a = self.d.add
        st = self.state
        if a.any_extra and any(ev.check(c) for c in a.any_extra):
            return True
        if a.rule == "step":
            if st.last_buy_price is None:
                return False
            return _d(history.close) <= st.last_buy_price * (1 - _d(a.step))
        if a.rule == "indicator_step":
            v = self._add_value(ev)
            if st.last_buy_value is None or v is None:
                return False
            return v <= st.last_buy_value - a.step
        if a.rule == "conditions":
            return ev.check_group(a.conditions)
        return self._schedule_due(today)

    @property
    def _retry_step(self) -> float:
        a = self.d.add
        return a.step if a is not None and a.rule == "step" else RETRY_DROP

    def _may_retry(self, history) -> bool:
        return self._retry_below is None or _d(history.close) <= self._retry_below

    def _add_value(self, ev: Evaluator | None) -> float | None:
        a = self.d.add
        if a is None or a.indicator is None or ev is None:
            return None
        v = ev.value(a.indicator.indicator, a.indicator.params)
        return None if math.isnan(v) else v

    @property
    def _scheduled(self) -> bool:
        return self.d.add is not None and self.d.add.rule == "schedule"

    def _schedule_due(self, today: date) -> bool:
        """本月（本周）还没有尝试过买入。买不进（例如不足一手）也算尝试过，下个周期再买。"""
        last = self._last_try
        if last is None:
            return True
        if self.d.add.every == "MONTH":
            return (today.year, today.month) != (last.year, last.month)
        return today.isocalendar()[:2] != last.isocalendar()[:2]

    # ---- 下单 ----

    def _limit(self, history, side: Side) -> Decimal | None:
        o = self.d.order
        if o.type != "LIMIT" or history is None:
            return None
        k = 1 + _d(o.limit_offset) if side == Side.BUY else 1 - _d(o.limit_offset)
        return _round(_d(history.close) * k)

    def _order_type(self, limit: Decimal | None) -> OrderType:
        return OrderType.LIMIT if limit is not None else OrderType.MARKET_OPEN

    def _buy(self, account: AccountSnapshot, history, today, ev=None) -> list[OrderIntent]:
        s = self.d.sizing
        st = self.state
        tier = st.tiers_bought + 1
        if s.kind == "FUND_PLAN_TIER":
            fp = self.d.fund_plan
            base = (
                self.initial_cash
                if fp.base_on == "INITIAL_CASH"
                else st.base_equity or account.equity
            )
            # 档位用完仍然下单：撮合时按“资金计划已用完”拒绝，留下想补仓却没钱的记录
            weight = fp.tier_weights[min(tier, fp.tiers) - 1]
            spec = QuantitySpec.amount(_round(base * _d(weight)))
        elif s.kind == "AMOUNT":
            spec = QuantitySpec.amount(_d(s.value))
        elif s.kind == "INITIAL_PERCENT":
            amount = _round((self.initial_cash or account.cash) * _d(s.value))
            if account.quantity > 0 and account.cash < amount:
                return []  # 定投的钱已经投完
            spec = QuantitySpec.amount(amount)
        elif s.kind == "TARGET_PERCENT":
            spec = QuantitySpec.target_percent(_d(s.value))
        else:
            spec = QuantitySpec.shares(int(s.value))
        if self._scheduled:
            self._last_try = today
        limit = self._limit(history, Side.BUY)
        close = _d(history.close) if history is not None else None
        self._pending_buy = (close, self._add_value(ev)) if close is not None else None
        reason = "建仓" if account.quantity == 0 else f"加仓第 {tier} 档"
        return [
            OrderIntent(
                Side.BUY,
                self._order_type(limit),
                spec,
                limit_price=limit,
                valid_days=self.d.order.valid_days,
                reason=reason,
                tier=tier,
            )
        ]

    def _sell(self, account, pct, reason, shares=None, history=None) -> list[OrderIntent]:
        qty = account.quantity
        floor = math.ceil(self.state.max_quantity * self.d.keep_base_position)
        if shares is None:
            want = qty if pct >= 1 else int(qty * pct)
        else:
            want = shares
        want = min(want, qty - floor)
        if want <= 0:
            return []
        if want >= qty:
            spec = QuantitySpec.position_percent(Decimal(1))
        else:
            spec = QuantitySpec.shares(want)
        limit = self._limit(history, Side.SELL)
        return [
            OrderIntent(
                Side.SELL,
                self._order_type(limit),
                spec,
                limit_price=limit,
                valid_days=self.d.order.valid_days,
                reason=reason,
            )
        ]

    def _stop(self, account: AccountSnapshot) -> list[OrderIntent]:
        sl = self.d.stop_loss
        if sl is None or not account.avg_cost:
            return []
        price = _round(account.avg_cost * (1 - _d(sl.value)))
        return [
            OrderIntent(
                Side.SELL,
                OrderType.STOP,
                QuantitySpec.position_percent(Decimal(1)),
                stop_price=price,
                reason=f"止损：跌破成本 {sl.value:.0%}",
            )
        ]
