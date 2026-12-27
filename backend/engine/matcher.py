"""日线撮合（docs/rules/order-matching-rules.md；docs/rules/cn-trading-rules.md）。

对照 backtrader `bbroker.py` 的 `_try_exec_limit`、`_try_exec_stop`
与 RQAlpha `matcher/base.py` 重写，不含其代码。与它们的差异见 order-matching-rules.md 第 4 节。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from backend.config import FeeTable
from backend.engine.account import Account
from backend.engine.constants import BlockReason, OrderType, QuantityKind, Side
from backend.engine.fund_plan import FundPlanState
from backend.engine.objects import Order
from backend.market.base import MarketRules, PriceLimits
from backend.market.fees import FeeBreakdown, calc_fees

ZERO = Decimal("0")


def to_dec(x) -> Decimal:
    return Decimal(repr(float(x)))


def ceil_tick(x: Decimal, tick: Decimal) -> Decimal:
    return (x / tick).to_integral_value(rounding=ROUND_CEILING) * tick


def floor_tick(x: Decimal, tick: Decimal) -> Decimal:
    return (x / tick).to_integral_value(rounding=ROUND_FLOOR) * tick


@dataclass(frozen=True)
class Bar:
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    preclose: Decimal | None
    suspended: bool
    is_st: bool

    @staticmethod
    def from_row(row) -> Bar:
        pre = row["preclose"]
        return Bar(
            date=row["date"],
            open=to_dec(row["open"]),
            high=to_dec(row["high"]),
            low=to_dec(row["low"]),
            close=to_dec(row["close"]),
            preclose=None if pre != pre else to_dec(pre),  # NaN
            suspended=row["trade_status"] != "TRADING",
            is_st=bool(row["is_st"]),
        )


@dataclass(frozen=True)
class Wait:
    """当天不成交。consume=True 时计入有效期；reason 为 None 表示限价未触及，不单独记阻挡。"""

    reason: BlockReason | None
    detail: str = ""
    consume: bool = True


@dataclass(frozen=True)
class Reject:
    reason: BlockReason
    detail: str


@dataclass(frozen=True)
class Filled:
    price: Decimal
    quantity: int
    fees: FeeBreakdown
    slippage_cost: Decimal
    reduced: tuple[BlockReason, str, int, int] | None = None  # (原因, 说明, 原数量, 实际数量)


Outcome = Wait | Reject | Filled


@dataclass
class MatchContext:
    market: str
    board: str
    rules: MarketRules
    fee_table: FeeTable
    listed_index: int | None  # 上市后第几个交易日（0 起），None 表示上市已久
    fund_plan: FundPlanState | None = None


def _price_for(order: Order, bar: Bar, slip: Decimal, tick: Decimal):
    """返回 (参考价, 成交价) 或 None（价格未触及）。参考价用于涨跌停判断，成交价含滑点。"""
    o, h, low = bar.open, bar.high, bar.low
    if order.order_type == OrderType.MARKET_OPEN:
        if order.side == Side.BUY:
            return o, min(ceil_tick(o * (1 + slip), tick), h)
        return o, max(floor_tick(o * (1 - slip), tick), low)

    if order.order_type in (OrderType.LIMIT, OrderType.TAKE_PROFIT):
        p = order.limit_price
        if order.side == Side.BUY:
            if o <= p:
                return o, min(ceil_tick(o * (1 + slip), tick), p, h)
            if low < p:
                return p, p
            return None
        if o >= p:
            return o, max(floor_tick(o * (1 - slip), tick), p, low)
        if h > p:
            return p, p
        return None

    if order.order_type == OrderType.STOP:
        k = order.stop_price
        if order.side != Side.SELL:
            raise ValueError("第一版只支持止损卖出")
        if o <= k:
            return o, max(floor_tick(o * (1 - slip), tick), low)
        if low <= k:
            return k, max(floor_tick(k * (1 - slip), tick), low)
        return None
    raise ValueError(f"未知订单类型 {order.order_type}")


def _limits(bar: Bar, ctx: MatchContext) -> PriceLimits:
    if bar.preclose is None:
        return PriceLimits(None, None)
    return ctx.rules.bar_limits(ctx.board, bar.is_st, bar.preclose, bar.date, bar.high, bar.low)


def _fees(ctx: MatchContext, side: Side, price: Decimal, qty: int, day: date) -> FeeBreakdown:
    return calc_fees(ctx.market, side, price, qty, day, ctx.fee_table)


def _slippage(ctx: MatchContext, day: date) -> Decimal:
    rates = ctx.fee_table.cn_on(day) if ctx.market == "CN" else ctx.fee_table.us_on(day)
    return rates.slippage


def affordable(
    ctx: MatchContext, cash: Decimal, ref_price: Decimal, day: date
) -> tuple[int, Decimal]:
    """按 ref_price 开盘价买入（加滑点、手续费）现金最多能买多少股，返回 (股数, 估计成交价)。"""
    price = ceil_tick(ref_price * (1 + _slippage(ctx, day)), ctx.rules.price_tick)
    qty = ctx.rules.buy_quantity(int(cash / price))
    while qty > 0 and price * qty + _fees(ctx, Side.BUY, price, qty, day).total > cash:
        qty -= ctx.rules.lot_size
    return max(qty, 0), price


def try_fill(order: Order, bar: Bar, account: Account, ctx: MatchContext) -> Outcome:
    is_buy = order.side == Side.BUY
    day = bar.date

    if ctx.listed_index is not None and ctx.listed_index < ctx.rules.first_days_unlimited:
        return Wait(BlockReason.NOT_LISTED, "上市前几个交易日不设涨跌幅，第一版不在这几天交易")
    if bar.suspended:
        return Wait(BlockReason.SUSPENDED, "停牌", consume=is_buy)

    if not is_buy and account.quantity == 0:
        return Reject(BlockReason.NO_POSITION, "没有持仓")

    tick = ctx.rules.price_tick
    priced = _price_for(order, bar, _slippage(ctx, day), tick)
    if priced is None:
        return Wait(None)
    ref, price = priced

    lim = _limits(bar, ctx)
    if is_buy and lim.up is not None and ref >= lim.up:
        return Wait(BlockReason.LIMIT_UP, f"涨停价 {lim.up}，无法买入")
    if not is_buy and lim.down is not None and ref <= lim.down:
        carry = order.order_type in (OrderType.MARKET_OPEN, OrderType.STOP)
        return Wait(BlockReason.LIMIT_DOWN, f"跌停价 {lim.down}，无法卖出", consume=not carry)

    slip_cost = abs(price - ref)
    if is_buy:
        return _fill_buy(order, bar, account, ctx, price, slip_cost)
    return _fill_sell(order, bar, account, ctx, price, slip_cost)


def _requested_buy_qty(order: Order, bar: Bar, account: Account, price: Decimal) -> int | Reject:
    spec = order.quantity_spec
    if spec.kind == QuantityKind.SHARES:
        return int(spec.value)
    if spec.kind == QuantityKind.AMOUNT:
        return int(spec.value / price)
    if spec.kind == QuantityKind.TARGET_PERCENT:
        equity_open = account.cash + bar.open * account.quantity
        delta = equity_open * spec.value - price * account.quantity
        if delta <= 0:
            return Reject(BlockReason.LESS_THAN_LOT, "已达到目标仓位，无需买入")
        return int(delta / price)
    return Reject(BlockReason.INVALID_ORDER, "买入不能按持仓比例下单")


def _fill_buy(order, bar, account, ctx, price, slip_cost) -> Outcome:
    requested = _requested_buy_qty(order, bar, account, price)
    if isinstance(requested, Reject):
        return requested
    lot = ctx.rules.lot_size
    qty = ctx.rules.buy_quantity(requested)
    if qty == 0:
        return Reject(BlockReason.LESS_THAN_LOT, f"按 {price} 只能买 {requested} 股，不足一手")

    reduced = None
    if ctx.fund_plan is not None:
        allowed, reason, detail = ctx.fund_plan.allowed_quantity(
            order,
            qty,
            price,
            account,
            bar,
            lambda q: _fees(ctx, Side.BUY, price, q, bar.date).total,
            lot,
        )
        if allowed < qty:
            if allowed <= 0:
                return Reject(reason, detail)
            reduced = (reason, detail, qty, allowed)
            qty = allowed

    planned = qty
    while qty > 0:
        fees = _fees(ctx, Side.BUY, price, qty, bar.date)
        if price * qty + fees.total <= account.cash:
            break
        qty -= lot
    if qty <= 0:
        return Reject(BlockReason.INSUFFICIENT_CASH, f"现金 {account.cash:.2f} 不够买一手")
    # 按目标仓位买入本来就是“最多买到”，扣掉手续费后少一手不算阻挡
    if qty < planned and order.quantity_spec.kind != QuantityKind.TARGET_PERCENT:
        reduced = (BlockReason.INSUFFICIENT_CASH, "现金不足，按可买数量成交", planned, qty)
    return Filled(price, qty, _fees(ctx, Side.BUY, price, qty, bar.date), slip_cost * qty, reduced)


def _fill_sell(order, bar, account, ctx, price, slip_cost) -> Outcome:
    holding = account.quantity
    spec = order.quantity_spec
    if spec.kind == QuantityKind.SHARES:
        requested = int(spec.value)
    elif spec.kind == QuantityKind.POSITION_PERCENT:
        requested = holding if spec.value >= 1 else int(holding * spec.value)
    else:
        return Reject(BlockReason.INVALID_ORDER, "卖出只能按股数或持仓比例下单")

    sellable = account.sellable(bar.date)
    if sellable == 0:
        return Wait(BlockReason.T_PLUS_1, "当天买入的部分要下一个交易日才能卖", consume=False)

    want = min(requested, holding)
    can = min(want, sellable)
    qty = ctx.rules.sell_quantity(can, holding) if can < holding else holding
    if qty == 0:
        return Reject(BlockReason.LESS_THAN_LOT, f"卖出 {requested} 股不足一手，零股只能一次卖完")

    reduced = None
    if qty < want and requested <= holding:
        reason = BlockReason.T_PLUS_1 if can < want else BlockReason.ODD_LOT
        reduced = (reason, "按可卖数量成交", want, qty)
    fees = _fees(ctx, Side.SELL, price, qty, bar.date)
    return Filled(price, qty, fees, slip_cost * qty, reduced)
