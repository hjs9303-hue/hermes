#!/usr/bin/env python3
"""AUTH_EXPIRY_V1 — 인증·쿠키 만료 D-7 / D-3 / D-0 단계별 1회 알림.

원칙
- 비밀값 저장·출력 0건: service / kind / expires_at / last_ok_ts / notify_stage 만 기록.
- expires_at 미확인(0)은 건너뛴다(오경보 금지).
- 같은 단계는 한 번만 알린다(notify_stage 쿨다운). 단계가 풀리면 초기화.
- 롤백: AUTH_EXPIRY_V1=0 이면 아무 것도 하지 않는다.

사용
  python3 ~/.hermes/scripts/auth_expiry_check.py            # 점검, 알림 목록 출력
  python3 ~/.hermes/scripts/auth_expiry_check.py --apply     # 점검 + notify_stage 갱신
"""
import json
import os
import sys
import time

EXP_PATH = os.path.expanduser("~/.hermes/state/auth_expiry.json")


def check_auth_expiry(apply=False, path=EXP_PATH, now=None):
    if os.getenv("AUTH_EXPIRY_V1", "1") == "0":
        return []
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError):
        return []
    if not isinstance(data, dict):
        return []
    now = int(now if now is not None else time.time())
    alerts, dirty = [], False
    for key, rec in data.items():
        if not isinstance(rec, dict):
            continue
        try:
            exp = int(rec.get("expires_at", 0) or 0)
        except (TypeError, ValueError):
            exp = 0
        if exp <= 0:
            continue
        days = (exp - now) / 86400.0
        stage = "D0" if days <= 0 else ("D3" if days <= 3 else ("D7" if days <= 7 else ""))
        if stage and rec.get("notify_stage") != stage:
            alerts.append("%s:%s(%.1fd)" % (key, stage, days))
            rec["notify_stage"] = stage
            dirty = True
        elif not stage and rec.get("notify_stage"):
            rec["notify_stage"] = ""
            dirty = True
    if dirty and apply:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    return alerts


def main(argv):
    apply = "--apply" in argv
    alerts = check_auth_expiry(apply=apply)
    for a in alerts:
        print(a)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
