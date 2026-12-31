#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ntfy_core_push.py — 3종 핵심 알림(택배 배송·투자 핵심신호·부교공 신규공고) 전용 ntfy 1초 푸시.

규칙:
  - 허용 채널 3종(parcel, invest, humetro)만 발송하고 일반 잡음은 차단한다.
  - 22:00~08:00 KST 야간 무음 가드를 적용한다.
  - notify_dedup.should_send 로 같은 알림 반복을 막는다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
NTFY_URL = os.environ.get("JIWOO_ALERT_URL", "http://127.0.0.1:8093/jiwoo-alert")

CORE_KINDS = {
    "parcel": ("택배 배송", "package"),
    "invest": ("투자 핵심신호", "chart_with_upwards_trend"),
    "humetro": ("부교공 신규공고", "mega"),
}

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)


def is_night_quiet(now_dt: datetime | None = None) -> bool:
    """22:00~08:00 KST 야간 무음 구간 여부를 반환한다.

    261224-GEM31: 교번 리듬 가드(state/shift_rhythm_guard.json)가 판단 가능하면
    그 결과를 우선한다. SHIFT_RHYTHM_GUARD_V1=0 또는 교번 데이터 없음이면 기존 22~08 규칙.
    """
    try:
        import shift_rhythm_guard as _srg
        _res = _srg.is_quiet_now(now_dt)
        if _res.get("decided"):
            if _res.get("in_quiet") or os.getenv("QUIET_HOURS_00_06_V1", "0") != "1":
                return bool(_res.get("in_quiet"))
    except Exception:
        pass
    dt = now_dt or datetime.now(KST)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    else:
        dt = dt.astimezone(KST)
    if os.getenv("QUIET_HOURS_00_06_V1", "0") == "1":
        from notify_dedup import quiet_hours_active
        return quiet_hours_active(dt.timestamp())
    return dt.hour >= 22 or dt.hour < 8



FEED_PATH = Path("/home/fred9303/.hermes/state/pickle_alerts_feed.json")

NTFY_BASE = NTFY_URL.rsplit("/", 1)[0] if "/" in NTFY_URL else NTFY_URL
DEFAULT_TOPIC = NTFY_URL.rstrip("/").rsplit("/", 1)[-1]
_URGENT_WORDS = ("긴급", "장애", "실패", "urgent", "critical", "보안")


def ntfy_url_for(topic: str | None = None) -> str:
    """주제별 ntfy URL(topic 없으면 기본 jiwoo-alert)."""
    return f"{NTFY_BASE}/{topic}" if topic else NTFY_URL


def ntfy_health_url() -> str:
    """로컬 ntfy 서버 상태 점검 주소(/v1/health)."""
    return f"{NTFY_BASE}/v1/health"


def apprise_url(topic: str | None = None) -> str:
    """apprise 용 ntfy:// URL(topic 없으면 기본 주제)."""
    u = ntfy_url_for(topic)
    scheme = "ntfys" if u.startswith("https") else "ntfy"
    return scheme + "://" + u.split("://", 1)[-1]

def _append_feed(kind: str, title: str, body: str, dedup_key: str = "") -> None:
    try:
        FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
        items = json.loads(FEED_PATH.read_text(encoding="utf-8")) if FEED_PATH.exists() else []
        if not isinstance(items, list):
            items = []
        ts = datetime.now(KST).isoformat()
        eid = f"{int(datetime.now(KST).timestamp()*1000)}:{kind}"
        items.append({"id": eid, "ts": ts, "kind": kind, "title": title, "body": body, "key": dedup_key})
        items = items[-50:]
        tmp = FEED_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, FEED_PATH)
    except Exception:
        pass

def _post_ntfy(title: str, body: str, tags: str = "", timeout: float = 2.0,
               topic: str | None = None, priority: str = "high") -> int:
    headers = {"Title": title.encode("utf-8"), "Priority": priority}
    if tags:
        headers["Tags"] = tags
    req = urllib.request.Request(
        ntfy_url_for(topic),
        data=body.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status)


def post_ntfy(title: str, body: str, *, topic: str | None = None, tags: str = "",
              priority: str = "default", timeout: float = 3.0) -> int:
    """게이트 없이 ntfy로 바로 POST하는 정본 송신부(상태코드 반환)."""
    return _post_ntfy(title, body, tags=tags, timeout=timeout, topic=topic, priority=priority)


