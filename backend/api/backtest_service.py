"""一次回测的完整流程：取数据 → 解释策略 → 引擎逐日推进 → 按轮统计、指标和诊断 → 存档。

prepare() 校验请求并准备数据；run_engine() 只跑引擎；execute() 跑完整流程并存档。
对比功能用同一套步骤，只是换决策来源或策略定义。
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from backend import __version__
from backend.analysis import metrics as metrics_mod
from backend.analysis.diagnostics import PriceSeries, diagnose
from backend.analysis.roundtrips import build_round_trips
from backend.api import strategy_source
from backend.api.errors import ApiError
from backend.config import (
    EDITABLE_FEES,
    FEE_LABELS,
    AppConfig,
    FeeOverrideError,
    FeeTable,
    StockConfig,
    fee_display,
    fee_text,
    parse_fee_overrides,
)
from backend.data.repository import Repository, SymbolData
from backend.engine.engine import Engine, EngineSettings, RunResult
from backend.market.cn import CNRules
from backend.market.us import USRules
from backend.storage.runs import RunRecord, RunStore
from backend.storage.serialize import build_result
from backend.strategies.components import Evaluator
from backend.strategies.definition import (
    StrategyDefinition,
    StrategyError,
    resolve,
    valuation_needs,
    warnings,
)
from backend.strategies.indicators import VALUATION_FIELD, VALUATION_LABEL, IndicatorInput
from backend.strategies.rule_strategy import RuleStrategy, fund_plan_of

MARKET_NAME = {"CN": " A 股", "US": "美股"}
# config/fees.yaml 只有现行过户费（contracts/config-files.md）
TRANSFER_FEE_CURRENT_FROM = date(2022, 4, 29)
TRANSFER_FEE_NOTE = (
    "2022-04-29 之前的过户费也按现行的成交金额 0.001% 计算，和当时的实际收费略有出入，金额很小"
)


@dataclass(frozen=True)
class BacktestRequest:
    symbol: str
    strategy_id: str
    start: date | None = None
    end: date | None = None
    params: dict = field(default_factory=dict)
    initial_cash: Decimal | None = None
    # 本次覆盖的费率 {字段: 数值字符串}；空表示全用默认值
    fees: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "strategy_id": self.strategy_id,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "params": self.params,
            "initial_cash": str(self.initial_cash) if self.initial_cash is not None else None,
            "fees": self.fees,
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
            fees=d.get("fees") or {},
        )


def new_run_id() -> str:
    return datetime.now().strftime("R%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def rules_for(cfg: AppConfig, market: str):
    return CNRules(cfg.markets["CN"]) if market == "CN" else USRules(cfg.markets["US"])


def engine_settings(
    stock: StockConfig, initial_cash: Decimal, start: date, end: date
) -> EngineSettings:
    """上市日来自股票池配置，引擎据此在上市后前几个交易日不交易。"""
    return EngineSettings(
        stock.symbol, stock.market, stock.board, initial_cash, start, end, stock.list_date
    )


def _scope_message(d) -> str:
    return f"策略“{d.name}”只适用于{MARKET_NAME[d.market_scope]}"


def no_valuation_reason(stock: StockConfig, need: str = "pe") -> str:
    """这只股票为什么没有某项估值数据。"""
    label = VALUATION_LABEL[need]
    if stock.valuation_note:
        return f"{stock.name}没有估值数据：{stock.valuation_note}"
    if need == "pb" and stock.market == "US":
        return "美股只算市盈率，没有市净率数据"
    return f"本地还没有{stock.name}的{label}数据，请先在数据页更新数据"


def check_valuation(definition: StrategyDefinition, stock: StockConfig, data: SymbolData) -> None:
    for need in valuation_needs(definition):
        if not data.has_valuation(VALUATION_FIELD[need]):
            raise ApiError(
                400,
                "NO_VALUATION",
                f"策略“{definition.name}”用到{VALUATION_LABEL[need]}。"
                f"{no_valuation_reason(stock, need)}。可以改用按价格判断的模板，例如“低位分批建仓”",
            )


@dataclass(frozen=True)
class Setup:
    """校验过的一次回测：request 里的区间和初始资金已换成实际使用的值。"""

    req: BacktestRequest
    stock: StockConfig
    data: SymbolData
    raw: dict
    definition: StrategyDefinition
    benchmark: SymbolData | None
    benchmark_symbol: str
    benchmark_market: str
    fees: FeeTable
    notes: tuple[str, ...] = ()

    @property
    def currency(self) -> str:
        return "元" if self.stock.market == "CN" else "美元"

    def with_definition(self, raw: dict, definition: StrategyDefinition) -> Setup:
        return replace(self, raw=raw, definition=definition)


def stock_of(cfg: AppConfig, repo: Repository, symbol: str) -> StockConfig:
    try:
        stock = cfg.universe.get(symbol)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {symbol}") from e
    if not repo.has(symbol, stock.market):
        raise ApiError(404, "NO_DATA", f"本地没有 {symbol} 的数据，请先更新数据")
    return stock


def resolve_for(raw: dict, params: dict | None, stock: StockConfig) -> StrategyDefinition:
    try:
        definition = resolve(raw, params)
    except StrategyError as e:
        raise ApiError(400, "INVALID_PARAMS", str(e)) from e
    if definition.market_scope not in ("ALL", stock.market):
        raise ApiError(400, "MARKET_SCOPE", _scope_message(definition))
    return definition


def fees_for(cfg: AppConfig, market: str, overrides: dict) -> tuple[FeeTable, dict, str | None]:
    """本次使用的费率表、整理后的覆盖值和结果说明；覆盖值不合规返回 400 BAD_FEES。"""
    try:
        parsed = parse_fee_overrides(market, overrides or {})
        table = cfg.fees.with_overrides(market, overrides or {})
    except FeeOverrideError as e:
        raise ApiError(400, "BAD_FEES", str(e)) from e
    values = {k: parsed[k] for k in EDITABLE_FEES[market] if k in parsed}
    if not values:
        return table, {}, None
    default = cfg.fees.current(market)
    labels = FEE_LABELS[market]
    changes = "、".join(
        f"{labels[k]} {fee_display(market, k, v)}"
        f"（默认 {fee_display(market, k, getattr(default, k))}）"
        for k, v in values.items()
    )
    return table, {k: fee_text(v) for k, v in values.items()}, f"本次使用了自定义费用：{changes}"


def _signal_start_notes(
    definition: StrategyDefinition,
    data: SymbolData,
    benchmark: SymbolData | None,
    start: date,
    end: date,
) -> list[str]:
    """买入条件里的指标要攒够天数才有值；晚于区间开始时说明此前不会买入。"""
    view = data.view_at(min(end, data.last_date))
    bview = None
    if benchmark is not None and benchmark.first_date <= view.today:
        bview = benchmark.view_at(view.today)
    idx, label = Evaluator(IndicatorInput(view, bview)).entry_ready(definition)
    if idx is None:
        return [f"买入条件用到的“{label}”在所选区间内一直没有值，不会产生买入信号"]
    ready = view.dates[idx]
    if ready > max(start, data.first_date):
        return [f"买入条件用到的“{label}”从 {ready} 起才有值，此前不会产生买入信号"]
    return []


def prepare(
    req: BacktestRequest, cfg: AppConfig, repo: Repository, raw: dict | None = None
) -> Setup:
    """raw 为策略定义原文；重算时传入存档里的快照，内置策略之后改了也不影响。"""
    stock = stock_of(cfg, repo, req.symbol)
    fees, fee_overrides, fee_note = fees_for(cfg, stock.market, req.fees)
    if raw is None:
        try:
            raw = strategy_source.get_raw(req.strategy_id)
        except KeyError as e:
            raise ApiError(404, "UNKNOWN_STRATEGY", f"没有策略 {req.strategy_id}") from e
    definition = resolve_for(raw, req.params, stock)

    data = repo.load(req.symbol, stock.market)
    check_valuation(definition, stock, data)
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

    bsym = cfg.universe.market_benchmark[stock.market]
    bmarket = cfg.universe.get(bsym).market
    benchmark = repo.load(bsym, bmarket) if repo.has(bsym, bmarket) else None
    notes = [fee_note] if fee_note else []
    uses_benchmark = any(c.indicator == "benchmark_above_sma" for c in definition.all_conditions())
    if uses_benchmark and benchmark is None:
        notes.append(f"本地没有基准 {bsym} 的数据，大盘过滤条件始终不满足")
    if stock.market == "CN" and start < TRANSFER_FEE_CURRENT_FROM:
        notes.append(TRANSFER_FEE_NOTE)
    for need in valuation_needs(definition):
        since = data.valuation_from(VALUATION_FIELD[need])
        if since and since > start:
            notes.append(
                f"{stock.name}的{VALUATION_LABEL[need]}从 {since} 才有，此前估值类条件不成立"
            )
    if not (uses_benchmark and benchmark is None):
        notes += _signal_start_notes(definition, data, benchmark, start, end)
    effective = BacktestRequest(
        req.symbol, req.strategy_id, start, end, req.params, cash, fee_overrides
    )
    return Setup(
        effective, stock, data, raw, definition, benchmark, bsym, bmarket, fees, tuple(notes)
    )


def run_engine(
    s: Setup, cfg: AppConfig, source: Any = None, *, use_fund_plan: bool = True
) -> tuple[Engine, RunResult]:
    req = s.req
    settings = engine_settings(s.stock, req.initial_cash, req.start, req.end)
    engine = Engine(
        settings,
        s.data,
        rules_for(cfg, s.stock.market),
        s.fees,
        source or RuleStrategy(s.definition),
        benchmark=s.benchmark,
        fund_plan=fund_plan_of(s.definition) if use_fund_plan else None,
    )
    return engine, engine.run()


def price_series(data: SymbolData, r: RunResult) -> PriceSeries:
    if not r.snapshots:
        return PriceSeries([], [], [])
    bars = data.view_at(r.snapshots[-1].date).bars()
    bars = bars[bars["date"] >= r.snapshots[0].date]
    return PriceSeries(
        list(bars["date"]),
        bars["close"].astype(float).tolist(),
        bars["adj_factor_back"].astype(float).tolist(),
    )


def build(s: Setup, cfg: AppConfig, engine: Engine, r: RunResult) -> dict:
    rounds = build_round_trips(r.fills, r.snapshots, r.actions)
    ms = metrics_mod.compute(
        r.snapshots,
        r.fills,
        r.blocked,
        rounds,
        s.req.initial_cash,
        float(cfg.defaults.risk_free_rate),
        currency=s.currency,
    )
    diag = diagnose(
        r.fills, r.blocked, r.orders, rounds, price_series(s.data, r), currency=s.currency
    )
    fp = engine.fund_plan
    return build_result(
        start_effective=r.snapshots[0].date if r.snapshots else None,
        end=r.snapshots[-1].date if r.snapshots else None,
        notes=list(s.notes) + warnings(s.definition) + r.notes,
        snapshots=r.snapshots,
        fills=r.fills,
        blocked=r.blocked,
        orders=r.orders,
        rounds=rounds,
        metrics=ms,
        diagnostics=diag,
        fund_plan=fp.plan if fp else None,
        tier_rounds=fp.rounds() if fp else None,
    )


def record_of(
    s: Setup,
    cfg: AppConfig,
    repo: Repository,
    result: dict,
    *,
    kind: str = "BACKTEST",
    parent_id: str | None = None,
    extra_request: dict | None = None,
) -> RunRecord:
    req = s.req
    data_version = {req.symbol: repo.data_version(req.symbol, s.stock.market)}
    if s.benchmark is not None:
        data_version[s.benchmark_symbol] = repo.data_version(s.benchmark_symbol, s.benchmark_market)
    return RunRecord(
        run_id=new_run_id(),
        kind=kind,
        created_at=datetime.now(),
        symbol=req.symbol,
        start=req.start,
        end=req.end,
        strategy_id=req.strategy_id,
        strategy_name=s.definition.name,
        request=req.to_dict() | (extra_request or {}),
        strategy_snapshot={"raw": s.raw, "resolved": s.definition.model_dump(mode="json")},
        config_snapshot=cfg.snapshot()
        | {"fees": s.fees.snapshot(), "initial_cash": str(req.initial_cash)},
        data_version=data_version,
        engine_version=__version__,
        result=result,
        parent_id=parent_id,
    )


def execute(
    s: Setup,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    source: Any = None,
    *,
    use_fund_plan: bool = True,
    kind: str = "BACKTEST",
    parent_id: str | None = None,
    extra_request: dict | None = None,
) -> tuple[str, dict, RunRecord]:
    """存档里的 request 记录实际使用的区间和初始资金，默认值之后改了，重算也不受影响。"""
    engine, r = run_engine(s, cfg, source, use_fund_plan=use_fund_plan)
    result = build(s, cfg, engine, r)
    record = record_of(
        s, cfg, repo, result, kind=kind, parent_id=parent_id, extra_request=extra_request
    )
    if store is not None:
        store.save(record)
    return record.run_id, result, record


def run_backtest(
    req: BacktestRequest,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    raw: dict | None = None,
) -> tuple[str, dict, RunRecord]:
    return execute(prepare(req, cfg, repo, raw), cfg, repo, store)
