#!/usr/bin/env python3
"""261215-04 확인 명령 — 쪽지 답장 이어붙이기·읽음 표시·전체 주소가 실제로 동작하는가.

  python3 ~/.hermes/scripts/inbox_thread_read_ok.py
  → 통과면 "VERDICT OK" 와 함께 rc=0, 아니면 rc=1.

시험 쪽지는 끝나고 지운다(팀 쪽지함을 오염시키지 않는다).
"""
import json
import os
import subprocess
import sys
import urllib.request

sys.path.insert(0, "/home/fred9303")
try:
    from bridge_modules import inbox_mod, team_roster
except Exception as e:
    print("FAIL import:", e)
    sys.exit(1)

EV = "http://127.0.0.1:8090/events"
REPLY = "http://127.0.0.1:8090/events/reply"
TOK = "/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret"
INBOX = "/home/fred9303/.hermes/inbox"
EVENTS = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
SCRIPTS = "/home/fred9303/.hermes/scripts"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, bool(cond)))
    print("  [%s] %s %s" % ("OK" if cond else "FAIL", name, detail))
    return bool(cond)


def post(url, payload):
    tk = open(TOK).read().strip()
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + tk, "X-Factory-Token": tk})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode() or "{}")


def lines_of(name):
    try:
        return open(os.path.join(INBOX, name), encoding="utf-8").read().splitlines()
    except OSError:
        return []


def main():
    print("== 1) 주소 풀이 ==")
    check("expand('all') 전체", len(team_roster.expand("all")[1]) >= 20)
    check("expand('전체') 전체", len(team_roster.expand("전체")[1]) >= 20)
    check("expand('any') 전체", len(team_roster.expand("any")[1]) >= 20)
    check("expand('실행팀')", len(team_roster.expand("실행팀")[1]) == 7)
    check("쉼표 다중 주소",
          sorted(team_roster.expand("keyring_3,keyring_4")[1]) == ["keyring_3", "keyring_4"])

    ids = set()
    print("== 2) to:'all' 이 개인 받은편지함으로 ==")
    a = post(EV, {"source": "hermes", "to": "all",
                  "summary": "[확인 261215-04] 전체 주소", "level": "next"})
    ids.add(a.get("id"))
    got = [n[:-6] for n in os.listdir(INBOX)
           if n.endswith(".jsonl") and n != "all.jsonl"
           and any(a.get("id") in l for l in lines_of(n))]
    in_all = [l for l in lines_of("all.jsonl") if a.get("id") in l]
    check("개인 받은편지함 배달", len(got) >= 18, "%d명" % len(got))
    check("all.jsonl 로 새지 않음", not in_all)

    print("== 3) 읽음 표시 ==")
    b = post(EV, {"source": "hermes", "to": "keyring_3",
                  "summary": "[확인 261215-04] 읽음 표시", "level": "next"})
    ids.add(b.get("id"))
    before = inbox_mod.readers(b.get("id"))
    # unread/undelivered 는 '사람 이름' 목록이다(이벤트 id 가 아니다).
    check("읽기 전 keyring_3 안 읽음", "keyring_3" in before["unread"])
    subprocess.run(["python3", SCRIPTS + "/inbox.py", "keyring_3", "--peek", "20"],
                   capture_output=True, text=True, timeout=60)
    after = inbox_mod.readers(b.get("id"))
    check("읽은 뒤 keyring_3 읽음 기록", "keyring_3" in after["read"],
          after["read"].get("keyring_3", ""))

    print("== 4) 답장 이어붙이기 ==")
    c = post(REPLY, {"source": "keyring_3", "reply_to": b.get("id"),
                     "summary": "[확인 261215-04] 답장", "level": "next"})
    ids.add(c.get("id"))
    tid, rows = inbox_mod.thread_of(b.get("id"))
    check("같은 실", c.get("thread_id") == b.get("thread_id"), str(tid))
    check("원래 말 + 답장 2건", len(rows) == 2, "%d건" % len(rows))
    check("readers 에 답장 표시", len(inbox_mod.replies_of(b.get("id"))) == 1)

    print("== 5) 안 읽은 현황 ==")
    per = inbox_mod.unread_summary()
    check("사람별 안 읽은 집계", isinstance(per, dict) and len(per) > 0, "%d명" % len(per))

    print("== 6) 정리 ==")
    ids = {i for i in ids if i}
    for name in os.listdir(INBOX):
        p = os.path.join(INBOX, name)
        if name.endswith(".jsonl"):
            ls = lines_of(name)
            keep = [l for l in ls if not any(i in l for i in ids)]
            if len(keep) != len(ls):
                open(p, "w", encoding="utf-8").write("\n".join(keep) + ("\n" if keep else ""))
        elif name.endswith(".read.json"):
            try:
                d = json.load(open(p, encoding="utf-8"))
            except Exception:
                continue
            hit = [i for i in ids if i in d]
            if hit:
                for i in hit:
                    d.pop(i, None)
                json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    try:
        ls = open(EVENTS, encoding="utf-8").read().splitlines()
        keep = [l for l in ls if not any(i in l for i in ids)]
        if len(keep) != len(ls):
            open(EVENTS, "w", encoding="utf-8").write("\n".join(keep) + "\n")
    except OSError:
        pass
    left = [n for n in os.listdir(INBOX)
            if any(i in open(os.path.join(INBOX, n), encoding="utf-8",
                             errors="replace").read() for i in ids)]
    print("  남은 흔적:", left or "없음")

    bad = [n for n, ok in CHECKS if not ok]
    print("VERDICT", "OK" if not bad else "FAIL " + ", ".join(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
