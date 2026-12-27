"""交易日历：exchange_calendars 的 XSHG、XNYS（research.md R5）。"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd

CALENDAR_START = "2000-01-01"


@lru_cache(maxsize=4)
def _calendar(code: str) -> xcals.ExchangeCalendar:
    return xcals.get_calendar(code, start=CALENDAR_START)


@lru_cache(maxsize=4)
def _all_sessions(code: str) -> tuple[date, ...]:
    return tuple(d.date() for d in _calendar(code).sessions)


def sessions_in_range(code: str, start: date, end: date) -> list[date]:
    return [d for d in _all_sessions(code) if start <= d <= end]


def is_session(code: str, day: date) -> bool:
    return _calendar(code).is_session(pd.Timestamp(day))


def next_session(code: str, day: date) -> date:
    """day 之后的第一个交易日（不含 day）。"""
    cal = _calendar(code)
    ts = pd.Timestamp(day)
    if cal.is_session(ts):
        return cal.next_session(ts).date()
    return cal.date_to_session(ts, direction="next").date()
