"""历史重放（产品方案第 9 节，contracts/rest-api.md“历史重放”）。

和回测用同一个引擎，只是决策来源换成手动下单，每次只推进用户要求的天数。
会话只保存起点和用户操作的先后顺序；服务重启后按顺序重放一遍即可还原。

任何返回内容都只含 today 及以前的数据；盲测时不返回股票代码、名称和真实日期，
日期改成“第 N 天”（起点为第 1 天）。
"""

from __future__ import annotations

import random
import secrets
import threading
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

import pandas as pd

from backend.analysis.compare import compare_row
from backend.analysis.reference import LOOKBACK, reference
from backend.api import strategy_source
from backend.api.backtest_service import (
    BacktestRequest,
    build,
    check_valuation,
    engine_settings,
    execute,
    prepare,
    record_of,
    resolve_for,
    rules_for,
    stock_of,
)
from backend.api.errors import ApiError
from backend.config import AppConfig, StockConfig
from backend.data.repository import Repository, SymbolData
from backend.engine.constants import OrderType, QuantityKind, Side
from backend.engine.engine import Engine
from backend.engine.objects import OrderIntent, QuantitySpec
from backend.storage.replays import ACTIVE, FINISHED, ReplaySession, ReplayStore
from backend.storage.runs import RunStore
from backend.storage.serialize import blocked_rows, fill_rows, money, order_rows, price
from backend.strategies.manual import ManualSource

HISTORY_BARS = 250  # 起点之前给看的日线根数
RANDOM_MARGIN = 250  # 随机起点前后至少各留这么多交易日
MAX_DAYS = 250  # 一次最多推进的天数
DEFAULT_COMPARE = "tpl.my_method"
BUY_HOLD = "builtin.buy_hold"


@dataclass
class Live:
    session: ReplaySession
    engine: Engine
    manual: ManualSource
    data: SymbolData
    stock: StockConfig
    start_index: int


_LIVE: dict[str, Live] = {}
_LOCK = threading.RLock()


# ---- 日期与盲测 ----


def _hidden(live: Live) -> bool:
    return live.session.blind and live.session.status == ACTIVE


def _t(live: Live, d: date) -> int:
    return live.data.index_of(d) - live.start_index + 1


def _day(live: Live, d: date) -> dict:
    return {"t": _t(live, d), "date": None if _hidden(live) else d.isoformat()}


def _mask(live: Live, rows: list[dict], keys: dict[str, str]) -> list[dict]:
    """把行里的日期字段换成第几天；盲测时去掉真实日期。keys：日期字段 → 第几天字段。"""
    for row in rows:
        for k, tk in keys.items():
            if row.get(k):
                d = date.fromisoformat(row[k])
                row[tk] = _t(live, d)
                if _hidden(live):
                    row[k] = None
    return rows


# ---- 会话 ----


def _engine(cfg: AppConfig, s: ReplaySession, stock: StockConfig, data: SymbolData):
    manual = ManualSource()
    settings = engine_settings(stock, s.initial_cash, s.start_date, s.end_date)
    engine = Engine(settings, data, rules_for(cfg, stock.market), cfg.fees, manual)
    return engine, manual


def _intent(d: dict) -> OrderIntent:
    q = d["quantity"]
    return OrderIntent(
        side=Side(d["side"]),
        order_type=OrderType(d["order_type"]),
        quantity=QuantitySpec(QuantityKind(q["kind"]), Decimal(str(q["value"]))),
        limit_price=Decimal(str(d["limit_price"])) if d.get("limit_price") else None,
        valid_days=int(d.get("valid_days") or 1),
        reason=d.get("reason") or "",
    )


def _apply(live: Live, ev: dict):
    if ev["type"] == "ORDER":
        live.manual.add(_intent(ev["intent"]))
        return live.engine.collect()[0]
    return live.engine.cancel(ev["order_id"])


