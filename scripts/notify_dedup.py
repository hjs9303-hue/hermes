#!/usr/bin/env python3
"""notify_dedup.py - 같은 알림 반복 줄이기 (261213-48).

같은 내용의 알림이 짧은 사이에 되풀이되면 한 번만 보낸다.
내용이 바뀌면 바로 다시 보낸다. 오래 지나면(기본 6시간) 한 번 더 보낸다.

쓰는 법:
    from notify_dedup import should_send
    ok, note = should_send("coord_duty", to, task, summary)
    if ok: post(...)

상태: ~/.hermes/state/notify_dedup.json
"""
import hashlib
import re
import json
import os
import time
from pathlib import Path

STATE = Path.home() / ".hermes" / "state" / "notify_dedup.json"
DEFAULT_GAP_MIN = 60
DEFAULT_AGAIN_HOURS = 6


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STATE)
    except Exception:
        pass


def _normalize(text: str) -> str:
    # 분·퍼센트·개수 같은 숫자만 바뀐 글은 같은 알림으로 본다.
    # 세 길(감독관·다시알림·병목확인)이 같은 일을 숫자만 바꿔
    # 되풀이해도 한 번만 나가게 하는 공통 문이다(2026-12-14).
    return re.sub(r"\d+(?:[.,]\d+)?", "#", text or "")


def quiet_hours_active(now_ts=None):
    """KST 00:00 inclusive, 06:00 exclusive."""
    from datetime import datetime, timedelta, timezone

    ts = time.time() if now_ts is None else now_ts
    return datetime.fromtimestamp(ts, timezone(timedelta(hours=9))).hour < 6


def should_send(source: str, to: str, task: str, text: str,
                gap_min: int = DEFAULT_GAP_MIN,
                again_hours: int = DEFAULT_AGAIN_HOURS,
                key: str = None, *, critical: bool = False):
    """보낼지 정한다. (True, "") 보내기 / (False, 이유) 생략.

    key 를 주면 내용이 아니라 그 key 를 기준으로 같은 알림인지 본다.
    서로 다른 스크립트(coord_duty·coordinator_watch)가 같은 안건을 각자 알릴 때
    같은 key 를 쓰면 먼저 보낸 한 건만 나간다(261213-42 중복 억제).
    """
    if os.getenv("QUIET_HOURS_00_06_V1", "0") == "1" and not critical and quiet_hours_active():
        return False, "quiet_hours_00_06"
    raw = ("k|" + key) if key else ("%s|%s|%s" % (to, _normalize(task), _normalize(text)))
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    now = time.time()
    d = _load()
    rec = d.get(h) or {}
    last = float(rec.get("ts") or 0)
    skipped = int(rec.get("skipped") or 0)
    age = now - last if last else 1e9
    if last and age < gap_min * 60:
        rec["skipped"] = skipped + 1
        rec["ts"] = last
        d[h] = rec
        if len(d) > 200:
            for k in sorted(d, key=lambda k: d[k].get("ts", 0))[:50]:
                d.pop(k, None)
        _save(d)
        return False, "같은 알림 %d분 전에 보냄(%d번째 생략)" % (int(age / 60), skipped + 1)
    d[h] = {"ts": now, "skipped": 0, "source": source, "to": to, "task": task[:80],
            "key": (key or "")[:120]}
    _save(d)
    if last and age >= again_hours * 3600:
        return True, "%d시간 만에 다시 알림" % int(age / 3600)
    return True, ""
