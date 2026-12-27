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
        px = [100.0 + i for i in range(len(DAYS)) if DAYS[i] in days]
        bars = pd.DataFrame(
            {
                "date": [d.isoformat() for d in days],
                "open": px,
                "high": [p + 1 for p in px],
                "low": [p - 1 for p in px],
                "close": px,
                "volume": [1000] * len(days),
                "dividends": [0.0] * len(days),
                "splits": [0.0] * len(days),
            }
        )
        splits = pd.DataFrame({"date": [], "ratio": []})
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
    assert pd.read_csv(new_files[0])["date"].tolist() == ["2024-01-12"]

    data = repo.load(stock.symbol, stock.market)
    bars = data.view_at(data.last_date).bars()
    assert data.last_date == date(2024, 1, 12)
    cols = ["date", "open", "high", "low", "close", "volume"]
    pd.testing.assert_frame_equal(bars[cols], full_bars[cols])