def _build(cfg: AppConfig, repo: Repository, s: ReplaySession) -> Live:
    """从起点推进到 s.current_date，途中按原顺序重放用户的下单和撤单。"""
    stock = stock_of(cfg, repo, s.symbol)
    data = repo.load(s.symbol, stock.market)
    engine, manual = _engine(cfg, s, stock, data)
    live = Live(s, engine, manual, data, stock, data.index_of(s.start_date))
    by_day: dict[str, list[dict]] = {}
    for ev in s.events:
        by_day.setdefault(ev["date"], []).append(ev)
    while engine.step():
        for ev in by_day.get(engine.today.isoformat(), []):
            _apply(live, ev)
        if engine.today >= s.current_date:
            break
    return live


def _live(cfg: AppConfig, repo: Repository, store: ReplayStore, session_id: str) -> Live:
    live = _LIVE.get(session_id)
    if live is None:
        s = store.get(session_id)
        if s is None:
            raise ApiError(404, "UNKNOWN_REPLAY", f"没有重放会话 {session_id}")
        live = _LIVE[session_id] = _build(cfg, repo, s)
    return live


def _active(live: Live) -> None:
    if live.session.status != ACTIVE:
        raise ApiError(409, "REPLAY_FINISHED", "这次重放已经结束")


# ---- 返回内容 ----


def _bars(live: Live, lo: int, hi: int) -> list[dict]:
    """数据中第 lo 到 hi（含）根日线，用真实价（不复权）。"""
    view = live.data.view_at(live.engine.today)
    rows = view.bars().iloc[lo : hi + 1]
    out = []
    for r in rows.itertuples(index=False):
        out.append(
            {
                **_day(live, r.date),
                "open": price(Decimal(str(r.open))),
                "high": price(Decimal(str(r.high))),
                "low": price(Decimal(str(r.low))),
                "close": price(Decimal(str(r.close))),
                "volume": None if pd.isna(r.volume) else int(r.volume),
                "trade_status": r.trade_status,
            }
        )
    return out


def _account(live: Live) -> dict:
    e, s = live.engine, live.session
    snap = e.snapshots[-1]
    acct = e.account.snapshot(e.today, snap.close)
    pnl = acct.equity - s.initial_cash
    bh = snap.buy_hold_equity
    can_buy, est_price = e.affordable(snap.close)
    return {
        # 假设下一个交易日按今天收盘价开盘：加滑点和手续费后现金最多能买的股数
        "max_buy_quantity": can_buy,
        "max_buy_price": price(est_price),
        "cash": money(acct.cash),
        "quantity": acct.quantity,
        "sellable": acct.sellable,
        "avg_cost": price(acct.avg_cost.quantize(Decimal("0.0001"))) if acct.avg_cost else None,
        "close": price(snap.close),
        "market_value": money(acct.market_value),
        "equity": money(acct.equity),
        "position_pct": round(float(acct.position_pct), 6),
        "initial_cash": money(s.initial_cash),
        "pnl": money(pnl),
        "pnl_pct": round(float(pnl / s.initial_cash), 6),
        "buy_hold_equity": money(bh),
        "buy_hold_pct": round(float(bh / s.initial_cash - 1), 6) if bh is not None else None,
    }


def _journal(live: Live) -> list[dict]:
    rows = [dict(j) for j in live.session.journal]
    return _mask(live, rows, {"date": "t"})


