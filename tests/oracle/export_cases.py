"""导出对拍用例：用主环境运行，跑我们的引擎，把行情、除权除息、费率和成交记录写成 JSON。

    uv run python tests/oracle/export_cases.py

对拍环境（backtrader、RQAlpha）只读这些 JSON，不引用主程序。
对拍时滑点设为 0：backtrader 的滑点不按最小价位取整，留着滑点每笔都会差几厘钱，掩盖真正的差异。
"""

from __future__ import annotations

import copy
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.api.backtest_service import BacktestRequest, run_backtest  # noqa: E402
from backend.config import FeeTable, load_config  # noqa: E402
from backend.data.repository import Repository  # noqa: E402
from backend.engine.constants import OrderType, Side  # noqa: E402
from backend.engine.engine import Engine, EngineSettings  # noqa: E402
from backend.engine.objects import OrderIntent, QuantitySpec  # noqa: E402
from backend.market.cn import CNRules  # noqa: E402
from backend.storage.serialize import blocked_rows, fill_rows  # noqa: E402
from backend.strategies import catalog  # noqa: E402

OUT = Path(__file__).resolve().parent / "cases"

FAST, SLOW = 20, 60
LIMIT_OFFSET = -0.01  # 买入挂在信号日收盘价下方 1%，卖出挂在上方 1%
VALID_DAYS = 3


def _limit_raw(shares: int) -> dict:
    raw = copy.deepcopy(catalog.get_raw("builtin.ma_cross"))
    raw["id"] = "oracle.ma_limit"
    raw["name"] = "双均线（限价单）"
    raw["order"] = {"type": "LIMIT", "limit_offset": LIMIT_OFFSET, "valid_days": VALID_DAYS}
    raw["sizing"] = {"kind": "SHARES", "value": shares}
    return raw


CASES = [
    ("cn_600519_ma_cross", "600519.SH", None),
    ("cn_300750_ma_cross", "300750.SZ", None),
    ("cn_600519_ma_limit", "600519.SH", 100),
    ("cn_300750_ma_limit", "300750.SZ", 300),
]


def _no_slippage(table: FeeTable) -> FeeTable:
    zero = {"slippage": Decimal(0)}
    return FeeTable(
        [(d, r.model_copy(update=zero)) for d, r in table._cn],
        [(d, r.model_copy(update=zero)) for d, r in table._us],
    )


def _num(x) -> str:
    return format(Decimal(str(x)).normalize(), "f")


def export(name: str, symbol: str, shares: int | None, cfg, repo: Repository) -> dict:
    stock = cfg.universe.get(symbol)
    raw = _limit_raw(shares) if shares else catalog.get_raw("builtin.ma_cross")
    req = BacktestRequest(symbol, raw["id"], params={"fast": FAST, "slow": SLOW})
    _, result, record = run_backtest(req, cfg, repo, None, raw=raw)

    data = repo.load(symbol, stock.market)
    bars = data._bars
    adj = bars["close"].to_numpy(dtype=float) * bars["adj_factor_back"].to_numpy(dtype=float)
    acts = data._actions
    last = result["equity"][-1]
    return {
        "case": name,
        "symbol": symbol,
        "board": stock.board,
        "start": result["summary"]["start_effective"],
        "end": result["summary"]["end"],
        "initial_cash": record.request["initial_cash"],
        "lot": 100,
        "strategy": {
            "kind": "ma_limit" if shares else "ma_cross",
            "fast": FAST,
            "slow": SLOW,
            "limit_offset": LIMIT_OFFSET,
            "valid_days": VALID_DAYS,
            "shares": shares,
        },
        "fees": cfg.fees.snapshot()["CN"],
        "bars": [
            {
                "date": b.date.isoformat(),
                "open": _num(b.open),
                "high": _num(b.high),
                "low": _num(b.low),
                "close": _num(b.close),
                "preclose": None if b.preclose is None else _num(b.preclose),
                "volume": int(b.volume),
                "adj_close": float(a),
                "trade_status": b.trade_status,
                "is_st": bool(b.is_st),
            }
            for b, a in zip(bars.itertuples(index=False), adj, strict=True)
        ],
        "actions": [
            {
                "ex_date": r.ex_date.isoformat(),
                "cash_dividend_per_share": _num(r.cash_dividend_per_share),
                "share_ratio": _num(r.share_ratio),
            }
            for r in acts.itertuples(index=False)
        ],
        "fills": result["fills"],
        "blocked": result["blocked"],
        "orders": result["orders"],
        "final": {"cash": last["cash"], "quantity": last["quantity"]},
    }


