"""SC-001：买入持有的回测收益与区间涨跌幅（扣成本、含分红送转）之差 < 0.01 个百分点。

用本机 data/clean 中的真实数据；没有数据时跳过。对照值在测试里逐笔手算：
首日开盘加滑点买入整手，除权日现金分红入账、送转拆股调整股数，末日收盘估值。
"""

from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import pytest

from backend.config import get_config
from backend.data.repository import Repository
from backend.engine.constants import Side
from backend.engine.engine import Engine, EngineSettings
from backend.market.cn import CNRules
from backend.market.fees import calc_fees
from backend.market.us import USRules

pytestmark = pytest.mark.data

START, END = date(2020, 8, 3), date(2026, 12, 24)
D = Decimal


class Idle:
    def on_start(self, ctx):
        return []

    def on_day_close(self, ctx):
        return []


def dec(x) -> Decimal:
    return Decimal(repr(float(x)))


def hand_buy_hold(data, market: str, cash: Decimal, cfg) -> Decimal:
    bars = data._bars[(data._bars["date"] >= START) & (data._bars["date"] <= END)]
    first, last = bars.iloc[0], bars.iloc[-1]
    rates = cfg.fees.cn_on(first["date"]) if market == "CN" else cfg.fees.us_on(first["date"])
    lot = 100 if market == "CN" else 1
    o = dec(first["open"])
    price = min(
        (o * (1 + rates.slippage) / D("0.01")).to_integral_value(ROUND_CEILING) * D("0.01"),
        dec(first["high"]),
    )
    qty = int(cash / price) // lot * lot
    while (
        price * qty + calc_fees(market, Side.BUY, price, qty, first["date"], cfg.fees).total > cash
    ):
        qty -= lot
    cash -= price * qty + calc_fees(market, Side.BUY, price, qty, first["date"], cfg.fees).total
    acts = data._actions
    if not acts.empty:
        acts = acts[(acts["ex_date"] > START) & (acts["ex_date"] <= END)]
        for _, a in acts.sort_values("ex_date").iterrows():
            cash += (dec(a["cash_dividend_per_share"]) * qty).quantize(D("0.01"), ROUND_HALF_UP)
            qty = int((qty * dec(a["share_ratio"])).quantize(D("1"), ROUND_HALF_UP))
    return cash + qty * dec(last["close"])


@pytest.mark.parametrize("symbol", ["600519.SH", "300750.SZ", "AAPL", "NVDA"])
def test_buy_hold_matches_hand_calculation(symbol):
    cfg = get_config()
    stock = cfg.universe.get(symbol)
    repo = Repository()
    if not repo.has(symbol, stock.market):
        pytest.skip(f"本地没有 {symbol} 的数据")
    data = repo.load(symbol, stock.market)
    rules = CNRules(cfg.markets["CN"]) if stock.market == "CN" else USRules(cfg.markets["US"])
    cash = cfg.defaults.initial_cash[stock.market]
    settings = EngineSettings(symbol, stock.market, stock.board, cash, START, END)
    eng = Engine(settings, data, rules, cfg.fees, Idle())
    r = eng.run()

    engine_ret = r.snapshots[-1].buy_hold_equity / cash - 1
    hand_ret = hand_buy_hold(data, stock.market, cash, cfg) / cash - 1
    assert abs(engine_ret - hand_ret) * 100 < D("0.01"), (engine_ret, hand_ret)
