# -*- coding: utf-8 -*-
"""tz_killzone.py — 261221-INV-DATA-GUARD (Wave 1)

미국 동부시간(ET) 서머타임(DST) 자동 반영 ICT 킬존 판별. ZoneInfo 표준 라이브러리만 사용(0토큰).
고정 숫자(ny_open_kst=23:30 등) 금지 — DST(3월 둘째 일요일~11월 첫째 일요일)를 자동 반영한다.
DATA_GUARD_V1=0 이면 즉시 비활성(NONE).
정본 설계: REPLY_ASK_2026-12-21_투자앱방향_차트구현_스킬확보_학습교재_상세자문.md §2-2 ②
"""
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

READ_ONLY = True
NY_TZ = ZoneInfo("America/New_York")
KST_TZ = ZoneInfo("Asia/Seoul")

KILLZONES = (
    ("LONDON_KZ", 2 * 60, 5 * 60),        # 02:00~05:00 ET
    ("NY_AM_KZ", 7 * 60, 10 * 60),        # 07:00~10:00 ET
    ("NY_PM_KZ", 13 * 60 + 30, 16 * 60),  # 13:30~16:00 ET
    ("ASIA_KZ", 20 * 60, 24 * 60),        # 20:00~00:00 ET
)


def _flag_on() -> bool:
    return os.environ.get("DATA_GUARD_V1", "1").strip() != "0"


def classify_ict_killzone(utc_ts: int | float | None = None, now_utc: datetime | None = None) -> str:
    """UTC 타임스탬프(초) → ET 기준 킬존 이름. DST 자동 반영."""
    if not _flag_on():
        return "NONE"
    try:
        if now_utc is not None:
            ny_dt = now_utc.astimezone(NY_TZ)
        else:
            ny_dt = datetime.fromtimestamp(float(utc_ts), tz=NY_TZ)
    except (TypeError, ValueError, OverflowError, OSError):
        return "NONE"
    hm = ny_dt.hour * 60 + ny_dt.minute
    for name, a, b in KILLZONES:
        if a <= hm < b:
            return name
    return "NONE"


def is_dst_ny(utc_ts: int | float | None = None, now_utc: datetime | None = None) -> bool:
    """뉴욕이 서머타임(EDT, UTC-4)인지. False 면 EST(UTC-5)."""
    try:
        dt = now_utc.astimezone(NY_TZ) if now_utc is not None else datetime.fromtimestamp(float(utc_ts), tz=NY_TZ)
        return bool(dt.dst() and dt.dst().total_seconds() != 0)
    except (TypeError, ValueError, OverflowError, OSError):
        return False


def et_to_utc_ts(y: int, m: int, d: int, hh: int, mm: int = 0) -> int:
    """뉴욕 벽시계 → UTC 초. 그 날짜의 DST 를 ZoneInfo 가 알아서 고른다."""
    dt = datetime(y, m, d, hh, mm, tzinfo=NY_TZ)
    return int(dt.timestamp())


def killzone_kst_range(utc_ts: int | float) -> dict:
    """그 시각이 속한 킬존의 KST 시작~끝(분)을 돌려준다(차트 배지용). 없으면 zone=NONE."""
    name = classify_ict_killzone(utc_ts)
    if name == "NONE":
        return {"zone": "NONE"}
    for nm, a, b in KILLZONES:
        if nm == name:
            break
    ny = datetime.fromtimestamp(float(utc_ts), tz=NY_TZ)
    start = ny.replace(hour=a // 60, minute=a % 60, second=0, microsecond=0)
    end = start.timestamp() + (b - a) * 60
    ks = datetime.fromtimestamp(start.timestamp(), tz=KST_TZ)
    ke = datetime.fromtimestamp(end, tz=KST_TZ)
    return {"zone": name, "kst_start": ks.strftime("%H:%M"), "kst_end": ke.strftime("%H:%M"),
            "dst": is_dst_ny(utc_ts)}