def state(live: Live, *, bars: bool = True) -> dict:
    s, e = live.session, live.engine
    hidden = _hidden(live)
    out = {
        "session_id": s.session_id,
        "status": s.status,
        "blind": s.blind,
        "symbol": None if hidden else s.symbol,
        "name": None if hidden else live.stock.name,
        "market": live.stock.market,
        "currency": "元" if live.stock.market == "CN" else "美元",
        "lot_size": e.rules.lot_size,
        "start": _day(live, s.start_date),
        "today": _day(live, e.today),
        "at_end": e.finished,
        "seed": s.seed,
        "compare_strategy_id": s.compare_strategy_id,
        "run_id": s.run_id,
        "account": _account(live),
        "orders": _mask(live, order_rows(e.orders), {"created_on": "created_t"}),
        "fills": _mask(live, fill_rows(e.fills), {"date": "t"}),
        "blocked": _mask(live, blocked_rows(e.blocked), {"date": "t"}),
        "journal": _journal(live),
    }
    for o in out["orders"]:
        o.pop("active_from", None)
    if bars:
        today = live.data.index_of(e.today)
        out["bars"] = _bars(live, max(0, live.start_index - HISTORY_BARS), today)
    return out


# ---- 接口动作 ----


def create(
    cfg: AppConfig,
    repo: Repository,
    store: ReplayStore,
    *,
    symbol: str | None,
    start: date | None,
    random_start: bool,
    blind: bool,
    compare_strategy_id: str | None,
    initial_cash: Decimal | None,
    seed: int | None = None,
) -> dict:
    rng = None
    if random_start:
        seed = seed if seed is not None else secrets.randbelow(2**31)
        rng = random.Random(seed)
    else:
        seed = None
    if symbol is None:
        if rng is None:
            raise ApiError(400, "BAD_REQUEST", "请选择股票，或者勾选随机抽取")
        pool = [x.symbol for x in cfg.universe.stocks if repo.has(x.symbol, x.market)]
        if not pool:
            raise ApiError(404, "NO_DATA", "本地还没有任何股票的数据，请先更新数据")
        symbol = rng.choice(pool)
    stock = stock_of(cfg, repo, symbol)
    data = repo.load(symbol, stock.market)
    dates = data.dates

    if rng is not None:
        lo, hi = RANDOM_MARGIN, len(dates) - RANDOM_MARGIN
        if lo >= hi:
            raise ApiError(400, "NO_DATA_IN_RANGE", f"{symbol} 的数据不够两年，不能随机抽起点")
        start_index = rng.randrange(lo, hi)
    else:
        if start is None:
            raise ApiError(400, "BAD_REQUEST", "请选择起始日，或者勾选随机抽取")
        start_index = next((i for i, d in enumerate(dates) if d >= start), len(dates))
        if start_index >= len(dates) - 1:
            raise ApiError(
                400,
                "NO_DATA_IN_RANGE",
                f"{symbol} 的数据到 {data.last_date} 为止，起始日之后没有可以推进的交易日",
            )

    compare_id = compare_strategy_id or DEFAULT_COMPARE
    try:
        raw = strategy_source.get_raw(compare_id)
    except KeyError as e:
        raise ApiError(404, "UNKNOWN_STRATEGY", f"没有策略 {compare_id}") from e
    check_valuation(resolve_for(raw, None, stock), stock, data)

    cash = initial_cash or cfg.defaults.initial_cash[stock.market]
    if cash <= 0:
        raise ApiError(400, "BAD_CASH", "初始资金必须大于 0")
    s = ReplaySession(
        session_id=datetime.now().strftime("P%Y%m%d-%H%M%S-") + secrets.token_hex(3),
        created_at=datetime.now(),
        symbol=symbol,
        start_date=dates[start_index],
        current_date=dates[start_index],
        end_date=data.last_date,
        blind=blind,
        compare_strategy_id=compare_id,
        initial_cash=Decimal(cash),
        seed=seed,
    )
    with _LOCK:
        live = _LIVE[s.session_id] = _build(cfg, repo, s)
        store.save(s)
        return state(live)


def get(cfg: AppConfig, repo: Repository, store: ReplayStore, session_id: str) -> dict:
    with _LOCK:
        return state(_live(cfg, repo, store, session_id))


