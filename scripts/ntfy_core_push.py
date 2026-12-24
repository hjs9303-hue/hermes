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
            return bool(_res.get("in_quiet"))
    except Exception:
        pass
    dt = now_dt or datetime.now(KST)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    else:
        dt = dt.astimezone(KST)
    return dt.hour >= 22 or dt.hour < 8


def _post_ntfy(title: str, body: str, tags: str = "", timeout: float = 2.0) -> int:
    headers = {"Title": title.encode("utf-8"), "Priority": "high"}
    if tags:
        headers["Tags"] = tags
    req = urllib.request.Request(
        NTFY_URL,
        data=body.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status)


def push_core(
    kind: str,
    title: str,
    body: str,
    *,
    dedup_key: str | None = None,
    gap_min: int = 60,
    again_hours: int = 6,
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
        status = sender(full_title, body, tags=tag)
        ok = 200 <= int(status) < 300 if isinstance(status, int) else bool(status)
        return {"ok": ok, "sent": ok, "status": status, "kind": kind, "title": full_title}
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
