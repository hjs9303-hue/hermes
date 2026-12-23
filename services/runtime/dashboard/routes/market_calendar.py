"""미국장 달력: 휴일, 조기 마감, 개장 상태 계산.

server.py 에서 떼어 낸 첫 묶음이다. 바깥 자료를 읽지 않고 날짜만으로 계산하므로
시험으로 고정하기 쉽다.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def _easter_sunday(year: int) -> date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return date(year, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    current = date(year, month, 1)
    return current + timedelta(days=(weekday - current.weekday()) % 7 + 7 * (nth - 1))


def _nyse_session_status(now: datetime | None = None) -> dict:
    ny_now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    today = ny_now.date()
    year = today.year
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    holidays = {
        _observed(date(year, 1, 1)): "신정",
        _nth_weekday(year, 1, 0, 3): "마틴 루터 킹 데이",
        _nth_weekday(year, 2, 0, 3): "대통령의 날",
        _easter_sunday(year) - timedelta(days=2): "성금요일",
        date(year, 5, 31) - timedelta(days=(date(year, 5, 31).weekday() - 0) % 7): "메모리얼 데이",
        _observed(date(year, 6, 19)): "준틴스",
        _observed(date(year, 7, 4)): "독립기념일",
        _nth_weekday(year, 9, 0, 1): "노동절",
        thanksgiving: "추수감사절",
        _observed(date(year, 12, 25)): "크리스마스",
    }
    close_time = (16, 0)
    early_close = False
    if today == thanksgiving + timedelta(days=1) or today == _observed(date(year, 7, 4)) - timedelta(days=1) or (today.month == 12 and today.day == 24 and today.weekday() < 5):
        early_close = True
        close_time = (13, 0)
    # 다음 영업일 및 개장 시각(KST) 산출
    def _get_next_open_info(from_date: date):
        cur = from_date
        while True:
            cur += timedelta(days=1)
            if cur.weekday() < 5 and cur not in holidays:
                break
        nxt_open_ny = datetime(cur.year, cur.month, cur.day, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        nxt_open_kst = nxt_open_ny.astimezone(ZoneInfo("Asia/Seoul"))
        return cur, nxt_open_kst

    if today.weekday() >= 5:
        nxt_date, nxt_kst = _get_next_open_info(today)
        return {
            "status": "CLOSED",
            "label": f"주말 휴장 (다음 개장: {nxt_kst.strftime('%m/%d %H:%M KST')})",
            "market_date": today.isoformat(),
            "next_open_kst": nxt_kst.isoformat(),
            "as_of": ny_now.isoformat(),
            "calendar_basis": "NYSE 정규 휴일 규칙"
        }
    if today in holidays:
        nxt_date, nxt_kst = _get_next_open_info(today)
        return {
            "status": "CLOSED",
            "label": f"{holidays[today]} 휴장 (다음 개장: {nxt_kst.strftime('%m/%d %H:%M KST')})",
            "market_date": today.isoformat(),
            "next_open_kst": nxt_kst.isoformat(),
            "as_of": ny_now.isoformat(),
            "calendar_basis": "NYSE 정규 휴일 규칙"
        }
    opened = ny_now.replace(hour=9, minute=30, second=0, microsecond=0)
    closed = ny_now.replace(hour=close_time[0], minute=close_time[1], second=0, microsecond=0)
    if ny_now < opened:
        opened_kst = opened.astimezone(ZoneInfo("Asia/Seoul"))
        return {
            "status": "PREOPEN",
            "label": f"미국장 개장 전 (오늘 밤 {opened_kst.strftime('%H:%M')} 개장)",
            "opens_at": opened.isoformat(),
            "opens_at_kst": opened_kst.isoformat(),
            "market_date": today.isoformat(),
            "as_of": ny_now.isoformat(),
            "early_close": early_close,
            "calendar_basis": "NYSE 정규 휴일 규칙"
        }
    if ny_now < closed:
        return {"status": "OPEN", "label": "미국장 거래 중", "closes_at": closed.isoformat(), "market_date": today.isoformat(), "as_of": ny_now.isoformat(), "early_close": early_close, "calendar_basis": "NYSE 정규 휴일 규칙"}
    nxt_date, nxt_kst = _get_next_open_info(today)
    return {
        "status": "CLOSED",
        "label": f"미국장 마감 (다음 개장: {nxt_kst.strftime('%m/%d %H:%M')})",
        "market_date": today.isoformat(),
        "next_open_kst": nxt_kst.isoformat(),
        "as_of": ny_now.isoformat(),
        "early_close": early_close,
        "calendar_basis": "NYSE 정규 휴일 규칙"
    }