def export_limits(symbol: str, cfg, repo: Repository) -> dict:
    """引擎每天算出的涨跌停价，和 RQAlpha 数据包里交易所公布的价格对照。"""
    stock = cfg.universe.get(symbol)
    rules = CNRules(cfg.markets["CN"])
    rows = []
    listed = 0
    for b in repo.load(symbol, "CN")._bars.itertuples(index=False):
        pre = None if b.preclose is None else Decimal(str(b.preclose))
        lim = None
        if stock.list_date and b.date >= stock.list_date:
            listed += 1
        # 上市后前几个交易日不设涨跌幅，引擎在这几天不交易
        new_listing = stock.list_date and 0 < listed <= rules.first_days_unlimited
        if pre and not new_listing:
            high, low = Decimal(str(b.high)), Decimal(str(b.low))
            lim = rules.bar_limits(stock.board, bool(b.is_st), pre, b.date, high, low)
        rows.append(
            {
                "date": b.date.isoformat(),
                "open": _num(b.open),
                "high": _num(b.high),
                "low": _num(b.low),
                "close": _num(b.close),
                "preclose": None if pre is None else _num(pre),
                "is_st": bool(b.is_st),
                "trade_status": b.trade_status,
                "limit_up": None if lim is None or lim.up is None else _num(lim.up),
                "limit_down": None if lim is None or lim.down is None else _num(lim.down),
            }
        )
    return {"symbol": symbol, "board": stock.board, "bars": rows}


class _SameDaySell:
    """首日开盘同时挂买入和卖出各 100 股，收盘后再挂一次卖出。"""

    def __init__(self):
        self.sold = False

    def on_start(self, ctx):
        q = QuantitySpec.shares(100)
        return [
            OrderIntent(Side.BUY, OrderType.MARKET_OPEN, q),
            OrderIntent(Side.SELL, OrderType.MARKET_OPEN, q),
        ]

    def on_day_close(self, ctx):
        if self.sold:
            return []
        self.sold = True
        return [OrderIntent(Side.SELL, OrderType.MARKET_OPEN, QuantitySpec.shares(100))]


def export_t_plus_1(cfg, repo: Repository) -> dict:
    symbol, start, end = "600519.SH", "2024-01-02", "2024-01-05"
    from datetime import date

    data = repo.load(symbol, "CN")
    settings = EngineSettings(
        symbol, "CN", "MAIN", Decimal(1_000_000), date.fromisoformat(start), date.fromisoformat(end)
    )
    eng = Engine(
        settings, data, CNRules(cfg.markets["CN"]), cfg.fees, _SameDaySell(), with_buy_hold=False
    )
    r = eng.run()
    return {
        "symbol": symbol,
        "start": start,
        "end": end,
        "fills": fill_rows(r.fills),
        "blocked": blocked_rows(r.blocked),
    }


def _write(name: str, obj: dict) -> None:
    (OUT / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    cfg = load_config()
    cfg = cfg.model_copy(update={"fees": _no_slippage(cfg.fees)})
    repo = Repository()
    OUT.mkdir(exist_ok=True)
    for name, symbol, shares in CASES:
        case = export(name, symbol, shares, cfg, repo)
        _write(name, case)
        print(f"{name}: {len(case['fills'])} 笔成交，{len(case['blocked'])} 次阻挡")
    for s in cfg.universe.stocks:
        if s.market == "CN" and repo.has(s.symbol, "CN"):
            lim = export_limits(s.symbol, cfg, repo)
            _write(f"limits_{s.symbol}", lim)
            print(f"limits_{s.symbol}: {len(lim['bars'])} 天")
    _write("t_plus_1", export_t_plus_1(cfg, repo))
    print("t_plus_1: 已导出")


if __name__ == "__main__":
    main()
