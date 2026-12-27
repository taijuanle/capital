"""历史参考只用今天以前的数据（FR-024）：data_until 早于今天；删掉今天以后的数据，参考不变。"""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.analysis.reference import episodes, reference
from backend.api.replay_service import Live, loss_reference
from backend.data.repository import Repository, SymbolData
from backend.storage.replays import ReplaySession
from tests.lookahead.test_indicator_truncation import truncated

D0 = date(2020, 1, 1)


def days(n: int) -> list[date]:
    return [D0 + timedelta(days=i) for i in range(n)]


def test_episode_counted_once_until_recovered():
    # 100 → 70（回撤 30%，记一次）→ 69 仍在这次里 → 90（回撤 10%，收窄到 15% 以下）→ 70 再记一次
    close = [100.0] * 5 + [80.0, 70.0, 72.0, 69.0] + [90.0] * 3 + [70.0] * 2
    eps = episodes(close, 0.30)
    assert [(e.index, e.ongoing) for e in eps] == [(6, False), (12, True)]


def test_ongoing_drop_not_counted_as_past():
    close = [100.0] * 5 + [70.0] + [90.0] * 3 + [65.0, 64.0]
    d = days(len(close))
    # 第 5 天跌到 70 算过去的一次；第 9 天起又跌下去、到末尾没收窄，是眼下这一轮
    ref = reference(d, close, 0.30, d[-1] + timedelta(days=1))
    assert [e["date"] for e in ref["episodes"]] == [d[5]]
    assert ref["similar_drawdowns"] == 1


def test_reference_stats_and_horizons():
    close = [100.0] * 10 + [60.0] + [66.0] * 130 + [90.0] * 130
    d = days(len(close))
    ref = reference(d, close, 0.40, d[-1] + timedelta(days=1))
    assert ref["similar_drawdowns"] == 1
    assert ref["after_120d"]["count"] == 1
    assert ref["after_120d"]["median"] == pytest.approx(0.10)
    assert ref["after_250d"]["median"] == pytest.approx(0.50)
    assert ref["data_until"] == d[-1]
    assert "1 次" in ref["explanation"]


def test_reference_refuses_today_or_later():
    d = days(5)
    with pytest.raises(ValueError):
        reference(d, [1.0] * 5, 0.2, d[-1])


def test_small_drawdown_uses_floor_level():
    d = days(20)
    ref = reference(d, [10.0] * 20, 0.0, d[-1] + timedelta(days=1))
    assert ref["level"] == 0.05 and ref["similar_drawdowns"] == 0
    assert "没有可参考" in ref["explanation"]


def live_at(data: SymbolData, today: date) -> Live:
    s = ReplaySession(
        "P-test",
        None,
        data.symbol,
        data.first_date,
        today,
        data.last_date,
        False,
        "x",
        Decimal("1"),
    )
    engine = SimpleNamespace(today=today)
    return Live(s, engine, None, data, None, 0)


@pytest.mark.data
@pytest.mark.parametrize("today", [date(2008, 10, 28), date(2015, 8, 25), date(2021, 7, 28)])
def test_reference_same_after_deleting_future(today):
    repo = Repository()
    if not repo.has("600519.SH", "CN"):
        pytest.skip("本地没有茅台的数据")
    data = repo.load("600519.SH", "CN")
    today = data.view_at(today).today
    full = loss_reference(live_at(data, today))
    cut = loss_reference(live_at(truncated(data, today), today))
    assert full == cut
    assert date.fromisoformat(full["data_until"]["date"]) < today
    assert all(date.fromisoformat(e["date"]) < today for e in full["episodes"])
