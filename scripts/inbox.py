#!/usr/bin/env python3
"""inbox.py — 내 받은편지함을 읽는다. 에이전트가 자기 턴 시작에 부른다.

  python3 ~/.hermes/scripts/inbox.py <내이름>              # 새 쪽지 보기(읽음 기록)
  python3 ~/.hermes/scripts/inbox.py <내이름> --peek 5     # 최근 5개만
  python3 ~/.hermes/scripts/inbox.py <내이름> --unread     # 아직 안 읽은 것만
  python3 ~/.hermes/scripts/inbox.py <내이름> --clear      # 다 읽었으면 비우기
  python3 ~/.hermes/scripts/inbox.py <내이름> --reply <id> "내용"   # 그 쪽지에 답장
  python3 ~/.hermes/scripts/inbox.py <내이름> --send <받는사람> "내용" [--level now|next|digest]
  python3 ~/.hermes/scripts/inbox.py <내이름> --thread <id>        # 그 쪽지 실(원래 말 + 답장들)을 이어 붙여 보기
  python3 ~/.hermes/scripts/inbox.py <내이름> --readers <id>       # 누가 읽었고 누가 안 읽었나
  python3 ~/.hermes/scripts/inbox.py <내이름> --unread-summary     # 사람별 안 읽은 건수

2026-12-14 (261214-214): 긴급도 3단계(now/next/digest), 읽음 기록, 답장 연결을 붙였다.
읽음 기록은 ~/.hermes/inbox/<이름>.read.json 에 남는다(같은 id 는 처음 시각 유지).
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, "/home/fred9303")
from bridge_modules import inbox_mod  # noqa: E402

EVENTS_URL = "http://127.0.0.1:8090/events"
REPLY_URL = "http://127.0.0.1:8090/events/reply"
TOKEN_FILE = "/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret"

LEVEL_MARK = {"now": "‼ ", "next": "· ", "digest": "… "}


def _token():
    try:
        with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _post(url, payload):
    data = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    tk = _token()
    if tk:
        headers["Authorization"] = "Bearer " + tk
        headers["X-Factory-Token"] = tk
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode() or "{}")


def _show(who, rows):
    if not rows:
        print("새 쪽지 없음")
        return 0
    now_n = sum(1 for r in rows if (r.get("level") or "") == "now")
    print("쪽지 %d건%s" % (len(rows), (" (긴급 %d건)" % now_n) if now_n else ""))
    for r in rows:
        lv = r.get("level") or ("now" if r.get("urgent") else "next")
        print("%s%s %s → %s | %s" % (LEVEL_MARK.get(lv, "· "), r.get("ts", "")[5:16],
                                     r.get("source", ""), r.get("to", ""),
                                     r.get("summary", "")[:80]))
        if r.get("id"):
            print("    id=%s  답장: inbox.py %s --reply %s \"...\"" % (r["id"], who, r["id"]))
    return 0


def main():
    args = [a for a in sys.argv[1:]]
    who = ""
    peek = 50
    clear = False
    unread_only = False
    reply_id = ""
    send_to = ""
    level = ""
    text = ""
    thread_id = ""
    readers_id = ""
    unread_sum = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--clear":
            clear = True
        elif a == "--unread":
            unread_only = True
        elif a == "--peek":
            i += 1
            peek = int(args[i])
        elif a == "--reply":
            i += 1
            reply_id = args[i]
        elif a == "--send":
            i += 1
            send_to = args[i]
        elif a == "--level":
            i += 1
            level = args[i]
        elif a == "--thread":
            i += 1
            thread_id = args[i]
        elif a == "--readers":
            i += 1
            readers_id = args[i]
        elif a == "--unread-summary":
            unread_sum = True
        elif not a.startswith("-"):
            if not who:
                who = a
            else:
                text = a
        i += 1

    if not who:
        print("사용법: inbox.py <내이름> [--peek N] [--unread] [--clear] "
              "[--reply <id> \"내용\"] [--send <받는사람> \"내용\" [--level now|next|digest]] "
              "[--thread <id>] [--readers <id>] [--unread-summary]")
        return 1

    if clear:
        inbox_mod.clear(who)
        print("비웠습니다:", who)
        return 0

    if reply_id or send_to:
        if not text.strip():
            print("ERR: 보낼 내용이 비었습니다")
            return 2
        try:
            if reply_id:
                res = _post(REPLY_URL, {"source": who, "reply_to": reply_id,
                                        "summary": text, "level": level or "next"})
            else:
                res = _post(EVENTS_URL, {"source": who, "to": send_to,
                                         "summary": text, "level": level or "next"})
        except Exception as e:
            print("ERR 전송 실패:", str(e)[:200])
            return 1
        if res.get("ok"):
            print("보냈습니다 id=%s thread=%s" % (res.get("id"), res.get("thread_id")))
            return 0
        print("ERR 응답:", json.dumps(res, ensure_ascii=False)[:300])
        return 1

    if thread_id:
        tid, evs = inbox_mod.thread_of(thread_id)
        if not evs:
            print("그 쪽지를 찾지 못했습니다: %s" % thread_id)
            return 2
        print("실 %s · %d건 (원래 말 아래 답장 순서)" % (tid, len(evs)))
        for n, e in enumerate(evs, 1):
            mark = "└" if str(e.get("reply_to") or "").strip() else "●"
            lv = e.get("level") or ("now" if e.get("urgent") else "next")
            print("%s %d. %s [%s] %s: %s" % (
                mark, n, str(e.get("ts") or "")[5:16], lv, e.get("source", ""),
                str(e.get("summary") or "")[:160]))
        return 0

    if readers_id:
        r = inbox_mod.readers(readers_id)
        if not r.get("found"):
            print("그 쪽지를 찾지 못했습니다: %s" % readers_id)
            return 2
        print("쪽지 %s · 받는 사람 %d명" % (readers_id, len(r["targets"])))
        print("  읽음 %d명: %s" % (len(r["read"]), ", ".join(
            "%s(%s)" % (k, str(v)[11:16]) for k, v in r["read"].items()) or "-"))
        if r["unread"]:
            print("  안 읽음 %d명: %s" % (len(r["unread"]), ", ".join(r["unread"])))
        if r["undelivered"]:
            print("  배달 안 됨 %d명: %s" % (len(r["undelivered"]), ", ".join(r["undelivered"])))
        print("  답장 %d건" % len(r["replies"]))
        for e in r["replies"]:
            print("    └ %s %s: %s" % (e.get("id"), e.get("source", ""),
                                       str(e.get("summary") or "")[:120]))
        return 0

    if unread_sum:
        per = inbox_mod.unread_summary()
        if not per:
            print("안 읽은 쪽지 없음")
        else:
            print("안 읽은 쪽지: " + ", ".join(
                "%s %d건" % (k, v) for k, v in sorted(per.items(), key=lambda x: -x[1])))
        return 0

    # 쪽지를 읽는 김에 공지 읽음도 자동 기록한다. 확인 숫자가 안 움직이던 원인.
    try:
        import subprocess as _sp
        _pr = _sp.run([sys.executable, os.path.expanduser("~/.hermes/scripts/broadcast.py"),
                 "poll", "--agent", who], capture_output=True, text=True, timeout=15)
        try:
            _items = (json.loads(_pr.stdout or "{}") or {}).get("items") or []
            for _it in _items:
                print("공지 읽음: %s" % str(_it.get("title") or "")[:80])
        except Exception:
            pass
    except Exception:
        pass
    rows = inbox_mod.read(who, limit=peek, only_unread=unread_only)
    rc = _show(who, rows)
    ids = [r.get("id") for r in rows if r.get("id")]
    if ids:
        st = inbox_mod.mark_read(who, ids)
        print("(읽음 기록 %d건, 누적 %d건)" % (len(ids), len(st)))
    return rc


if __name__ == "__main__":
    sys.exit(main())