def push_core(
    kind: str,
    title: str,
    body: str,
    *,
    dedup_key: str | None = None,
    gap_min: int = 240,
    again_hours: int = 12,
    now_dt: datetime | None = None,
    dry_run: bool = False,
    send_fn=None,
) -> dict:
    """3종 핵심 알림만 야간무음·중복차단 후 ntfy로 1초 푸시한다."""
    if kind not in CORE_KINDS:
        return {"ok": False, "sent": False, "reason": "not_in_core_whitelist", "kind": kind}

    if is_night_quiet(now_dt):
        return {"ok": True, "sent": False, "reason": "night_quiet", "kind": kind}

    label, tag = CORE_KINDS[kind]
    full_title = f"[{label}] {title}".strip()

    from notify_dedup import should_send

    key = dedup_key or f"ntfy_core:{kind}:{title[:40]}"
    if not dry_run:
        allow, dedup_reason = should_send(
            "ntfy_core_push", "jiwoo-alert", kind, f"{title} {body}",
            gap_min=gap_min, again_hours=again_hours, key=key,
        )
        if not allow:
            return {"ok": True, "sent": False, "reason": "dedup", "detail": dedup_reason, "kind": kind}

    if dry_run:
        return {"ok": True, "sent": False, "reason": "dry_run", "kind": kind, "title": full_title, "body": body}

    sender = send_fn or _post_ntfy
    try:
        _append_feed(kind, full_title, body, key)
        is_urgent = any(w in (title + " " + body).lower() for w in _URGENT_WORDS)
        if os.environ.get("NTFY_FORCE_PUSH") != "1" and not is_urgent:
            return {"ok": True, "sent": False, "feed_only": True, "reason": "quiet_feed_only", "kind": kind, "title": full_title}
        status = sender(full_title, body, tags=tag)
        ok = 200 <= int(status) < 300 if isinstance(status, int) else bool(status)
        return {"ok": ok, "sent": ok, "status": status, "kind": kind, "title": full_title}
    except Exception as exc:
        return {"ok": False, "sent": False, "reason": f"send_err:{str(exc)[:100]}", "kind": kind}


def push_notice(
    kind: str,
    title: str,
    body: str,
    *,
    topic: str | None = None,
    tags: str = "",
    priority: str = "default",
    dedup_key: str | None = None,
    gap_min: int = 240,
    again_hours: int = 12,
    now_dt: datetime | None = None,
    dry_run: bool = False,
    send_fn=None,
    force_push: bool = False,
    critical_incident: bool = False,
) -> dict:
    """일반 알림 단일 진입점 — 야간무음·중복차단 후 피드 적재, 긴급만 ntfy 푸시.

    push_core 와 같은 게이트(야간무음 → 4시간/12시간 쿨다운 → pickle_alerts_feed.json 적재
    → quiet_feed_only[긴급 키워드 아니면 피드만])를 그대로 적용한다.
    """
    urgent = os.getenv("QUIET_HOURS_00_06_V1", "0") == "1" and critical_incident is True
    if not urgent and is_night_quiet(now_dt):
        return {"ok": True, "sent": False, "reason": "night_quiet", "kind": kind}

    from notify_dedup import should_send

    key = dedup_key or f"ntfy_notice:{kind}:{title[:40]}"
    if not dry_run:
        allow, dedup_reason = should_send(
            "ntfy_core_push", topic or DEFAULT_TOPIC, kind, f"{title} {body}",
            gap_min=gap_min, again_hours=again_hours, key=key, critical=urgent,
        )
        if not allow:
            return {"ok": True, "sent": False, "reason": "dedup", "detail": dedup_reason, "kind": kind}

    if dry_run:
        return {"ok": True, "sent": False, "reason": "dry_run", "kind": kind, "title": title, "body": body}

    try:
        _append_feed(kind, title, body, key)
        is_urgent = any(w in (title + " " + body).lower() for w in _URGENT_WORDS)
        if os.environ.get("NTFY_FORCE_PUSH") != "1" and not is_urgent and not force_push and not urgent:
            return {"ok": True, "sent": False, "feed_only": True, "reason": "quiet_feed_only", "kind": kind, "title": title}
        if send_fn is not None:
            status = send_fn(title, body, tags=tags)
        else:
            status = _post_ntfy(title, body, tags=tags, topic=topic, priority=priority)
        ok = 200 <= int(status) < 300 if isinstance(status, int) else bool(status)
        return {"ok": ok, "sent": ok, "status": status, "kind": kind, "title": title}
    except Exception as exc:
        return {"ok": False, "sent": False, "reason": f"send_err:{str(exc)[:100]}", "kind": kind}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="핵심 3종(택배·투자·부교공) ntfy 푸시")
    ap.add_argument("--kind", required=True, help="parcel | invest | humetro")
    ap.add_argument("--title", required=True, help="알림 제목")
    ap.add_argument("--body", required=True, help="알림 본문")
    ap.add_argument("--key", default=None, help="중복 방지 키")
    ap.add_argument("--now", default=None, help="시각 지정 ISO (시험용)")
    ap.add_argument("--dry-run", action="store_true", help="실제 발송 없이 점검")
    args = ap.parse_args(argv)

    now_dt = datetime.fromisoformat(args.now) if args.now else None
    res = push_core(
        args.kind, args.title, args.body,
        dedup_key=args.key, now_dt=now_dt, dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
