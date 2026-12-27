# 来源：vn.py（https://github.com/vnpy/vnpy）vnpy/trader/object.py，提交 799f1db7，MIT License。
# 改动：OrderData、TradeData 改写为 Order、Fill，去掉交易所、网关、期货开平字段；
#      金额和价格改用 Decimal；新增 QuantitySpec、OrderIntent、Lot、BlockedEvent、
#      DailySnapshot、AccountSnapshot（字段见 specs/001-backtest-v1/data-model.md）。

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from backend.engine.constants import (
    ACTIVE_STATUSES,
    BlockReason,
    OrderType,
    QuantityKind,
    Side,
    Status,
)
from backend.market.fees import FeeBreakdown

__all__ = [
    "AccountSnapshot",
    "ActionEvent",
    "BlockedEvent",
    "DailySnapshot",
    "FeeBreakdown",
    "Fill",
    "Lot",
    "Order",
    "OrderIntent",
    "QuantitySpec",
]


@dataclass(frozen=True)
class QuantitySpec:
    kind: QuantityKind
    value: Decimal

    @staticmethod
    def shares(n: int) -> QuantitySpec:
        return QuantitySpec(QuantityKind.SHARES, Decimal(n))

    @staticmethod
    def amount(v: Decimal | str | int) -> QuantitySpec:
        return QuantitySpec(QuantityKind.AMOUNT, Decimal(v))

    @staticmethod
    def target_percent(v: Decimal | str) -> QuantitySpec:
        return QuantitySpec(QuantityKind.TARGET_PERCENT, Decimal(v))

    @staticmethod
    def position_percent(v: Decimal | str) -> QuantitySpec:
        return QuantitySpec(QuantityKind.POSITION_PERCENT, Decimal(v))


@dataclass(frozen=True)
class OrderIntent:
    """决策来源返回的订单意图（contracts/decision-source.md）。"""

    side: Side
    order_type: OrderType
    quantity: QuantitySpec
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    valid_days: int = 1
    reason: str = ""
    tier: int | None = None


@dataclass
class Order:
    """订单（vn.py OrderData）。"""

    order_id: str
    symbol: str
    side: Side
    order_type: OrderType
    quantity_spec: QuantitySpec
    created_on: date
    active_from: date
    valid_days: int = 1
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    status: Status = Status.SUBMITTED
    reason: str = ""
    tier: int | None = None
    days_tried: int = 0
    filled_quantity: int = 0
    requested_quantity: int | None = None

    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES


@dataclass(frozen=True)
class Fill:
    """成交（vn.py TradeData）。"""

    fill_id: str
    order_id: str
    symbol: str
    date: date
    side: Side
    price: Decimal
    quantity: int
    fees: FeeBreakdown
    slippage_cost: Decimal
    cash_after: Decimal
    reason: str = ""
    tier: int | None = None
    avg_cost_before: Decimal | None = None  # 成交前的平均持仓成本，诊断判断是否亏损卖出用

    @property
    def amount(self) -> Decimal:
        return self.price * self.quantity


@dataclass
class Lot:
    """持仓批次：每次买入形成一批，用于 T+1 和平均成本。"""

    lot_id: str
    symbol: str
    buy_date: date
    quantity: int
    cost_price: Decimal
    sellable_from: date


@dataclass(frozen=True)
class BlockedEvent:
    date: date
    order_id: str
    reason: BlockReason
    detail: str
    requested_quantity: int | None = None
    actual_quantity: int | None = None


@dataclass(frozen=True)
class DailySnapshot:
    date: date
    close: Decimal
    cash: Decimal
    quantity: int
    market_value: Decimal
    equity: Decimal
    position_pct: Decimal
    buy_hold_equity: Decimal | None = None
    avg_cost: Decimal | None = None


@dataclass(frozen=True)
class FundPlan:
    """资金计划（data-model.md FundPlan），撮合买单时由 fund_plan.FundPlanState 检查。"""

    tiers: int
    tier_weights: tuple[Decimal, ...]
    reserve_cash_pct: Decimal = Decimal("0")
    base_on: str = "EQUITY_AT_ROUND_START"


@dataclass(frozen=True)
class TierUse:
    tier: int
    date: date
    amount: Decimal  # 成交金额 + 费用


@dataclass(frozen=True)
class ActionEvent:
    """持仓期间实际发生的除权除息。"""

    date: date
    cash_dividend_per_share: Decimal
    share_ratio: Decimal
    cash_received: Decimal
    quantity_after: int


@dataclass(frozen=True)
class AccountSnapshot:
    """决策来源看到的只读账户。"""

    cash: Decimal
    quantity: int
    sellable: int
    avg_cost: Decimal | None
    market_value: Decimal
    equity: Decimal
    position_pct: Decimal
    lots: tuple[Lot, ...] = field(default_factory=tuple)
