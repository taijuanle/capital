"""账户：现金、持仓批次、T+1 可卖数量、除权除息入账（docs/rules/cn-trading-rules.md T1–T4）。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from backend.engine.objects import AccountSnapshot, Lot
from backend.market.base import MarketRules
from backend.market.calendar import next_session

ZERO = Decimal("0")


class Account:
    def __init__(self, symbol: str, initial_cash: Decimal, rules: MarketRules, calendar: str):
        self.symbol = symbol
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.rules = rules
        self.calendar = calendar
        self.lots: list[Lot] = []
        self._lot_seq = 0

    @property
    def quantity(self) -> int:
        return sum(lot.quantity for lot in self.lots)

    def sellable(self, day: date) -> int:
        return sum(lot.quantity for lot in self.lots if lot.sellable_from <= day)

    def avg_cost(self) -> Decimal | None:
        q = self.quantity
        if q == 0:
            return None
        return sum((lot.cost_price * lot.quantity for lot in self.lots), ZERO) / q

    def _sellable_from(self, day: date) -> date:
        if self.rules.settlement_days == 0:
            return day
        d = day
        for _ in range(self.rules.settlement_days):
            d = next_session(self.calendar, d)
        return d

    def buy(self, day: date, quantity: int, price: Decimal, fees: Decimal) -> Lot:
        cost = price * quantity + fees
        if cost > self.cash:
            raise ValueError("现金不足，撮合前应已检查")
        self.cash -= cost
        self._lot_seq += 1
        lot = Lot(
            lot_id=f"L{self._lot_seq:04d}",
            symbol=self.symbol,
            buy_date=day,
            quantity=quantity,
            cost_price=cost / quantity,
            sellable_from=self._sellable_from(day),
        )
        self.lots.append(lot)
        return lot

    def sell(self, day: date, quantity: int, price: Decimal, fees: Decimal) -> None:
        """先进先出，只从已可卖的批次中扣减。"""
        if quantity > self.sellable(day):
            raise ValueError("可卖数量不足，撮合前应已检查")
        remaining = quantity
        for lot in self.lots:
            if remaining == 0:
                break
            if lot.sellable_from > day:
                continue
            take = min(lot.quantity, remaining)
            lot.quantity -= take
            remaining -= take
        self.lots = [lot for lot in self.lots if lot.quantity > 0]
        self.cash += price * quantity - fees

    def apply_corporate_action(self, cash_per_share: Decimal, share_ratio: Decimal) -> Decimal:
        """除权除息日开盘前调用。返回入账的现金分红。"""
        dividend = (cash_per_share * self.quantity).quantize(Decimal("0.01"), ROUND_HALF_UP)
        self.cash += dividend
        if share_ratio != 1:
            for lot in self.lots:
                new_qty = int((lot.quantity * share_ratio).quantize(Decimal("1"), ROUND_HALF_UP))
                lot.cost_price = lot.cost_price * lot.quantity / new_qty
                lot.quantity = new_qty
        return dividend

    def market_value(self, price: Decimal) -> Decimal:
        return price * self.quantity

    def equity(self, price: Decimal) -> Decimal:
        return self.cash + self.market_value(price)

    def snapshot(self, day: date, price: Decimal) -> AccountSnapshot:
        mv = self.market_value(price)
        eq = self.cash + mv
        return AccountSnapshot(
            cash=self.cash,
            quantity=self.quantity,
            sellable=self.sellable(day),
            avg_cost=self.avg_cost(),
            market_value=mv,
            equity=eq,
            position_pct=(mv / eq) if eq > 0 else ZERO,
            lots=tuple(replace(lot) for lot in self.lots),
        )