def loss_reference(live: Live) -> dict:
    """今天的回撤用今天收盘价；统计只用今天以前的数据。"""
    e = live.engine
    i = live.data.index_of(e.today)
    now = live.data.view_at(e.today).close_adj
    high = float(now[max(0, len(now) - LOOKBACK) :].max())
    dd = 1 - float(now[-1]) / high if high > 0 else 0.0
    if i == 0:
        past_dates, past_close = [], []
    else:
        past = live.data.view_at(live.data.dates[i - 1])
        past_dates, past_close = past.dates, past.close_adj.tolist()
    ref = reference(past_dates, past_close, dd, e.today)
    ref["data_until"] = _day(live, ref["data_until"]) if ref["data_until"] else None
    for ep in ref["episodes"]:
        d = ep.pop("date")
        ep.update(_day(live, d))
    return ref


def _would_lose(live: Live, intent: OrderIntent) -> bool:
    e = live.engine
    cost = e.account.avg_cost()
    if intent.side != Side.SELL or e.account.quantity == 0 or cost is None:
        return False
    at = intent.limit_price if intent.order_type == OrderType.LIMIT else e.snapshots[-1].close
    return at is not None and at < cost


def place_order(
    cfg: AppConfig,
    repo: Repository,
    store: ReplayStore,
    session_id: str,
    intent_body: dict,
    confirm_loss: bool,
) -> dict:
    with _LOCK:
        live = _live(cfg, repo, store, session_id)
        _active(live)
        if intent_body["order_type"] not in ("MARKET_OPEN", "LIMIT"):
            raise ApiError(400, "BAD_REQUEST", "重放只支持开盘价单和限价单")
        intent = _intent(intent_body)
        if _would_lose(live, intent) and not confirm_loss:
            raise ApiError(
                409,
                "LOSS_SELL",
                "这笔卖出会亏损。先看看这只股票过去同等下跌之后怎样，确认后再卖",
                extra={"reference": loss_reference(live)},
            )
        ev = {"date": live.engine.today.isoformat(), "type": "ORDER", "intent": intent_body}
        order = _apply(live, ev)
        live.session.events.append(ev)
        store.save(live.session)
        row = _mask(live, order_rows([order]), {"created_on": "created_t"})[0]
        row.pop("active_from", None)
        return {"order": row, "state": state(live, bars=False)}


def cancel_order(
    cfg: AppConfig, repo: Repository, store: ReplayStore, session_id: str, order_id: str
) -> dict:
    with _LOCK:
        live = _live(cfg, repo, store, session_id)
        _active(live)
        ev = {"date": live.engine.today.isoformat(), "type": "CANCEL", "order_id": order_id}
        if not _apply(live, ev):
            raise ApiError(404, "ORDER_NOT_ACTIVE", f"订单 {order_id} 不存在或已经不能撤")
        live.session.events.append(ev)
        store.save(live.session)
        return state(live, bars=False)


def advance(
    cfg: AppConfig,
    repo: Repository,
    store: ReplayStore,
    runs: RunStore,
    session_id: str,
    mode: str,
    n: int | None,
) -> dict:
    with _LOCK:
        live = _live(cfg, repo, store, session_id)
        _active(live)
        e = live.engine
        if e.finished:
            raise ApiError(409, "AT_END", "已经推进到数据的最后一天，请点“结束”查看结果")
        before = live.data.index_of(e.today)
        n_fills, n_blocked = len(e.fills), len(e.blocked)
        if mode == "DAY":
            e.step()
        elif mode == "DAYS":
            for _ in range(max(1, min(n or 5, MAX_DAYS))):
                if not e.step():
                    break
        elif mode == "UNTIL_FILL":
            if not any(o.is_active() for o in e.orders):
                raise ApiError(400, "NO_OPEN_ORDERS", "没有挂单，不会有成交；先下单再推进")
            while e.step():
                if len(e.fills) > n_fills or not any(o.is_active() for o in e.orders):
                    break
        else:
            raise ApiError(400, "BAD_REQUEST", f"不认识的推进方式 {mode}")
        live.session.current_date = e.today
        store.save(live.session)
        out = {
            "bars": _bars(live, before + 1, live.data.index_of(e.today)),
            "fills": _mask(live, fill_rows(e.fills[n_fills:]), {"date": "t"}),
            "blocked": _mask(live, blocked_rows(e.blocked[n_blocked:]), {"date": "t"}),
            "state": state(live, bars=False),
        }
        if e.finished:
            out["finish"] = _finish(cfg, repo, store, runs, live)
            out["state"] = state(live, bars=False)
        return out


