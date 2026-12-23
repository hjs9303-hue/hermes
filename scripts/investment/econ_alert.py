#!/usr/bin/env python3
"""주요 경제지표 실시간 전달 — FOMC, CPI, 비농업가고용, 금리결정 등 발표 전후 알림."""

import json
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

ECON_CAL_FILE = "/home/fred9303/.hermes/data/investment/econ_calendar.json"
EVENT_LOG = "/home/fred9303/.hermes/data/investment/econ_events.log"

DEFAULT_EVENTS = [
    {"name": "FOMC 의결", "date": "2026-09-17", "time": "14:00", "impact": "높음"},
    {"name": "CPI 발표", "date": "2026-09-11", "time": "15:30", "impact": "높음"},
    {"name": "비농업가고용", "date": "2026-09-04", "time": "15:30", "impact": "높음"},
    {"name": "연준 금리결정", "date": "2026-09-17", "time": "14:00", "impact": "높음"},
    {"name": "PCE 물가", "date": "2026-09-25", "time": "15:30", "impact": "중간"},
    {"name": "GDP 예상치", "date": "2026-09-25", "time": "15:30", "impact": "중간"},
    {"name": "소비심리", "date": "2026-09-28", "time": "14:00", "impact": "중간"},
]


def load_calendar() -> list[dict]:
    if os.path.exists(ECON_CAL_FILE):
        with open(ECON_CAL_FILE) as f:
            return json.load(f)
    os.makedirs(os.path.dirname(ECON_CAL_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="econ_calendar.", dir=os.path.dirname(ECON_CAL_FILE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_EVENTS, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ECON_CAL_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return DEFAULT_EVENTS


def log_event(msg: str):
    os.makedirs(os.path.dirname(EVENT_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(EVENT_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def check_events() -> list[str]:
    calendar = load_calendar()
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    alerts = []

    for event in calendar:
        if event["date"] == today_str:
            msg = f"📊 경제지표 오늘 발표 | {event['name']} ({event['impact']}) — {event['time']}"
            alerts.append(msg)
            log_event(msg)
        else:
            days_left = (datetime.strptime(event["date"], "%Y-%m-%d") - now).days
            if 0 < days_left <= 3:
                msg = f"📅 {event['name']} 임박 | {event['date']} ({event['impact']}) — D-{days_left}"
                alerts.append(msg)
                log_event(msg)

    return alerts


def main():
    alerts = check_events()
    if alerts:
        print("\n".join(alerts))


if __name__ == "__main__":
    main()
