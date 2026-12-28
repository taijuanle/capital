"""数据管理：检查本地数据、后台增量更新（US6）。

更新任务在后台线程里逐只股票运行：先增量下载主数据源，再下载校验源并检查。
任务进度只放在内存里，服务重启后不再保留。

用法：uv run python -m backend.api.data_service            （检查全部股票，不下载主数据）
      uv run python -m backend.api.data_service --no-verify （不下载校验源）
"""

from __future__ import annotations

import argparse
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial

import pandas as pd

from backend.config import AppConfig, StockConfig, get_config
from backend.data.checks import run_checks, status_of
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.data.sources.akshare_source import AkshareSinaSource, AkshareSinaUSSource
from backend.data.sources.yfinance_source import YfinanceSource
from backend.data.update import fundamentals_text, update_fundamentals, update_symbol
from backend.market.calendar import sessions_in_range
from backend.storage.checks import CheckStore

VERIFY_KIND = "bars"


def verify_source(stock: StockConfig):
    if stock.market == "CN":
        return AkshareSinaSource(is_index=lambda s: stock.is_index)
    return AkshareSinaUSSource()


def fetch_verify(
    stock: StockConfig, raw: RawStore, first: date, last: date, today: date
) -> tuple[pd.DataFrame, str]:
    """校验源的日线。同一天已下载过就直接读，原始文件只增不改。"""
    src = verify_source(stock)
    for name in (src.name, *src.fallbacks):
        if raw.exists(name, today, stock.symbol, VERIFY_KIND):
            return raw.read(name, today, stock.symbol, VERIFY_KIND), name
    bundle = src.fetch(stock.symbol, first, last)
    df = bundle.tables["bars"]
    raw.save(df, bundle.source, today, stock.symbol, VERIFY_KIND)
    return df, bundle.source


VALUATION_REF_SOURCE, VALUATION_REF_KIND = "yfinance", "info"


def fetch_valuation_ref(stock: StockConfig, raw: RawStore, today: date, source=None) -> dict:
    """核对美股估值用的 Yahoo 公司信息。同一天已下载过就直接读，原样保存。"""
    have = raw.list_json(VALUATION_REF_SOURCE, stock.symbol, VALUATION_REF_KIND)
    if have and have[-1][0] == today:
        return json.loads(have[-1][1].read_bytes())
    info = (source or YfinanceSource()).info(stock.symbol)
    data = json.dumps(info, ensure_ascii=False, default=str).encode("utf-8")
    raw.save_bytes(data, VALUATION_REF_SOURCE, today, stock.symbol, VALUATION_REF_KIND)
    return info


def check_symbol(
    stock: StockConfig,
    cfg: AppConfig,
    repo: Repository,
    raw: RawStore,
    store: CheckStore,
    now: datetime,
    verify: bool = True,
) -> list[dict]:
    if not repo.has(stock.symbol, stock.market):
        return []
    data = repo.load(stock.symbol, stock.market)
    bars = data.view_at(data.last_date).bars()
    sessions = sessions_in_range(
        cfg.markets[stock.market].calendar, data.first_date, data.last_date
    )
    vdf, vname, note = None, None, None
    if verify:
        try:
            vdf, vname = fetch_verify(stock, raw, data.first_date, data.last_date, now.date())
        except Exception as e:  # 校验源失败只记下来，不影响主数据
            vname = verify_source(stock).name
            note = f"校验源下载失败：{e}"
    valuation, ref = None, None
    if stock.cik and data.has_valuation():
        valuation = repo.read_table("valuation", stock.market, stock.symbol)
        if verify:
            try:
                ref = fetch_valuation_ref(stock, raw, now.date())
            except Exception as e:  # 核对源失败只记一条说明，不影响估值
                text = f"市盈率核对源下载失败：{e}"
                note = f"{note}；{text}" if note else text
    checks = run_checks(
        stock.symbol,
        stock.board,
        bars,
        sessions,
        vdf,
        vname or "",
        limit_rules=cfg.markets[stock.market].limit_pct,
        valuation=valuation,
        valuation_ref=ref,
        valuation_source=VALUATION_REF_SOURCE,
    )
    results = [r.to_dict() for r in checks]
    store.replace(stock.symbol, results, now, vname, note)
    return results


