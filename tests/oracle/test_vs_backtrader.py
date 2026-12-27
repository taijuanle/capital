"""与 backtrader 对拍：同样的数据、费用和一手 100 股，逐笔比较成交日期、方向、价格、数量和费用。

backtrader 负责撮合与记账；下面的策略只负责“什么时候下什么单”，口径与我们的双均线一致：
- 信号日收盘判断，下一交易日执行；首个信号日是区间第一天的前一个交易日。
- 均线用后复权收盘价；成交用当天真实（不复权）价格。
- 全仓买入在成交日开盘时按开盘价、可用现金和手续费换算股数，取整到一手。
- 限价单有效 N 个交易日，到期没成交就撤单；有未完成订单时不下新单。
- 除权除息日开盘前：现金分红入账；送转按比例调整股数（四舍五入到股）。
backtrader 没有涨跌停、停牌和除权除息；逐笔不一致时，必须能归入下面列出的已知原因，否则判为失败。
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import backtrader as bt
import pandas as pd
import pytest
from common import cent, cn_fees, load_cases, price_limits

CASES = load_cases()


class Feed(bt.feeds.PandasData):
    lines = ("adjclose",)
    params = (("adjclose", -1), ("openinterest", None))


class CNCommission(bt.CommInfoBase):
    """A 股费用：佣金万 2.5 最低 5 元、卖出印花税、过户费，各项分别四舍五入到分。"""

    params = (("stocklike", True), ("commtype", bt.CommInfoBase.COMM_FIXED))

    def __init__(self, schedule, clock):
        super().__init__()
        self.schedule = schedule
        self.clock = clock

    def _getcommission(self, size, price, pseudoexec):
        side = "BUY" if size > 0 else "SELL"
        fees = cn_fees(self.schedule, side, Decimal(str(price)), abs(int(size)), self.clock())
        return float(fees["total"])


class MovingAverage(bt.Strategy):
    params = (("case", None),)

    def __init__(self):
        c = self.p.case
        s = c["strategy"]
        self.s = s
        self.first_day = date.fromisoformat(c["start"])
        self.last_day = date.fromisoformat(c["end"])
        days = [date.fromisoformat(b["date"]) for b in c["bars"]]
        self.signal_from = days[days.index(self.first_day) - 1]
        self.closes = {date.fromisoformat(b["date"]): Decimal(b["close"]) for b in c["bars"]}
        self.actions = {
            date.fromisoformat(a["ex_date"]): (
                Decimal(a["cash_dividend_per_share"]),
                Decimal(a["share_ratio"]),
            )
            for a in c["actions"]
        }
        self.fast = bt.ind.SMA(self.data.adjclose, period=s["fast"])
        self.slow = bt.ind.SMA(self.data.adjclose, period=s["slow"])
        self.pending: tuple[str, Decimal | None] | None = None
        self.order = None
        self.order_bars = 0
        self.fills: list[dict] = []
        self.expired: list[date] = []

    def today(self) -> date:
        return self.data.datetime.date(0)

    def _corporate_action(self, today: date) -> Decimal:
        act = self.actions.get(today)
        pos = self.getposition()
        if not act or pos.size == 0:
            return Decimal(0)
        per_share, ratio = act
        dividend = cent(per_share * pos.size)
        if dividend:
            self.broker.add_cash(float(dividend))
            self.broker.getvalue()  # backtrader 在估值时才把追加的现金记入账户
        if ratio != 1:
            new = int((Decimal(pos.size) * ratio).quantize(Decimal(1), ROUND_HALF_UP))
            pos.price = pos.price * pos.size / new
            pos.size = new
        return dividend

    def _all_in_quantity(self, price: Decimal, cash: Decimal) -> int:
        lot = self.p.case["lot"]
        qty = int(cash / price) // lot * lot
        while qty > 0:
            fee = cn_fees(self.p.case["fees"], "BUY", price, qty, self.today())["total"]
            if price * qty + fee <= cash:
                break
            qty -= lot
        return qty

    def next_open(self):
        today = self.today()
        if today < self.first_day or today > self.last_day:
            return
        self._corporate_action(today)
        if self.pending is None:
            return
        side, limit = self.pending
        self.pending = None
        size_pos = self.getposition().size
        if side == "BUY":
            if self.s["kind"] == "ma_cross":
                cash = Decimal(str(round(self.broker.getcash(), 2)))
                qty = self._all_in_quantity(Decimal(str(self.data.open[0])), cash)
                if qty == 0:
                    return
                self.order = self.buy(size=qty, exectype=bt.Order.Market)
            else:
                self.order = self.buy(
                    size=self.s["shares"], exectype=bt.Order.Limit, price=float(limit)
                )
        else:
            if self.s["kind"] == "ma_cross":
                self.order = self.sell(size=size_pos, exectype=bt.Order.Market)
            else:
                self.order = self.sell(size=size_pos, exectype=bt.Order.Limit, price=float(limit))
        self.order_bars = 0

    def notify_order(self, order):
        if order.status == order.Completed:
            ex = order.executed
            self.fills.append(
                {
                    "date": self.today(),
                    "side": "BUY" if order.isbuy() else "SELL",
                    "price": Decimal(str(round(ex.price, 4))).normalize(),
                    "quantity": abs(int(ex.size)),
                    "fees": Decimal(str(round(ex.comm, 2))),
                }
            )
        # 撤单通知会晚一根 K 线才到，那时可能已经挂了新单，只清当前这张
        if not order.alive() and order is self.order:
            self.order = None

    def next(self):
        today = self.today()
        if self.order is not None:
            self.order_bars += 1
            if self.order_bars >= self.s["valid_days"]:
                self.cancel(self.order)
                self.expired.append(today)
                self.order = None
            else:
                return
        if today < self.signal_from or today >= self.last_day:
            return
        qty = self.position.size
        fast, slow = self.fast[0], self.slow[0]
        close = self.closes[today]
        offset = Decimal(str(self.s["limit_offset"]))
        if qty == 0 and fast >= slow:
            self.pending = ("BUY", cent(close * (1 + offset)))
        elif qty > 0 and fast < slow:
            self.pending = ("SELL", cent(close * (1 - offset)))


def run_backtrader(case: dict):
    df = pd.DataFrame(case["bars"])
    df["datetime"] = pd.to_datetime(df["date"])
    df = df.set_index("datetime")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    df = df.rename(columns={"adj_close": "adjclose"})[
        ["open", "high", "low", "close", "volume", "adjclose"]
    ]
    df = df[df.index <= pd.Timestamp(case["end"])]

    cerebro = bt.Cerebro(stdstats=False, cheat_on_open=True)
    data = Feed(dataname=df)
    cerebro.adddata(data)
    cerebro.broker.setcash(float(case["initial_cash"]))
    cerebro.broker.set_checksubmit(False)
    cerebro.broker.addcommissioninfo(
        CNCommission(case["fees"], clock=lambda: data.datetime.date(0))
    )
    cerebro.addstrategy(MovingAverage, case=case)
    strat = cerebro.run()[0]
    return strat, cerebro.broker


def _ours(case: dict) -> list[dict]:
    return [
        {
            "date": date.fromisoformat(f["date"]),
            "side": f["side"],
            "price": Decimal(f["price"]).normalize(),
            "quantity": f["quantity"],
            "fees": Decimal(f["fees"]["total"]),
        }
        for f in case["fills"]
    ]


def explain(case: dict, ours: dict | None, theirs: dict | None) -> str | None:
    """把一处不一致归入已知原因；归不进去返回 None。"""
    if theirs is None or (ours is not None and ours["date"] < theirs["date"]):
        return None  # 我们先成交而 backtrader 没有：没有已知原因
    bars = {b["date"]: b for b in case["bars"]}
    day = theirs["date"]
    b = bars[day.isoformat()]
    high, low, open_ = Decimal(b["high"]), Decimal(b["low"]), Decimal(b["open"])
    price = theirs["price"]
    if case["strategy"]["kind"] == "ma_limit":
        if theirs["side"] == "BUY" and low == price and open_ > price:
            return "最低价正好等于买入限价：backtrader 判成交，我们要求跌破限价才成交"
        if theirs["side"] == "SELL" and high == price and open_ < price:
            return "最高价正好等于卖出限价：backtrader 判成交，我们要求突破限价才成交"
    if b["preclose"] is not None:
        up, down = price_limits(case["board"], Decimal(b["preclose"]), day, b["is_st"])
        if theirs["side"] == "BUY" and open_ >= up:
            return "开盘即涨停：我们按规则不能买入，backtrader 没有涨跌停"
        if theirs["side"] == "SELL" and open_ <= down:
            return "开盘即跌停：我们按规则不能卖出，backtrader 没有涨跌停"
    if b["trade_status"] != "TRADING":
        return "停牌日：我们不成交，backtrader 照常撮合"
    return None


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_fills_match_backtrader(case):
    strat, broker = run_backtrader(case)
    ours, theirs = _ours(case), strat.fills
    assert ours, "我们的引擎在这个用例里没有成交，用例无效"

    diverged = False
    for i in range(max(len(ours), len(theirs))):
        a = ours[i] if i < len(ours) else None
        b = theirs[i] if i < len(theirs) else None
        if a == b:
            continue
        reason = explain(case, a, b)
        assert reason, f"{case['case']} 第 {i + 1} 笔不一致，原因不明：\n我们 {a}\nbacktrader {b}"
        if a and b and {**a, "date": None} == {**b, "date": None}:
            continue  # 同一张单只是成交日不同，之后的持仓和现金仍然一样，继续逐笔比较
        diverged = True
        break  # 成交本身不同，之后的持仓不同，逐笔比较没有意义

    if not diverged:
        assert Decimal(str(round(broker.getcash(), 2))) == Decimal(case["final"]["cash"])
        assert strat.position.size == case["final"]["quantity"]
