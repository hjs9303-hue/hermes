#!/usr/bin/env python3
"""팀 알림 한 건. 토큰은 서버의 비밀 파일에서 바로 읽는다(값을 밖으로 옮기지 않음).

2026-12-14 수리: 공유 문서 여러 곳이 "POST /events 를 직접 하라"고 적혀 있었는데
그 주소는 Bearer 토큰이 없으면 401 이다. 그래서 일꾼들이 매번 401 을 맞고 우회했다.
이 도구 하나로 끝나게 넓혔다.

사용:
  notify_ev.py <status> <to> <summary>
  notify_ev.py done any "티켓 261214-57 완료 — 협업관제 오탐 제거" \
      --source keyring_2 --task "261214-57" --files a.py,b.py
  notify_ev.py --json /tmp/ev.json          # 이미 만든 JSON 파일을 그대로 보낸다

종료코드: 0 성공 / 1 실패(사유를 stdout 에 남긴다)
"""
import json
import os
import sys
import time
import urllib.request

TOKEN_FILE = "/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret"
AGENT_KEYS = "/home/fred9303/.hermes/registry/agent_keys.json"
URL = "http://127.0.0.1:8090/events"


def _read_token():
    """공용 토큰 → 없으면 내 개인 키 → 그래도 없으면 빈 값."""
    try:
        with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
            t = fh.read().strip()
        if t:
            return t
    except OSError as _silent_e:
        print("[silent-io] scripts/notify_ev.py:34 %r" % (_silent_e,), file=sys.stderr)
    try:
        with open(AGENT_KEYS, encoding="utf-8") as fh:
            keys = (json.load(fh).get("keys") or {})
        for name, k in keys.items():
            if name in ("keyring_2", "keyring2"):
                return str(k)
    except Exception as _silent_e:
        print("[silent-io] scripts/notify_ev.py:42 %r" % (_silent_e,), file=sys.stderr)
    return ""


def _arg(flag, default=""):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def main():
    # Never turn an invocation mistake (especially --help or no arguments)
    # into a real notification. These guards must run before token/network work.
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0
    if len(sys.argv) == 1:
        print("사용법: notify_ev.py <status> <to> <summary> [--source ID] [--task TEXT] [--files a.py,b.py]\n"
              "       notify_ev.py --json <payload.json>\n"
              "알림을 보내지 않았습니다.")
        return 2

    if "--json" in sys.argv:
        path = _arg("--json")
        try:
            payload = json.load(open(path, encoding="utf-8"))
        except Exception as e:
            print("JSON_READ_ERR", e)
            return 1
        items = payload if isinstance(payload, list) else [payload]
    else:
        positional = [a for a in sys.argv[1:] if not a.startswith("--")
                      and a not in (_arg("--source"), _arg("--task"), _arg("--files"))]
        status = positional[0] if positional else "note"
        to = positional[1] if len(positional) > 1 else "any"
        summary = positional[2] if len(positional) > 2 else ""
        src = _arg("--source", "keyring_2")
        task = _arg("--task", summary[:60])
        files = [f.strip() for f in _arg("--files", "").split(",") if f.strip()]
        item = {"source": src, "to": to, "status": status,
                "task": task, "summary": summary}
        if files:
            item["files"] = files
        items = [item]

    token = _read_token()
    if not token:
        print("NO_TOKEN — 토큰 파일을 읽지 못했습니다: %s" % TOKEN_FILE)
        return 1

    data = json.dumps(items, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json",
               "Authorization": "Bearer " + token,
               "X-Factory-Token": token}
    req = urllib.request.Request(URL, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode()[:300]
            print("POST", r.status, body)
            return 0 if r.status == 200 else 1
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode()[:200]
        except Exception:
            pass
        print("HTTP", e.code, detail)
        return 1
    except Exception as e:  # noqa: BLE001
        print("ERR", type(e).__name__, str(e)[:200])
        return 1


if __name__ == "__main__":
    sys.exit(main())