@dataclass
class Job:
    job_id: str
    symbols: list[str]
    status: str = "RUNNING"  # RUNNING / DONE
    done: int = 0
    messages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "done": self.done,
            "total": len(self.symbols),
            "messages": list(self.messages),
        }


_JOBS: dict[str, Job] = {}
_RUNNING = threading.Lock()

UPDATE_TEXT = {"UP_TO_DATE": "已是最新", "NO_NEW_DATA": "数据源暂无新数据"}


def _summary(results: list[dict]) -> str:
    status = status_of(results)
    if status == "OK":
        return "检查正常"
    errors = sum(r["severity"] == "ERROR" for r in results)
    open_warns = sum(r["severity"] == "WARN" and not r.get("explanation") for r in results)
    if status == "UNAVAILABLE":
        return f"有 {errors} 处错误，暂不可用"
    return f"有 {open_warns} 处需核对"


def _run(job: Job, cfg: AppConfig, repo: Repository, raw: RawStore, store: CheckStore) -> None:
    try:
        for symbol in job.symbols:
            stock = cfg.universe.get(symbol)
            now = datetime.now()
            calendar = cfg.markets[stock.market].calendar
            try:
                u = update_symbol(
                    stock,
                    cfg,
                    raw,
                    repo,
                    now,
                    sessions=partial(sessions_in_range, calendar),
                )
                if u["status"] == "UPDATED":
                    head = f"新增 {u['new_rows']} 天"
                else:
                    head = UPDATE_TEXT[u["status"]]
            except Exception as e:  # 单只失败不影响其他股票
                head = f"更新失败：{e}"
            try:
                fundamentals = fundamentals_text(update_fundamentals(stock, cfg, raw, repo, now))
            except Exception as e:  # 财报失败只影响估值
                fundamentals = str(e)
            if fundamentals:
                head = f"{head}，{fundamentals}"
            try:
                tail = _summary(check_symbol(stock, cfg, repo, raw, store, now))
            except Exception as e:
                tail = f"检查失败：{e}"
            job.messages.append(f"{stock.name}（{symbol}）：{head}，{tail}")
            job.done += 1
    finally:
        job.status = "DONE"
        _RUNNING.release()


def start_update(
    symbols: list[str] | None,
    cfg: AppConfig,
    repo: Repository,
    raw: RawStore,
    store: CheckStore,
    background: bool = True,
) -> Job | None:
    """同一时间只允许一个更新任务；已有任务在跑时返回 None。"""
    if not _RUNNING.acquire(blocking=False):
        return None
    targets = symbols or [s.symbol for s in cfg.universe.all_symbols()]
    job = Job(uuid.uuid4().hex[:12], targets)
    _JOBS[job.job_id] = job
    if background:
        threading.Thread(target=_run, args=(job, cfg, repo, raw, store), daemon=True).start()
    else:
        _run(job, cfg, repo, raw, store)
    return job


def get_job(job_id: str) -> Job | None:
    return _JOBS.get(job_id)


def main() -> None:
    from backend.data.paths import DB_PATH
    from backend.storage.db import Database

    parser = argparse.ArgumentParser(description="检查本地行情数据")
    parser.add_argument("--symbols", nargs="*")
    parser.add_argument("--no-verify", action="store_true", help="不下载校验源")
    args = parser.parse_args()
    cfg = get_config()
    repo, raw, store = Repository(), RawStore(), CheckStore(Database(DB_PATH))
    targets = cfg.universe.all_symbols()
    if args.symbols:
        targets = [cfg.universe.get(s) for s in args.symbols]
    for stock in targets:
        results = check_symbol(stock, cfg, repo, raw, store, datetime.now(), not args.no_verify)
        print(f"{stock.symbol}: {_summary(results)}")
        for r in results:
            if r["severity"] != "INFO" and not r["explanation"]:
                print("   ", r["check"], r["date"], r["severity"], r["detail"])


if __name__ == "__main__":
    main()