def journal(
    cfg: AppConfig, repo: Repository, store: ReplayStore, session_id: str, text: str
) -> list[dict]:
    text = text.strip()
    if not text:
        raise ApiError(400, "BAD_REQUEST", "日记内容不能为空")
    with _LOCK:
        live = _live(cfg, repo, store, session_id)
        live.session.journal.append({"date": live.engine.today.isoformat(), "text": text})
        store.save(live.session)
        return _journal(live)


def _finish(
    cfg: AppConfig, repo: Repository, store: ReplayStore, runs: RunStore, live: Live
) -> dict:
    s, e = live.session, live.engine
    req = BacktestRequest(s.symbol, BUY_HOLD, s.start_date, e.today, {}, s.initial_cash)
    base = prepare(req, cfg, repo)
    r = e.result()
    result = build(base, cfg, e, r)
    result["summary"]["notes"] = list(base.notes) + r.notes
    record = record_of(
        base,
        cfg,
        repo,
        result,
        kind="REPLAY",
        extra_request={"replay_session": s.session_id, "blind": s.blind, "events": s.events},
    )
    record = replace(record, strategy_id="manual", strategy_name="手动重放", strategy_snapshot=None)

    rows = [compare_row(record.run_id, "我的操作", result)]
    skipped = []
    for sid, label in ((BUY_HOLD, "同期买入持有"), (s.compare_strategy_id, None)):
        try:
            sub = prepare(replace(req, strategy_id=sid), cfg, repo)
        except ApiError as err:
            skipped.append(err.message)
            continue
        rid, res, _ = execute(
            sub,
            cfg,
            repo,
            runs,
            kind="COMPARE_ITEM",
            parent_id=record.run_id,
            extra_request={"compare": "replay"},
        )
        rows.append(compare_row(rid, label or f"同期策略：{sub.definition.name}", res))

    s.status = FINISHED
    s.run_id = record.run_id
    finish = {
        "run_id": record.run_id,
        "rows": rows,
        "skipped": skipped,
        "metrics": result["metrics"],
        "diagnostics": result["diagnostics"],
        "reveal": {
            "symbol": s.symbol,
            "name": live.stock.name,
            "start": s.start_date.isoformat(),
            "end": e.today.isoformat(),
        },
        "journal": [dict(j) for j in s.journal],
    }
    record.result["replay"] = finish
    runs.save(record)
    store.save(s)
    return finish


def finish(
    cfg: AppConfig, repo: Repository, store: ReplayStore, runs: RunStore, session_id: str
) -> dict:
    with _LOCK:
        live = _live(cfg, repo, store, session_id)
        if live.session.status == FINISHED:
            record = runs.get(live.session.run_id) if live.session.run_id else None
            if record is None:
                raise ApiError(404, "UNKNOWN_RUN", "这次重放的运行记录不见了")
            return record.result["replay"]
        return _finish(cfg, repo, store, runs, live)


def list_sessions(store: ReplayStore, limit: int = 20) -> list[dict]:
    out = []
    for s in store.list(limit):
        hidden = s.blind and s.status == ACTIVE
        out.append(
            {
                "session_id": s.session_id,
                "created_at": s.created_at.isoformat(timespec="seconds"),
                "status": s.status,
                "blind": s.blind,
                "symbol": None if hidden else s.symbol,
                "start": None if hidden else s.start_date.isoformat(),
                "today": None if hidden else s.current_date.isoformat(),
                "run_id": s.run_id,
            }
        )
    return out
