"""미국장 달력 시험. server.py 에서 떼어 낸 routes/market_calendar.py 를 고정한다."""
from datetime import date, datetime, timezone

from routes.market_calendar import _easter_sunday, _nyse_session_status


def test_easter_sunday_2026():
    assert _easter_sunday(2026) == date(2026, 4, 5)


def test_weekend_closed():
    # 2026-12-13 일요일
    result = _nyse_session_status(datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc))
    assert result["status"] == "CLOSED"
    assert "주말 휴장" in result["label"]


def test_christmas_closed():
    # 2026-12-25 금요일, 뉴욕 오전 10시
    result = _nyse_session_status(datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc))
    assert result["status"] == "CLOSED"
    assert "크리스마스" in result["label"]


def test_preopen():
    # 2026-12-14 월요일, 뉴욕 오전 7시
    result = _nyse_session_status(datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc))
    assert result["status"] == "PREOPEN"


def test_open():
    # 2026-12-14 월요일, 뉴욕 오전 10시
    result = _nyse_session_status(datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc))
    assert result["status"] == "OPEN"


def test_early_close_day_after_thanksgiving():
    # 2026-11-27 금요일, 뉴욕 오후 2시 (조기 마감 오후 1시 이후)
    result = _nyse_session_status(datetime(2026, 11, 27, 19, 0, tzinfo=timezone.utc))
    assert result["status"] == "CLOSED"
    assert result["early_close"] is True
