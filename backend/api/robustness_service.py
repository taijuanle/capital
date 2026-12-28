"""参数稳健性任务（spec.md US1，research.md R7）。

每个参数组合跑三次引擎：整个区间、前半段、后半段；前后两段各自独立回测。
任务在后台线程里运行，同一时间只跑一个；进度只放在内存里。
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import date

from backend.analysis.compare import BIAS_WARNING
from backend.analysis.robustness import (
    BEST_WARNING,
    Axis,
    AxisError,
    TooManyCombos,
    combos,
    expand_axes,
    halves,
    neighbors,
    run_stats,
    summarize,
    yearly,
)
from backend.api.backtest_service import (
    BacktestRequest,
    Setup,
    prepare,
    record_of,
    resolve_for,
    run_engine,
)
from backend.api.errors import ApiError
from backend.config import AppConfig
from backend.data.repository import Repository
from backend.storage.runs import RunStore

MIN_HALF_DAYS = 20


@dataclass(frozen=True)
class GridPlan:
    setup: Setup
    axes: list[Axis]
    current: dict
    cells: list[dict]
    days: list[date]

    @property
    def split(self) -> date | None:
        return self.days[len(self.days) // 2] if len(self.days) >= 2 * MIN_HALF_DAYS else None


def plan_grid(
    req: BacktestRequest, axes_in: list[dict], cfg: AppConfig, repo: Repository
) -> GridPlan:
    """校验请求、展开网格；出错时抛 ApiError，不跑引擎。"""
    s = prepare(req, cfg, repo)
    specs = s.raw.get("params") or {}
    values = {k: req.params.get(k, p.get("default")) for k, p in specs.items()}
    try:
        axes = expand_axes(axes_in, specs, values)
    except TooManyCombos as e:
        raise ApiError(
            400, "TOO_MANY_COMBINATIONS", str(e), {"count": e.count, "limit": e.limit}
        ) from e
    except AxisError as e:
        raise ApiError(400, "BAD_AXIS", str(e)) from e
    current = {a.param: _same_type(a, values[a.param]) for a in axes}
    days = [d for d in s.data.dates if s.req.start <= d <= s.req.end]
    return GridPlan(s, axes, current, combos(axes), days)


def _same_type(axis: Axis, v):
    return int(round(v)) if axis.type == "int" else float(v)


def _run(s: Setup, cfg: AppConfig) -> dict:
    _, r = run_engine(s, cfg)
    return run_stats(r.snapshots, r.fills, r.blocked, r.orders, r.actions, s.req.initial_cash)


def _half(stats: dict) -> dict:
    return {k: stats[k] for k in ("total_return", "vs_buy_hold", "fills")}


def run_grid(
    plan: GridPlan,
    cfg: AppConfig,
    repo: Repository,
    store: RunStore | None,
    progress=None,
) -> dict:
    s, split = plan.setup, plan.split
    rows, skipped, current_snaps = [], [], None
    for i, cell in enumerate(plan.cells, start=1):
        params = dict(s.req.params) | cell
        try:
            definition = resolve_for(s.raw, params, s.stock)
        except ApiError as e:
            skipped.append({"params": cell, "reason": e.message})
        else:
            sv = replace(s.with_definition(s.raw, definition), req=replace(s.req, params=params))
            is_current = cell == plan.current
            _, r = run_engine(sv, cfg)
            stats = run_stats(
                r.snapshots, r.fills, r.blocked, r.orders, r.actions, s.req.initial_cash
            )
            if is_current:
                current_snaps = r.snapshots
            row = {"params": cell, "is_current": is_current} | stats
            if split is not None:
                first_end = plan.days[len(plan.days) // 2 - 1]
                row["first_half"] = _half(_run(_period(sv, s.req.start, first_end), cfg))
                row["second_half"] = _half(_run(_period(sv, split, s.req.end), cfg))
            rows.append(row)
        if progress is not None:
            progress(i)

    out = {
        "axes": [a.to_dict() for a in plan.axes],
        "current": plan.current,
        "rows": rows,
        "skipped": skipped,
        "summary": summarize(rows),
        "neighbors": neighbors(rows, plan.axes, plan.current),
        "halves": (
            halves(rows, split)
            if split is not None
            else {
                "first_best": None,
                "note": f"区间不到 {2 * MIN_HALF_DAYS} 个交易日，不做前后两段检验",
            }
        ),
        "yearly": yearly(current_snaps or [], s.req.initial_cash),
        "bias_warning": BEST_WARNING,
        "pool_warning": BIAS_WARNING,
    }
    record = record_of(
        s,
        cfg,
        repo,
        out,
        kind="ROBUSTNESS",
        extra_request={"axes": out["axes"], "current": plan.current},
    )
    if store is not None:
        store.save(record)
    out["run_id"] = record.run_id
    return out


def _period(s: Setup, start: date, end: date) -> Setup:
    return replace(s, req=replace(s.req, start=start, end=end))


@dataclass
class Job:
    job_id: str
    total: int
    status: str = "RUNNING"  # RUNNING / DONE / FAILED
    done: int = 0
    run_id: str | None = None
    message: str | None = None

    def to_dict(self) -> dict:
        out = {"job_id": self.job_id, "status": self.status, "done": self.done, "total": self.total}
        if self.run_id:
            out["run_id"] = self.run_id
        if self.message:
            out["message"] = self.message
        return out


_JOBS: dict[str, Job] = {}
RUNNING = threading.Lock()


def _work(job: Job, plan: GridPlan, cfg: AppConfig, repo: Repository, store: RunStore) -> None:
    try:
        out = run_grid(plan, cfg, repo, store, lambda n: setattr(job, "done", n))
        job.run_id = out["run_id"]
        job.status = "DONE"
    except Exception as e:  # 后台线程的错误只能通过任务状态告诉页面
        job.status = "FAILED"
        job.message = str(getattr(e, "message", e))
    finally:
        RUNNING.release()


def start_grid(
    plan: GridPlan, cfg: AppConfig, repo: Repository, store: RunStore, background: bool = True
) -> Job:
    if not RUNNING.acquire(blocking=False):
        raise ApiError(409, "BUSY", "已有一个参数网格在运行，请等它结束")
    job = Job(uuid.uuid4().hex[:12], len(plan.cells))
    _JOBS[job.job_id] = job
    if background:
        threading.Thread(target=_work, args=(job, plan, cfg, repo, store), daemon=True).start()
    else:
        _work(job, plan, cfg, repo, store)
    return job


def get_job(job_id: str) -> Job | None:
    return _JOBS.get(job_id)
