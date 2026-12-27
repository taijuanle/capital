"""增量更新（US6 T100）：已是最新时不动任何文件；删掉一天后只下载这一天。

用假的数据源代替 yfinance，格式与 YfinanceSource 一致，不联网。
"""

from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from backend.config import get_config
from backend.data.raw_store import RawStore
from backend.data.repository import Repository
from backend.data.sources.base import RawBundle, as_text
from backend.data.update import rebuild, update_symbol

DAYS = [date(2024, 1, d) for d in (2, 3, 4, 5, 8, 9, 10, 11, 12)]


class FakeYfinance:
    name = "yfinance"

    def __init__(self):
        self.calls: list[tuple[date, date]] = []

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle:
        self.calls.append((start, end))
        days = [d for d in DAYS if start <= d <= end]
        before = [d for d in DAYS if d < start]
        # 和 yfinance 一样：区间里没有交易日时也会带上区间之前的最后一根
        if before and len(days) < 2:
            days = before[-1:] + days
        px = [100.0 + DAYS.index(d) for d in days]
        bars = pd.DataFrame(
            {
                "Date": [f"{d.isoformat()} 00:00:00-05:00" for d in days],
                "Open": px,
                "High": [p + 1 for p in px],
                "Low": [p - 1 for p in px],
                "Close": px,
                "Adj Close": [p * 0.99 for p in px],
                "Volume": [1000] * len(days),
                "Dividends": [0.0] * len(days),
                "Stock Splits": [0.0] * len(days),
            }
        )
        splits = pd.DataFrame({"Date": [], "Stock Splits": []})
        return RawBundle(self.name, symbol, {"bars": as_text(bars), "splits": as_text(splits)})


def _files(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def env(tmp_path):
    cfg = get_config()
    return cfg, cfg.universe.get("AAPL"), RawStore(tmp_path / "raw"), Repository(tmp_path / "clean")


def test_up_to_date_changes_nothing(env, tmp_path):
    cfg, stock, raw, repo = env
    src = FakeYfinance()
    now = datetime(2024, 1, 13, 10)
    first = update_symbol(stock, cfg, raw, repo, now, source=src)
    assert first["status"] == "UPDATED" and first["new_rows"] == len(DAYS)

    before = _files(tmp_path)
    again = update_symbol(stock, cfg, raw, repo, now, source=src)
    assert again["status"] == "UP_TO_DATE"
    assert len(src.calls) == 1
    assert _files(tmp_path) == before


def test_missing_last_day_fetches_only_that_day(env):
    cfg, stock, raw, repo = env
    src = FakeYfinance()
    update_symbol(stock, cfg, raw, repo, datetime(2024, 1, 13, 10), source=src)
    full = repo.load(stock.symbol, stock.market)
    full_bars = full.view_at(full.last_date).bars()

    cut = rebuild(stock, "yfinance", raw)
    cut.bars = cut.bars.iloc[:-1].reset_index(drop=True)
    repo.write(stock.symbol, stock.market, cut)
    assert repo.load(stock.symbol, stock.market).last_date == date(2024, 1, 11)

    r = update_symbol(stock, cfg, raw, repo, datetime(2024, 1, 14, 10), source=src)
    assert src.calls[-1] == (date(2024, 1, 12), date(2024, 1, 13))
    assert r["status"] == "UPDATED" and r["new_rows"] == 1

    files = raw.list_files("yfinance", stock.symbol, "bars")
    new_files = [p for d, p in files if d == date(2024, 1, 14)]
    assert len(files) == 2 and len(new_files) == 1
    # 原样保存：数据源多给的前一天也在文件里，字段名不改
    saved = pd.read_csv(new_files[0])
    assert saved["Date"].str[:10].tolist() == ["2024-01-11", "2024-01-12"]
    assert "Adj Close" in saved.columns

    data = repo.load(stock.symbol, stock.market)
    bars = data.view_at(data.last_date).bars()
    assert data.last_date == date(2024, 1, 12)
    cols = ["date", "open", "high", "low", "close", "volume"]
    pd.testing.assert_frame_equal(bars[cols], full_bars[cols])


def _sessions(a: date, b: date) -> list[date]:
    return [d for d in DAYS if a <= d <= b]


def test_missing_middle_day_is_fetched_again(env):
    """US6：人为删掉中间一天后点更新，只下载这一天并补回。"""
    cfg, stock, raw, repo = env
    src = FakeYfinance()
    now = datetime(2024, 1, 13, 10)
    update_symbol(stock, cfg, raw, repo, now, source=src)

    cut = rebuild(stock, "yfinance", raw)
    cut.bars = cut.bars[cut.bars["date"] != date(2024, 1, 5)].reset_index(drop=True)
    repo.write(stock.symbol, stock.market, cut)
    # 原始文件里还有这一天，重建时就会回来；这里模拟原始文件也没有的情况
    for _, p in raw.list_files("yfinance", stock.symbol, "bars"):
        p.unlink()

    r = update_symbol(
        stock, cfg, raw, repo, datetime(2024, 1, 15, 10), sessions=_sessions, source=src
    )
    # 先补中间缺口，再看最后一天之后（这里没有新交易日）
    assert src.calls[1:] == [
        (date(2024, 1, 5), date(2024, 1, 5)),
        (date(2024, 1, 13), date(2024, 1, 14)),
    ]
    assert r["status"] == "UPDATED" and r["new_rows"] == 1
    data = repo.load(stock.symbol, stock.market)
    assert date(2024, 1, 5) in data.dates


def test_gap_the_source_does_not_have_is_left_alone(env):
    """数据源也没有的日子不保存任何文件，只在检查报告里显示缺失。"""
    cfg, stock, raw, repo = env
    src = FakeYfinance()
    now = datetime(2024, 1, 13, 10)
    update_symbol(stock, cfg, raw, repo, now, source=src)
    extra = [date(2024, 1, 6)]  # 数据源没有这天
    r = update_symbol(
        stock,
        cfg,
        raw,
        repo,
        now,
        sessions=lambda a, b: sorted(_sessions(a, b) + extra),
        source=src,
    )
    assert src.calls[-1] == (date(2024, 1, 6), date(2024, 1, 6))
    assert r["status"] == "NO_NEW_DATA"
    assert len(raw.list_files("yfinance", stock.symbol, "bars")) == 1


def test_source_failure_keeps_local_data(env):
    cfg, stock, raw, repo = env
    update_symbol(stock, cfg, raw, repo, datetime(2024, 1, 13, 10), source=FakeYfinance())

    class Down:
        name = "yfinance"

        def fetch(self, *a):
            raise ConnectionError("无法连接")

    with pytest.raises(RuntimeError, match="本地已有数据不变"):
        update_symbol(stock, cfg, raw, repo, datetime(2024, 1, 20, 10), source=Down())
    assert repo.load(stock.symbol, stock.market).last_date == date(2024, 1, 12)
