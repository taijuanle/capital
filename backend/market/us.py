"""美股规则：1 股为单位、T+0、没有涨跌停（产品方案第 8.5 节）。"""

from backend.market.base import MarketRules


class USRules(MarketRules):
    market = "US"
