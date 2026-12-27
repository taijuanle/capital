from __future__ import annotations

from datetime import date
from decimal import Decimal

from backend.config import get_config
from backend.engine.constants import OrderType, Side
from backend.engine.engine import Engine, EngineSettings
from backend.engine.objects import FundPlan, OrderIntent, QuantitySpec
from backend.market.cn import CNRules
from backend.market.us import USRules
from backend.strategies.base import DayContext
from tests.conftest import load_fixture

D = Decimal


class ScriptedSource:
    """按日期返回预先写好的订单意图，用于规则测试。"""

    def __init__(self, script: dict[date, list[OrderIntent]]):
        self.script = script
        self.contexts: list[DayContext] = []

    def on_start(self, ctx) -> None:
        pass

    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]:
        self.contexts.append(ctx)
        return list(self.script.get(ctx.today, []))


def buy_open(n: int, **kw) -> OrderIntent:
    return OrderIntent(Side.BUY, OrderType.MARKET_OPEN, QuantitySpec.shares(n), **kw)


def sell_open(n: int, **kw) -> OrderIntent:
    return OrderIntent(Side.SELL, OrderType.MARKET_OPEN, QuantitySpec.shares(n), **kw)


def buy_limit(n: int, price: str, **kw) -> OrderIntent:
    return OrderIntent(
        Side.BUY, OrderType.LIMIT, QuantitySpec.shares(n), limit_price=D(price), **kw
    )


def sell_limit(n: int, price: str, **kw) -> OrderIntent:
    return OrderIntent(
        Side.SELL, OrderType.LIMIT, QuantitySpec.shares(n), limit_price=D(price), **kw
    )


def stop_loss(price: str, pct: str = "1", **kw) -> OrderIntent:
    return OrderIntent(
        Side.SELL, OrderType.STOP, QuantitySpec.position_percent(pct), stop_price=D(price), **kw
    )


def take_profit(price: str, pct: str = "1", **kw) -> OrderIntent:
    return OrderIntent(
        Side.SELL,
        OrderType.TAKE_PROFIT,
        QuantitySpec.position_percent(pct),
        limit_price=D(price),
        **kw,
    )


def blocks_of(result, order_id: str):
    return [b.reason for b in result.blocked if b.order_id == order_id]


def make_engine(
    data,
    symbol: str,
    script: dict[date, list[OrderIntent]],
    *,
    board: str = "MAIN",
    initial_cash: str | None = None,
    list_date: date | None = None,
    start: date | None = None,
    end: date | None = None,
    fund_plan: FundPlan | None = None,
) -> Engine:
    cfg = get_config()
    market = "US" if "." not in symbol else "CN"
    rules = CNRules(cfg.markets["CN"]) if market == "CN" else USRules(cfg.markets["US"])
    settings = EngineSettings(
        symbol=symbol,
        market=market,
        board=board,
        initial_cash=D(initial_cash) if initial_cash else cfg.defaults.initial_cash[market],
        start=start or data.first_date,
        end=end or data.last_date,
        list_date=list_date,
    )
    return Engine(settings, data, rules, cfg.fees, ScriptedSource(script), fund_plan=fund_plan)


def run_fixture(
    fixture: str,
    symbol: str,
    script: dict[date, list[OrderIntent]],
    *,
    board: str = "MAIN",
    initial_cash: str | None = None,
    list_date: date | None = None,
    start: date | None = None,
    end: date | None = None,
    fund_plan: FundPlan | None = None,
):
    data = load_fixture(fixture, symbol)
    return make_engine(
        data,
        symbol,
        script,
        board=board,
        initial_cash=initial_cash,
        list_date=list_date,
        start=start,
        end=end,
        fund_plan=fund_plan,
    ).run()
