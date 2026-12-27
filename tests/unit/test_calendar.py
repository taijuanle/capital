from datetime import date

from backend.market.calendar import next_session, sessions_in_range


def test_xshg_starts_before_2006():
    s = sessions_in_range("XSHG", date(2001, 8, 27), date(2001, 8, 31))
    assert s[0] == date(2001, 8, 27)
    assert len(s) == 5


def test_xshg_2024_has_242_sessions():
    assert len(sessions_in_range("XSHG", date(2024, 1, 1), date(2024, 12, 31))) == 242


def test_next_session_skips_holiday():
    # 2024 年国庆休市 10-01 至 10-07
    assert next_session("XSHG", date(2024, 9, 30)) == date(2024, 10, 8)
    # 美股 2024-07-04 独立日休市
    assert next_session("XNYS", date(2024, 7, 3)) == date(2024, 7, 5)


def test_next_session_from_non_session_day():
    assert next_session("XNYS", date(2024, 7, 6)) == date(2024, 7, 8)
