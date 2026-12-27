# 来源：vn.py（https://github.com/vnpy/vnpy）vnpy/trader/constant.py，提交 799f1db7，MIT License。
# 改动：只保留日线股票回测需要的枚举；Direction 改为 Side（BUY/SELL，不做空）；
#      Status 按 docs/rules/order-matching-rules.md 第 3 节调整；新增 OrderType 的 MARKET_OPEN、
#      TAKE_PROFIT，新增 QuantityKind、BlockReason、TradeStatus。枚举值改为 StrEnum，便于序列化。

from enum import StrEnum


class Side(StrEnum):
    """买卖方向（vn.py Direction）。"""

    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    """订单类型（vn.py OrderType）。"""

    MARKET_OPEN = "MARKET_OPEN"  # 开盘价单
    LIMIT = "LIMIT"  # 限价单
    STOP = "STOP"  # 止损单
    TAKE_PROFIT = "TAKE_PROFIT"  # 止盈单（限价卖出）


class Status(StrEnum):
    """订单状态（vn.py Status）。"""

    SUBMITTED = "SUBMITTED"
    ACTIVE = "ACTIVE"
    FILLED = "FILLED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


ACTIVE_STATUSES = frozenset({Status.SUBMITTED, Status.ACTIVE})


class QuantityKind(StrEnum):
    SHARES = "SHARES"
    AMOUNT = "AMOUNT"  # 只能买入
    TARGET_PERCENT = "TARGET_PERCENT"  # 只能买入
    POSITION_PERCENT = "POSITION_PERCENT"  # 只能卖出


class BlockReason(StrEnum):
    LIMIT_UP = "LIMIT_UP"
    LIMIT_DOWN = "LIMIT_DOWN"
    SUSPENDED = "SUSPENDED"
    LESS_THAN_LOT = "LESS_THAN_LOT"
    T_PLUS_1 = "T_PLUS_1"
    INSUFFICIENT_CASH = "INSUFFICIENT_CASH"
    FUND_PLAN_EXHAUSTED = "FUND_PLAN_EXHAUSTED"
    RESERVE_CASH = "RESERVE_CASH"
    LIMIT_NOT_REACHED = "LIMIT_NOT_REACHED"
    EXPIRED = "EXPIRED"
    NOT_LISTED = "NOT_LISTED"
    ODD_LOT = "ODD_LOT"
    NO_POSITION = "NO_POSITION"
    NO_DATA = "NO_DATA"
    INVALID_ORDER = "INVALID_ORDER"
    STOP_FIRST = "STOP_FIRST"


BLOCK_REASON_TEXT = {
    BlockReason.LIMIT_UP: "涨停，无法买入",
    BlockReason.LIMIT_DOWN: "跌停，无法卖出",
    BlockReason.SUSPENDED: "停牌，不能交易",
    BlockReason.LESS_THAN_LOT: "数量不足一手",
    BlockReason.T_PLUS_1: "当天买入的部分要下一个交易日才能卖",
    BlockReason.INSUFFICIENT_CASH: "现金不足",
    BlockReason.FUND_PLAN_EXHAUSTED: "资金计划已用完",
    BlockReason.RESERVE_CASH: "会突破保留现金",
    BlockReason.LIMIT_NOT_REACHED: "当天价格没有达到限价",
    BlockReason.EXPIRED: "订单到期未成交",
    BlockReason.NOT_LISTED: "尚未上市或在上市初期",
    BlockReason.ODD_LOT: "零股只能一次性全部卖出",
    BlockReason.NO_POSITION: "没有可卖的持仓",
    BlockReason.NO_DATA: "当天没有行情数据",
    BlockReason.INVALID_ORDER: "订单写法不合法",
    BlockReason.STOP_FIRST: "同一天止损已触发，止盈不执行",
}


class TradeStatus(StrEnum):
    TRADING = "TRADING"
    SUSPENDED = "SUSPENDED"
