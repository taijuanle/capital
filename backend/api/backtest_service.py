"""一次回测的完整流程：取数据 → 解释策略 → 引擎逐日推进 → 按轮统计和指标 → 存档。"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from backend import __version__
from backend.analysis import metrics as metrics_mod
from backend.analysis.roundtrips import build_round_trips
from backend.api.errors import ApiError
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.engine.engine import Engine, EngineSettings
from backend.market.cn import CNRules
from backend.market.us import USRules
from backend.storage.runs import RunRecord, RunStore
from backend.storage.serialize import build_result
from backend.strategies import catalog
from backend.strategies.definition import StrategyError, resolve, warnings
from backend.strategies.indicators import REGISTRY
from backend.strategies.rule_strategy import RuleStrategy, fund_plan_of

BENCHMARK = {"CN": "000300.SH", "US": "SPY"}
MARKET_NAME = {"CN": " A 股", "US": "美股"}


@dataclass(frozen=True)
class BacktestRequest:
    symbol: str
    strategy_id: str
    start: date | None = None
    end: date | None = None
    params: dict = field(default_factory=dict)
    initial_cash: Decimal | None = None

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "strategy_id": self.strategy_id,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "params": self.params,
            "initial_cash": str(self.initial_cash) if self.initial_cash is not None else None,
        }

    @staticmethod
    def from_dict(d: dict) -> BacktestRequest:
        return BacktestRequest(
            symbol=d["symbol"],
            strategy_id=d["strategy_id"],
            start=date.fromisoformat(d["start"]) if d.get("start") else None,
            end=date.fromisoformat(d["end"]) if d.get("end") else None,
            params=d.get("params") or {},
            initial_cash=Decimal(d["initial_cash"]) if d.get("initial_cash") else None,
        )


def new_run_id() -> str:
    return datetime.now().strftime("R%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def _rules(cfg: AppConfig, market: str):
    return CNRules(cfg.markets["CN"]) if market == "CN" else USRules(cfg.markets["US"])


def _scope_message(d) -> str:
    market = MARKET_NAME[d.market_scope]
    msg = f"策略“{d.name}”只适用于{market}"
    if any(REGISTRY[c.indicator].markets == "CN" for c in d.all_conditions()):
        msg += "：美股没有估值数据，请改用按价格判断的模板，例如“低位分批建仓”"
    return msg


def run_backtest(
    req: BacktestRequest,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    raw: dict | None = None,
) -> tuple[str, dict, RunRecord]:
    """raw 为策略定义原文；重算时传入存档里的快照，内置策略之后改了也不影响。

    存档里的 request 记录实际使用的区间和初始资金，默认值之后改了，重算也不受影响。
    """
    try:
        stock = cfg.universe.get(req.symbol)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {req.symbol}") from e
    if not repo.has(req.symbol, stock.market):
        raise ApiError(404, "NO_DATA", f"本地没有 {req.symbol} 的数据，请先更新数据")
    if raw is None:
        try:
            raw = catalog.get_raw(req.strategy_id)
        except KeyError as e:
            raise ApiError(404, "UNKNOWN_STRATEGY", f"没有策略 {req.strategy_id}") from e
    try:
        definition = resolve(raw, req.params)
    except StrategyError as e:
        raise ApiError(400, "INVALID_PARAMS", str(e)) from e
    if definition.market_scope not in ("ALL", stock.market):
        raise ApiError(400, "MARKET_SCOPE", _scope_message(definition))

    data = repo.load(req.symbol, stock.market)
    start = req.start or date.fromisoformat(str(cfg.defaults.default_range["start"]))
    end = req.end or data.last_date
    if start > data.last_date or end < data.first_date:
        raise ApiError(
            400,
            "NO_DATA_IN_RANGE",
            f"{req.symbol} 的数据范围是 {data.first_date} 至 {data.last_date}，所选区间内没有数据",
        )
    if start > end:
        raise ApiError(400, "BAD_RANGE", "起始日晚于结束日")
    cash = req.initial_cash or cfg.defaults.initial_cash[stock.market]
    if cash <= 0:
        raise ApiError(400, "BAD_CASH", "初始资金必须大于 0")

    notes: list[str] = []
    bsym = BENCHMARK[stock.market]
    bmarket = cfg.universe.get(bsym).market
    benchmark = repo.load(bsym, bmarket) if repo.has(bsym, bmarket) else None
    uses_benchmark = any(c.indicator == "benchmark_above_sma" for c in definition.all_conditions())
    if uses_benchmark and benchmark is None:
        notes.append(f"本地没有基准 {bsym} 的数据，大盘过滤条件始终不满足")

    settings = EngineSettings(req.symbol, stock.market, stock.board, cash, start, end)
    engine = Engine(
        settings,
        data,
        _rules(cfg, stock.market),
        cfg.fees,
        RuleStrategy(definition),
        benchmark=benchmark,
        fund_plan=fund_plan_of(definition),
    )
    r = engine.run()
    rounds = build_round_trips(r.fills, r.snapshots, r.actions)
    ms = metrics_mod.compute(
        r.snapshots,
        r.fills,
        r.blocked,
        rounds,
        cash,
        float(cfg.defaults.risk_free_rate),
        currency="元" if stock.market == "CN" else "美元",
    )
    result = build_result(
        start_effective=r.snapshots[0].date if r.snapshots else None,
        end=r.snapshots[-1].date if r.snapshots else None,
        notes=notes + warnings(definition) + r.notes,
        snapshots=r.snapshots,
        fills=r.fills,
        blocked=r.blocked,
        orders=r.orders,
        rounds=rounds,
        metrics=ms,
        fund_plan=engine.fund_plan.plan if engine.fund_plan else None,
        tier_rounds=engine.fund_plan.rounds() if engine.fund_plan else None,
    )
    data_version = {req.symbol: repo.data_version(req.symbol, stock.market)}
    if benchmark is not None:
        data_version[bsym] = repo.data_version(bsym, bmarket)
    record = RunRecord(
        run_id=new_run_id(),
        kind="BACKTEST",
        created_at=datetime.now(),
        symbol=req.symbol,
        start=start,
        end=end,
        strategy_id=req.strategy_id,
        strategy_name=definition.name,
        request=BacktestRequest(
            req.symbol, req.strategy_id, start, end, req.params, cash
        ).to_dict(),
        strategy_snapshot={"raw": raw, "resolved": definition.model_dump(mode="json")},
        config_snapshot=cfg.snapshot() | {"initial_cash": str(cash)},
        data_version=data_version,
        engine_version=__version__,
        result=result,
    )
    if store is not None:
        store.save(record)
    return record.run_id, result, record
