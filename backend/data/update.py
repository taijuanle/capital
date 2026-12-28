"""增量更新：只下载本地缺少的交易日，原始文件只增不改，然后从全部原始文件重建清洗数据。

数据页面的更新会带上交易日历，连中间缺少的交易日一起补；命令行只补最后一天之后的。

用法：uv run python -m backend.data.update --symbols 600519.SH NVDA
      uv run python -m backend.data.update            （全部股票和基准）
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from backend.config import AppConfig, StockConfig, get_config
from backend.data.clean import CleanResult, build_cn, build_us, raw_bar_dates, validate_bars
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.data.sources.baostock_source import BaostockSource
from backend.data.sources.yfinance_source import YfinanceSource

SOURCES = {"baostock": BaostockSource, "yfinance": YfinanceSource}


def primary_source(stock: StockConfig, cfg: AppConfig):
    name = cfg.universe.sources[stock.market].primary
    if name == "baostock":
        return BaostockSource(is_index=lambda s: stock.is_index)
    return SOURCES[name]()


def last_complete_day(market: str, now: datetime) -> date:
    """已收盘且数据源已更新的最后一个自然日（北京时间）。"""
    if market == "CN":
        return now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    # 美东 16:00 收盘约为北京时间次日 04:00–05:00，留出余量
    return now.date() - timedelta(days=1 if now.hour >= 8 else 2)


def _range_tag(start: date, end: date) -> str:
    return f"{start:%Y%m%d}-{end:%Y%m%d}"


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def rebuild(stock: StockConfig, source: str, raw: RawStore) -> CleanResult:
    files = raw.list_files(source, stock.symbol, "bars")
    if not files:
        raise FileNotFoundError(f"{stock.symbol} 没有原始数据")
    chunks = []
    for d, bars_path in files:
        suffix = bars_path.stem.split("_bars", 1)[1]
        sibling = "dividends" if source == "baostock" else "splits"
        other = bars_path.with_name(f"{stock.symbol}_{sibling}{suffix}.csv")
        chunks.append((d, _read(bars_path), _read(other) if other.exists() else None))
    if stock.market == "CN":
        return build_cn(stock.symbol, chunks)
    return build_us(stock.symbol, chunks)


def missing_ranges(sessions: list[date], have: list[date]) -> list[tuple[date, date]]:
    """本地已有区间内缺少的交易日，连续的合并成一段。"""
    have_set = set(have)
    out: list[tuple[date, date]] = []
    prev_missing = False
    for d in sessions:
        if d in have_set:
            prev_missing = False
            continue
        if prev_missing:
            out[-1] = (out[-1][0], d)
        else:
            out.append((d, d))
        prev_missing = True
    return out


def update_symbol(
    stock: StockConfig,
    cfg: AppConfig,
    raw: RawStore,
    repo: Repository,
    now: datetime,
    source=None,
    sessions: Callable[[date, date], list[date]] | None = None,
) -> dict:
    """下载最后一天之后的新数据；给了交易日历时，也补下载中间缺少的交易日。"""
    source_name = cfg.universe.sources[stock.market].primary
    source = source or primary_source(stock, cfg)
    end = last_complete_day(stock.market, now)
    ranges: list[tuple[date, date]] = []
    have: set[str] = set()
    if repo.has(stock.symbol, stock.market):
        data = repo.load(stock.symbol, stock.market)
        have = {d.isoformat() for d in data.dates}
        if sessions is not None:
            ranges += missing_ranges(sessions(data.first_date, data.last_date), data.dates)
        start = data.last_date + timedelta(days=1)
    else:
        start = cfg.universe.history_start
    if start <= end:
        ranges.append((start, end))
    if not ranges:
        return {"symbol": stock.symbol, "status": "UP_TO_DATE", "new_rows": 0}

    today = now.date()
    new_rows = 0
    for a, b in ranges:
        try:
            bundle = source.fetch(stock.symbol, a, b)
        except Exception as e:
            raise RuntimeError(f"{source_name} 下载失败，本地已有数据不变：{e}") from e
        # 区间内没有交易日时，yfinance 会返回区间之前的最后一根；原样保存，重建时按最早下载去重
        dates = raw_bar_dates(bundle.tables["bars"])
        fresh = int(((dates >= a.isoformat()) & (dates <= b.isoformat()) & ~dates.isin(have)).sum())
        if fresh == 0:
            continue
        new_rows += fresh
        tag = _range_tag(a, b)
        for kind, df in bundle.tables.items():
            raw.save(df, source_name, today, stock.symbol, f"{kind}@{tag}")
    if new_rows == 0:
        return {"symbol": stock.symbol, "status": "NO_NEW_DATA", "new_rows": 0}

    result = rebuild(stock, source_name, raw)
    result.issues = validate_bars(result.bars)
    repo.write(stock.symbol, stock.market, result)
    return {
        "symbol": stock.symbol,
        "status": "UPDATED",
        "new_rows": new_rows,
        "first": result.bars["date"].min(),
        "last": result.bars["date"].max(),
        "issues": len(result.issues),
    }


def update(symbols: list[str] | None = None, now: datetime | None = None) -> list[dict]:
    cfg = get_config()
    raw, repo = RawStore(), Repository()
    now = now or datetime.now()
    targets = cfg.universe.all_symbols()
    if symbols:
        targets = [cfg.universe.get(s) for s in symbols]
    out = []
    for stock in targets:
        try:
            out.append(update_symbol(stock, cfg, raw, repo, now))
        except Exception as e:  # 单只失败不影响其他股票
            out.append({"symbol": stock.symbol, "status": "FAILED", "error": str(e)})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="增量更新本地行情数据")
    parser.add_argument("--symbols", nargs="*", help="不填表示全部股票和基准")
    args = parser.parse_args()
    for r in update(args.symbols):
        print(r)


if __name__ == "__main__":
    main()
