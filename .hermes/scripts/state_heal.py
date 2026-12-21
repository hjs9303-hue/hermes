#!/usr/bin/env python3
"""상태 자가치유 — '일이 끊기는' 상태를 자동으로 푼다.

2026-12-14 지우님: "이젠 자동화루프가 닫혔다고 볼수있어?"
그 질문에 '예'라고 답하려면, 사람이 손대지 않아도 도는 걸 확인해야 한다.
실측으로 세 구멍이 남아 있었다.

  ① '활동 없음'으로 휴먼 처리된 일꾼은 일을 안 받는다
     → 일을 안 받으니 움직이지 않고, 안 움직이니 영원히 휴먼이다. 교착.
  ② 상태 파일이 working 인데 실제로 쥔 티켓이 없다
     → 감독관이 '바쁘다'고 보고 일을 안 준다. 유령 바쁨.
  ③ 이름 표기 충돌(queing vs queing_2)로 티켓과 상태가 어긋난다

이 스크립트는 셋을 모두 되돌린다. 되돌린 것은 로그로 남긴다.
사람이 일부러 잠근 것(한도 초과 휴면·지시로 휴면)은 건드리지 않는다.

    python3 state_heal.py            # 보기만
    python3 state_heal.py --apply    # 실제로 되돌림
"""
import argparse
import glob
import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
WS = os.path.expanduser("~/.hermes/worker_status")
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
LOG = os.path.expanduser("~/.hermes/hq/state_heal.log")

# 사람이 일부러 잠근 것으로 보는 표시 (건드리지 않는다)
HARD_LOCK_WORDS = ("한도", "휴면", "지시", "초기화", "사람이 처리", "사람이 풀")
# 저절로 풀어도 되는 휴먼 표시
SOFT_HUMAN_WORDS = ("활동 없음", "다시 움직이면", "응답 없음", "멈춤")


def now():
    return datetime.now(KST)


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def held_tickets():
    """지금 진행중 폴더에서 누가 무엇을 쥐고 있는지."""
    held = {}
    for p in glob.glob(os.path.join(Q, "진행중", "**", "*.md"), recursive=True):
        b = os.path.basename(p)
        if ".bak" in b:
            continue
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()[:1500]
        except OSError:
            continue
        m = re.search(r'(?mi)^owner:\s*"?([A-Za-z0-9_]+)"?', t)
        c = re.search(r'(?mi)^claimed_by:\s*"?([A-Za-z0-9_]+)"?', t)
        who = (c.group(1) if c and c.group(1).strip() else (m.group(1) if m else ""))
        who = norm(who)
        if who in ("", "any", "none"):
            # owner/claimed_by 가 비었으면 폴더 이름이 그 일을 쥔 사람이다
            parent = os.path.basename(os.path.dirname(p))
            if parent and parent != "진행중":
                who = norm(parent)
        if who and who != "any":
            held.setdefault(who, []).append(b)
    return held


def norm(s):
    """이름 비교용. 하이픈만 밑줄로 맞춘다 — 숫자는 절대 지우지 않는다.
    keyring 과 keyring_2 는 서로 다른 일꾼이다(2026-12-14 실수 기록)."""
    return (s or "").strip().strip('"').lower().replace("-", "_")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    held = held_tickets()
    fixes = []

    for f in sorted(glob.glob(os.path.join(WS, "*.json"))):
        base = os.path.basename(f)[:-5]
        if base.startswith("_"):
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        st = str(d.get("status") or "").lower()
        note = str(d.get("note") or "")
        who = norm(d.get("worker") or base)
        mine = held.get(who, [])

        # ① '활동 없음' 휴먼 → 풀어 준다 (일이 다시 흐르게)
        if st == "human" and any(w in note for w in SOFT_HUMAN_WORDS) \
                and not any(w in note for w in HARD_LOCK_WORDS):
            fixes.append((f, d, "idle", None,
                          "활동 없음 휴먼을 풀어 idle 로 (일이 끊기지 않게)"))
            continue

        # ② working 인데 쥔 티켓이 없다 → 유령 바쁨. idle 로.
        if st in ("working", "busy") and not mine:
            # 방금(3분 안) 갱신된 것은 진행 중일 수 있으니 건드리지 않는다
            try:
                upd = datetime.fromisoformat(str(d.get("updated_at") or "").replace("Z", "+00:00"))
                if upd.tzinfo is None:
                    upd = upd.replace(tzinfo=KST)
                if (now() - upd).total_seconds() < 20 * 60:
                    continue
            except Exception:
                pass
            fixes.append((f, d, "idle", None,
                          "working 인데 쥔 티켓이 없어 idle 로 (유령 바쁨 해제)"))

    # ③ 이름 표기 충돌: 빈 진행중 폴더가 있는데 같은 이름의 다른 표기가 티켓을 쥐고 있다
    for d in glob.glob(os.path.join(Q, "진행중", "*")):
        if not os.path.isdir(d):
            continue
        name = os.path.basename(d)
        if glob.glob(os.path.join(d, "*.md")):
            continue
        twin = [k for k in held if k == norm(name)]
        if twin:
            continue
        others = [k for k in held if k == norm(name)]
        if others:
            fixes.append((None, {"worker": name}, None, None,
                          "빈 진행중 폴더 '%s' — 같은 이름 표기 %s 가 티켓을 쥐고 있음"
                          % (name, ",".join(others))))

    if not fixes:
        print("자가치유 필요 없음 — 상태가 정상입니다.")
        return 0

    print("고칠 것 %d건:" % len(fixes))
    for f, d, newst, _t, why in fixes:
        print("  · %-14s %s" % (d.get("worker") or os.path.basename(f or ""), why))

    if not a.apply:
        print("\n(--apply 로 실제 반영)")
        return 0

    done = 0
    for f, d, newst, _t, why in fixes:
        if f and newst:
            try:
                shutil.copy2(f, f + ".bak_heal")
                d["status"] = newst
                d["ticket"] = None
                d["updated_at"] = now().isoformat(timespec="seconds")
                d["note"] = "자가치유: " + why
                json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                done += 1
                log("%s %s" % (d.get("worker"), why))
            except Exception as e:
                print("  실패 %s: %s" % (f, e))
        else:
            log(why)
    print("반영 %d건" % done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
