"""美股财报下载与估值重算：同一天复用、失败时沿用旧文件、SEC 错误带原因。"""

import io
import urllib.error
from datetime import date, datetime

import pytest

from backend.config import get_config
from backend.data.clean import CleanResult
from backend.data.raw_store import RawFileExists, RawStore
from backend.data.repository import Repository
from backend.data.sources.sec_source import SecError, SecSource
from backend.data.update import fundamentals_text, update_fundamentals
from tests.conftest import FIXTURES, read_table

FACTS = (FIXTURES / "sec_aapl_eps.json").read_bytes()


class FakeSource:
    def __init__(self, data=FACTS, error=None):
        self.data, self.error, self.calls = data, error, 0

    def companyfacts(self, cik):
        self.calls += 1
        if self.error:
            raise self.error
        return self.data


@pytest.fixture
def stores(tmp_path):
    repo = Repository(tmp_path / "clean")
    repo.write(
        "AAPL",
        "US",
        CleanResult(
            bars=read_table("us_aapl_2024_q1", "bars", ("date", "downloaded_at")),
            actions=read_table("us_aapl_2024_q1", "actions", ("ex_date", "downloaded_at")),
        ),
    )
    return RawStore(tmp_path / "raw"), repo


def test_download_then_reuse_same_day(stores):
    raw, repo = stores
    cfg, stock = get_config(), get_config().universe.get("AAPL")
    src = FakeSource()
    now = datetime(2026, 12, 28, 9)
    r = update_fundamentals(stock, cfg, raw, repo, now, src)
    assert src.calls == 1
    assert r["latest_filed"] == date(2026, 11, 3)
    assert r["valuation_from"] == date(2024, 1, 2)
    assert raw.read_bytes("sec", now.date(), "AAPL", "companyfacts") == FACTS
    data = repo.load("AAPL", "US")
    assert data.has_valuation() and data.valuation_latest_filed() == date(2024, 2, 2)
    assert len(repo.read_table("fundamentals", "US", "AAPL")) > 100
    update_fundamentals(stock, cfg, raw, repo, now, src)
    assert src.calls == 1
    assert fundamentals_text(r) == "财报：最新公告 2026-11-03"


def test_failure_keeps_earlier_download(stores):
    raw, repo = stores
    cfg, stock = get_config(), get_config().universe.get("AAPL")
    update_fundamentals(stock, cfg, raw, repo, datetime(2026, 12, 27, 9), FakeSource())
    r = update_fundamentals(
        stock, cfg, raw, repo, datetime(2026, 12, 28, 9), FakeSource(error=SecError("超时"))
    )
    assert "沿用 2026-12-27 下载的财报" in r["error"] and "超时" in r["error"]
    assert repo.load("AAPL", "US").has_valuation()


def test_failure_without_any_download_raises(stores):
    raw, repo = stores
    cfg, stock = get_config(), get_config().universe.get("AAPL")
    with pytest.raises(RuntimeError, match="财报下载失败"):
        update_fundamentals(
            stock, cfg, raw, repo, datetime(2026, 12, 28), FakeSource(error=SecError("x"))
        )
    assert not repo.load("AAPL", "US").has_valuation()


def test_stock_without_cik_is_skipped(stores):
    raw, repo = stores
    cfg = get_config()
    assert update_fundamentals(cfg.universe.get("TSM"), cfg, raw, repo, datetime.now()) is None


def test_raw_bytes_never_overwritten(tmp_path):
    raw = RawStore(tmp_path)
    raw.save_bytes(b"{}", "sec", date(2026, 12, 28), "AAPL", "companyfacts")
    with pytest.raises(RawFileExists):
        raw.save_bytes(b"{}", "sec", date(2026, 12, 28), "AAPL", "companyfacts")
    assert [d for d, _ in raw.list_json("sec", "AAPL", "companyfacts")] == [date(2026, 12, 28)]


def test_sec_source_sends_user_agent_and_explains_errors():
    seen = {}

    def ok(req):
        seen["ua"] = req.get_header("User-agent")
        return FACTS

    assert SecSource("me test@example.com", ok).companyfacts("0000320193") == FACTS
    assert seen["ua"] == "me test@example.com"

    def forbidden(req):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO())

    with pytest.raises(SecError, match="SEC 返回 403"):
        SecSource("x", forbidden).companyfacts("0000320193")
    with pytest.raises(SecError, match="不是 JSON"):
        SecSource("x", lambda req: b"<html>").companyfacts("0000320193")
    with pytest.raises(SecError, match="无法访问 SEC"):
        SecSource(
            "x", lambda req: (_ for _ in ()).throw(urllib.error.URLError("dns"))
        ).companyfacts("0000320193")
