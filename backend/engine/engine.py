"""逐日推进的回测引擎，回测与历史重放共用（plan.md“引擎每日循环”）。

每个交易日：除权除息 → 撮合（先卖后买）→ 收盘估值 → 决策（订单最早下一交易日生效）。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

from backend.config import FeeTable
from backend.engine.account import Account
from backend.engine.buy_hold import BuyHoldSource
from backend.engine.constants import BLOCK_REASON_TEXT, BlockReason, OrderType, Side, Status
from backend.engine.fund_plan import FundPlanState
from backend.engine.interfaces import DayContext, DecisionSource, MarketInfo, StartContext
from backend.engine.matcher import (
    Bar,
    Filled,
    MatchContext,
    Reject,
    Wait,
    affordable,
    to_dec,
    try_fill,
)
from backend.engine.objects import (
    ActionEvent,
    BlockedEvent,
    DailySnapshot,
    Fill,
    FundPlan,
    Order,
    OrderIntent,
)
from backend.market.base import MarketRules
from backend.market.calendar import next_session, sessions_in_range

ZERO = Decimal("0")

SELL_PRIORITY = {
    OrderType.STOP: 0,
    OrderType.MARKET_OPEN: 1,
    OrderType.LIMIT: 2,
    OrderType.TAKE_PROFIT: 3,
}
BUY_PRIORITY = {OrderType.MARKET_OPEN: 0, OrderType.LIMIT: 1}


@dataclass(frozen=True)
class EngineSettings:
    symbol: str
    market: str
    board: str
    initial_cash: Decimal
    start: date
    end: date
    list_date: date | None = None


@dataclass
class RunResult:
    settings: EngineSettings
    fills: list[Fill]
    blocked: list[BlockedEvent]
    snapshots: list[DailySnapshot]
    orders: list[Order]
    actions: list[ActionEvent]
    notes: list[str]
    final_cash: Decimal
    final_quantity: int


@dataclass
class _DayLog:
    blocked_orders: set[str] = field(default_factory=set)
    stop_filled: bool = False


class Engine:
    def __init__(
        self,
        settings: EngineSettings,
        data: Any,  # backend.data.repository.SymbolData
        rules: MarketRules,
        fee_table: FeeTable,
        source: DecisionSource,
        *,
        benchmark: Any = None,
        fund_plan: FundPlan | None = None,
        with_buy_hold: bool = True,
    ):
        self.settings = settings
        self.data = data
        self.rules = rules
        self.source = source
        self.benchmark = benchmark
        self.fund_plan = FundPlanState(fund_plan) if fund_plan is not None else None
        self.account = Account(settings.symbol, settings.initial_cash, rules, rules.calendar)
        self.ctx = MatchContext(
            market=settings.market,
            board=settings.board,
            rules=rules,
            fee_table=fee_table,
            listed_index=None,
            fund_plan=self.fund_plan,
        )
        self.days: list[date] = [d for d in data.dates if settings.start <= d <= settings.end]
        self.pos = -1
        self.orders: list[Order] = []
        self.fills: list[Fill] = []
        self.blocked: list[BlockedEvent] = []
        self.snapshots: list[DailySnapshot] = []
        self.actions: list[ActionEvent] = []
        self.notes: list[str] = []
        self._order_seq = 0
        self._fill_seq = 0
        self._last_ctx: DayContext | None = None
        self._list_pos = (
            data.index_of(settings.list_date) if settings.list_date is not None else None
        )
        self._check_coverage()
        self._buy_hold = (
            Engine(settings, data, rules, fee_table, BuyHoldSource(), with_buy_hold=False)
            if with_buy_hold
            else None
        )

    # ---- 公开方法 ----

    @property
    def today(self) -> date | None:
        return self.days[self.pos] if 0 <= self.pos < len(self.days) else None

    @property
    def finished(self) -> bool:
        return self.pos >= len(self.days) - 1

    def affordable(self, ref_price: Decimal) -> tuple[int, Decimal]:
        """现金按 ref_price 开盘买入最多能买多少股（含滑点、手续费），以及估计成交价。"""
        return affordable(self.ctx, self.account.cash, ref_price, self.today)

    def step(self) -> bool:
        """推进一个交易日。没有更多交易日时返回 False。"""
        if self.finished:
            return False
        if self.pos == -1:
            self._start()
        if self._buy_hold is not None:
            self._buy_hold.step()
        self.pos += 1
        day = self.days[self.pos]
        bar = Bar.from_row(self.data.bar(day))
        self._apply_actions(day)
        n_fills, n_blocked = len(self.fills), len(self.blocked)
        self._match_day(bar)
        self._snapshot(bar)
        ctx = self._context(day, bar)
        self._last_ctx = ctx
        self._notify(ctx, self.fills[n_fills:], self.blocked[n_blocked:])
        for intent in self.source.on_day_close(ctx):
            self.submit(intent, day)
        if self.finished and not self.fills:
            self.notes.append(self._no_fill_note())
        return True

    def _no_fill_note(self) -> str:
        if not self.blocked:
            return "没有触发任何交易"
        counts = Counter(b.reason for b in self.blocked)
        top, n = counts.most_common(1)[0]
        return (
            f"有 {len(self.blocked)} 次下单都没有成交，最多的原因是“{BLOCK_REASON_TEXT[top]}”"
            f"（{n} 次），见阻挡记录"
        )

    def collect(self) -> list[Order]:
        """收盘后再向决策来源要一次订单。历史重放里，用户在收盘后下的单靠它交给引擎。"""
        ctx = self._last_ctx
        if ctx is None:
            return []
        ctx = replace(ctx, open_orders=tuple(o for o in self.orders if o.is_active()))
        return [self.submit(intent, ctx.today) for intent in self.source.on_day_close(ctx)]

    def run(self) -> RunResult:
        while self.step():
            pass
        return self.result()

    def result(self) -> RunResult:
        return RunResult(
            settings=self.settings,
            fills=list(self.fills),
            blocked=list(self.blocked),
            snapshots=list(self.snapshots),
            orders=list(self.orders),
            actions=list(self.actions),
            notes=list(self.notes),
            final_cash=self.account.cash,
            final_quantity=self.account.quantity,
        )

    def submit(self, intent: OrderIntent, today: date, active_from: date | None = None) -> Order:
        self._order_seq += 1
        order = Order(
            order_id=f"O{self._order_seq:04d}",
            symbol=self.settings.symbol,
            side=intent.side,
            order_type=intent.order_type,
            quantity_spec=intent.quantity,
            created_on=today,
            active_from=active_from or next_session(self.rules.calendar, today),
            valid_days=max(1, intent.valid_days),
            limit_price=intent.limit_price,
            stop_price=intent.stop_price,
            reason=intent.reason,
            tier=intent.tier,
        )
        self.orders.append(order)
        problem = self._invalid(order)
        if problem:
            order.status = Status.REJECTED
            self._block(today, order, BlockReason.INVALID_ORDER, problem)
        return order

    def cancel(self, order_id: str) -> bool:
        for o in self.orders:
            if o.order_id == order_id and o.is_active():
                o.status = Status.CANCELLED
                return True
        return False

    # ---- 内部 ----

    def _market_info(self) -> MarketInfo:
        return MarketInfo(self.settings.market, self.rules.lot_size, self.rules.settlement_days)

    def _start(self) -> None:
        if not self.days:
            return
        first = self.days[0]
        i = self.data.index_of(first)
        prev = self.data.dates[i - 1] if i else None
        ctx = StartContext(
            first_day=first,
            history=self.data.view_at(prev) if prev else None,
            account=self.account.snapshot(first, ZERO),
            market=self._market_info(),
            benchmark=self._benchmark_view(prev) if prev else None,
        )
        for intent in self.source.on_start(ctx) or []:
            self.submit(intent, prev or first, active_from=first)

    def _benchmark_view(self, day: date):
        if self.benchmark is None:
            return None
        try:
            return self.benchmark.view_at(day)
        except ValueError:
            return None

    def _notify(self, ctx: DayContext, fills: list[Fill], blocked: list[BlockedEvent]) -> None:
        on_fill = getattr(self.source, "on_fill", None)
        on_blocked = getattr(self.source, "on_blocked", None)
        if on_fill:
            for f in fills:
                on_fill(f, ctx)
        if on_blocked:
            for b in blocked:
                on_blocked(b, ctx)

    def _check_coverage(self) -> None:
        if not self.days:
            self.notes.append("所选区间内没有行情数据")
            return
        if self.settings.start < self.data.first_date:
            self.notes.append(f"起始日早于这只股票首个有数据的交易日，已从 {self.days[0]} 开始")
        expected = sessions_in_range(self.rules.calendar, self.days[0], self.days[-1])
        have = set(self.days)
        missing = [d for d in expected if d not in have]
        if missing:
            shown = "、".join(str(d) for d in missing[:5])
            more = f" 等 {len(missing)} 天" if len(missing) > 5 else ""
            self.notes.append(f"以下交易日缺少数据，已跳过：{shown}{more}")

    def _invalid(self, order: Order) -> str:
        kind = order.quantity_spec.kind
        if order.side == Side.SELL and kind in ("AMOUNT", "TARGET_PERCENT"):
            return "卖出只能按股数或持仓比例下单"
        if order.side == Side.BUY and kind == "POSITION_PERCENT":
            return "买入不能按持仓比例下单"
        if order.order_type in (OrderType.LIMIT, OrderType.TAKE_PROFIT) and not order.limit_price:
            return "限价单缺少限价"
        if order.order_type == OrderType.STOP and not order.stop_price:
            return "止损单缺少触发价"
        if order.order_type in (OrderType.STOP, OrderType.TAKE_PROFIT) and order.side != Side.SELL:
            return "止损、止盈只能用于卖出"
        if order.quantity_spec.value <= 0:
            return "数量必须大于 0"
        return ""

    def _apply_actions(self, day: date) -> None:
        for a in self.data.actions_on(day):
            q_before = self.account.quantity
            if q_before == 0:
                continue
            cash = self.account.apply_corporate_action(
                to_dec(a["cash_dividend_per_share"]), to_dec(a["share_ratio"])
            )
            self.actions.append(
                ActionEvent(
                    day,
                    to_dec(a["cash_dividend_per_share"]),
                    to_dec(a["share_ratio"]),
                    cash,
                    self.account.quantity,
                )
            )

    def _block(self, day: date, order: Order, reason: BlockReason, detail: str, req=None, act=None):
        text = detail or BLOCK_REASON_TEXT[reason]
        self.blocked.append(BlockedEvent(day, order.order_id, reason, text, req, act))

    def _match_day(self, bar: Bar) -> None:
        day = bar.date
        self.ctx.listed_index = None if self._list_pos is None else self.pos_in_data(day)
        for o in self.orders:
            if o.status == Status.SUBMITTED and o.active_from <= day:
                o.status = Status.ACTIVE
        active = [o for o in self.orders if o.status == Status.ACTIVE]
        sells = sorted(
            (o for o in active if o.side == Side.SELL),
            key=lambda o: (SELL_PRIORITY[o.order_type], o.order_id),
        )
        buys = sorted(
            (o for o in active if o.side == Side.BUY),
            key=lambda o: (BUY_PRIORITY.get(o.order_type, 9), o.order_id),
        )
        log = _DayLog()
        for o in sells + buys:
            self._process(o, bar, log)

    def pos_in_data(self, day: date) -> int | None:
        i = self.data.index_of(day)
        if i is None or self._list_pos is None:
            return None
        return i - self._list_pos

    def _process(self, order: Order, bar: Bar, log: _DayLog) -> None:
        day = bar.date
        if order.order_type == OrderType.TAKE_PROFIT and log.stop_filled:
            outcome: Wait | Reject | Filled = Wait(BlockReason.STOP_FIRST)
        else:
            outcome = try_fill(order, bar, self.account, self.ctx)

        if isinstance(outcome, Filled):
            self._execute(order, bar, outcome)
            if order.order_type == OrderType.STOP:
                log.stop_filled = True
            return
        if isinstance(outcome, Reject):
            order.status = Status.REJECTED
            self._block(day, order, outcome.reason, outcome.detail)
            return

        if outcome.reason is not None:
            self._block(day, order, outcome.reason, outcome.detail)
            log.blocked_orders.add(order.order_id)
        if outcome.consume:
            order.days_tried += 1
            if order.days_tried >= order.valid_days:
                order.status = Status.EXPIRED
                # 止损、止盈单每天收盘后重挂，没触发就过期是常态，不算阻挡
                untriggered = outcome.reason is None and order.order_type in (
                    OrderType.STOP,
                    OrderType.TAKE_PROFIT,
                )
                if order.order_id not in log.blocked_orders and not untriggered:
                    detail = "限价在有效期内没有触及" if outcome.reason is None else ""
                    self._block(day, order, BlockReason.EXPIRED, detail)

    def _execute(self, order: Order, bar: Bar, f: Filled) -> None:
        day = bar.date
        cost_before = self.account.avg_cost()
        if order.side == Side.BUY:
            self.account.buy(day, f.quantity, f.price, f.fees.total)
        else:
            self.account.sell(day, f.quantity, f.price, f.fees.total)
        order.status = Status.FILLED
        order.filled_quantity = f.quantity
        if self.fund_plan is not None:
            amount = f.price * f.quantity + f.fees.total
            self.fund_plan.on_fill(order, day, amount, self.account.quantity)
        self._fill_seq += 1
        self.fills.append(
            Fill(
                fill_id=f"F{self._fill_seq:04d}",
                order_id=order.order_id,
                symbol=order.symbol,
                date=day,
                side=order.side,
                price=f.price,
                quantity=f.quantity,
                fees=f.fees,
                slippage_cost=f.slippage_cost,
                cash_after=self.account.cash,
                reason=order.reason,
                tier=order.tier,
                avg_cost_before=cost_before,
            )
        )
        if f.reduced:
            reason, detail, req, act = f.reduced
            order.requested_quantity = req
            self._block(day, order, reason, detail, req, act)

    def _snapshot(self, bar: Bar) -> DailySnapshot:
        mv = bar.close * self.account.quantity
        eq = self.account.cash + mv
        snap = DailySnapshot(
            date=bar.date,
            close=bar.close,
            cash=self.account.cash,
            quantity=self.account.quantity,
            market_value=mv,
            equity=eq,
            position_pct=(mv / eq) if eq > 0 else ZERO,
            buy_hold_equity=(
                self._buy_hold.snapshots[-1].equity if self._buy_hold is not None else None
            ),
            avg_cost=self.account.avg_cost(),
        )
        self.snapshots.append(snap)
        return snap

    def _context(self, day: date, bar: Bar) -> DayContext:
        return DayContext(
            today=day,
            history=self.data.view_at(day),
            account=self.account.snapshot(day, bar.close),
            open_orders=tuple(o for o in self.orders if o.is_active()),
            market=self._market_info(),
            benchmark=self._benchmark_view(day),
        )
