"""对比任务：每一行是一次完整回测，存为 COMPARE_ITEM；整个对比存一条 COMPARE 总记录。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

from backend.analysis.compare import (
    ALL_MARKET,
    BIAS_WARNING,
    DEFAULT_EXITS,
    EXIT_VARIANTS,
    MAX_STRATEGIES,
    compare_row,
    exit_variant_raw,
    resolve_symbols,
    stock_row,
    tier_label,
    tier_variant_raw,
    without_sells,
)
from backend.api.backtest_service import (
    BacktestRequest,
    Setup,
    execute,
    new_run_id,
    no_valuation_reason,
    prepare,
    record_of,
    resolve_for,
    run_engine,
)
from backend.api.errors import ApiError
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.storage.runs import RunStore
from backend.strategies.fixed_buys import FixedBuys, buy_schedule


def _save_parent(
    s: Setup,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    parent_id: str,
    out: dict,
    request: dict,
) -> None:
    if store is None:
        return
    rec = record_of(s, cfg, repo, out, kind="COMPARE", extra_request=request)
    store.save(replace(rec, run_id=parent_id))


def _item(
    s: Setup,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    parent_id: str,
    request: dict,
    source=None,
    use_fund_plan: bool = True,
) -> tuple[str, dict]:
    run_id, result, _ = execute(
        s,
        cfg,
        repo,
        store,
        source,
        use_fund_plan=use_fund_plan,
        kind="COMPARE_ITEM",
        parent_id=parent_id,
        extra_request=request,
    )
    return run_id, result


# 这些错误只影响一行：记进 skipped，其余照常对比
_ROW_ERRORS = {"MARKET_SCOPE", "NO_VALUATION", "NO_DATA", "NO_DATA_IN_RANGE"}
# 一只股票对多个策略时，只有“这个策略不适用于这只股票”的错误跳过这一行
_STRATEGY_ROW_ERRORS = {"MARKET_SCOPE", "NO_VALUATION"}


def compare_strategies(
    symbol: str,
    strategy_ids: list[str],
    start: date | None,
    end: date | None,
    initial_cash: Decimal | None,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
) -> dict:
    """一只股票对多个策略，每个策略按自己的默认参数。"""
    ids = list(dict.fromkeys(strategy_ids))
    if not ids or len(ids) > MAX_STRATEGIES:
        raise ApiError(400, "BAD_REQUEST", f"策略要选 1 到 {MAX_STRATEGIES} 个")
    parent_id = new_run_id()
    rows, skipped, setups = [], [], []
    for sid in ids:
        try:
            s = prepare(BacktestRequest(symbol, sid, start, end, {}, initial_cash), cfg, repo)
        except ApiError as e:
            if e.code not in _STRATEGY_ROW_ERRORS:
                raise
            skipped.append(e.message)
            continue
        setups.append(s)
        run_id, result = _item(s, cfg, repo, store, parent_id, {"compare": "strategies"})
        rows.append(compare_row(run_id, s.definition.name, result, {"strategy_id": sid}))
    if not setups:
        raise ApiError(400, "MARKET_SCOPE", "所选策略都不适用于这只股票：" + "；".join(skipped))
    out = {
        "parent_run_id": parent_id,
        "rows": rows,
        "bias_warning": BIAS_WARNING,
        "skipped": skipped,
    }
    _save_parent(
        setups[0], cfg, repo, store, parent_id, out, {"compare": "strategies", "strategy_ids": ids}
    )
    return out


def compare_stocks(
    symbols: list[str] | str,
    strategy_id: str,
    start: date | None,
    end: date | None,
    params: dict | None,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
) -> dict:
    """一个策略对多只股票；初始资金按各自市场的默认值。"""
    if isinstance(symbols, str) and symbols not in ALL_MARKET:
        raise ApiError(400, "BAD_REQUEST", "symbols 要么是代码列表，要么是 ALL_CN、ALL_US")
    try:
        stocks = resolve_symbols(symbols, cfg.universe)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_SYMBOL", f"股票池中没有 {e.args[0]}") from e
    if not stocks:
        raise ApiError(400, "BAD_REQUEST", "没有选股票")

    parent_id = new_run_id()
    rows, skipped, setups = [], [], []
    for stock in stocks:
        req = BacktestRequest(stock.symbol, strategy_id, start, end, params or {}, None)
        try:
            s = prepare(req, cfg, repo)
        except ApiError as e:
            if e.code not in _ROW_ERRORS:
                raise
            skipped.append(f"{stock.name}（{stock.symbol}）：{e.message}")
            continue
        setups.append(s)
        run_id, result = _item(s, cfg, repo, store, parent_id, {"compare": "stocks"})
        rows.append(stock_row(run_id, stock, result, s.req.start, s.data.first_date))
    if not setups:
        raise ApiError(400, "NO_ROWS", "所选股票都不能运行这个策略：" + "；".join(skipped))
    out = {
        "parent_run_id": parent_id,
        "rows": rows,
        "bias_warning": BIAS_WARNING,
        "skipped": skipped,
    }
    if store is not None:
        rec = record_of(setups[0], cfg, repo, out, kind="COMPARE")
        versions = dict(rec.data_version)
        for s in setups[1:]:
            versions[s.req.symbol] = repo.data_version(s.req.symbol, s.stock.market)
            if s.benchmark is not None:
                versions[s.benchmark_symbol] = repo.data_version(
                    s.benchmark_symbol, s.benchmark_market
                )
        request = {
            "compare": "stocks",
            "symbols": symbols,
            "strategy_id": strategy_id,
            "start": setups[0].req.start.isoformat(),
            "end": end.isoformat() if end else None,
            "params": params or {},
        }
        store.save(
            replace(rec, run_id=parent_id, symbol=None, request=request, data_version=versions)
        )
    return out


def compare_exits(
    req: BacktestRequest,
    variants: list[str] | None,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
) -> dict:
    """买入规则固定，只换卖出规则。先跑一遍不卖出的版本，把它的买单照抄给每种卖出规则。"""
    s = prepare(req, cfg, repo)
    ids = list(variants or DEFAULT_EXITS)
    unknown = [v for v in ids if v not in EXIT_VARIANTS]
    if unknown:
        raise ApiError(400, "BAD_REQUEST", f"没有这些卖出规则：{'、'.join(unknown)}")

    hold_raw = without_sells(s.raw)
    _, base = run_engine(
        s.with_definition(hold_raw, resolve_for(hold_raw, req.params, s.stock)), cfg
    )
    if not base.snapshots:
        raise ApiError(400, "NO_DATA_IN_RANGE", "所选区间内没有行情数据")
    at_start, by_day = buy_schedule(base.orders, base.snapshots[0].date)

    parent_id = new_run_id()
    rows, skipped = [], []
    for vid in ids:
        v = EXIT_VARIANTS[vid]
        if v.needs_valuation and not s.data.has_valuation():
            skipped.append(f"{v.label}：{no_valuation_reason(s.stock)}")
            continue
        if vid == "own" and not s.definition.sells:
            skipped.append(f"{v.label}：这个策略没有卖出规则，和“一直不卖”相同")
            continue
        raw = exit_variant_raw(s.raw, v)
        sv = s.with_definition(raw, resolve_for(raw, req.params, s.stock))
        run_id, result = _item(
            sv,
            cfg,
            repo,
            store,
            parent_id,
            {"compare": "exits", "variant": vid},
            FixedBuys(sv.definition, at_start, by_day),
            use_fund_plan=False,
        )
        rows.append(compare_row(run_id, v.label, result, {"variant": vid}))
    n = len(at_start) + sum(len(x) for x in by_day.values())
    out = {
        "parent_run_id": parent_id,
        "rows": rows,
        "bias_warning": BIAS_WARNING,
        "skipped": skipped,
        "fixed_buys": n,
        "note": (
            f"每种卖出规则都照抄同样的 {n} 笔买入（按这个策略一直不卖时会买的日期和股数），"
            "差别只来自卖出。某种规则提前卖空后，要等下一笔照抄的买入才会再持有。"
        ),
    }
    _save_parent(s, cfg, repo, store, parent_id, out, {"compare": "exits", "variants": ids})
    return out


def compare_tiers(
    req: BacktestRequest,
    tiers: list[int],
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
) -> dict:
    """同一个策略，资金分成不同档数，每档等额，其他不变。"""
    s = prepare(req, cfg, repo)
    fp = s.definition.fund_plan
    if fp is None or s.definition.sizing.kind != "FUND_PLAN_TIER":
        raise ApiError(
            400,
            "NO_FUND_PLAN",
            f"“{s.definition.name}”不是按资金计划分档买入的策略，不能做分档对比；"
            "可以选“我的方法（组合）”或“低位分批建仓”",
        )
    if not tiers or any(n < 1 or n > 10 for n in tiers):
        raise ApiError(400, "BAD_REQUEST", "档数要在 1 到 10 之间")

    parent_id = new_run_id()
    rows = []
    for n in tiers:
        raw = tier_variant_raw(s.raw, n, fp.reserve_cash_pct)
        sv = s.with_definition(raw, resolve_for(raw, req.params, s.stock))
        run_id, result = _item(sv, cfg, repo, store, parent_id, {"compare": "tiers", "tiers": n})
        rows.append(compare_row(run_id, tier_label(n), result, {"tiers": n}))
    out = {"parent_run_id": parent_id, "rows": rows, "bias_warning": BIAS_WARNING}
    _save_parent(s, cfg, repo, store, parent_id, out, {"compare": "tiers", "tiers": tiers})
    return out


def request_of(body) -> BacktestRequest:
    return BacktestRequest(
        symbol=body.symbol,
        strategy_id=body.base_strategy_id,
        start=body.start,
        end=body.end,
        params=body.params,
        initial_cash=body.initial_cash,
        fees=body.fees,
    )
