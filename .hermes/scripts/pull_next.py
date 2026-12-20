#!/usr/bin/env python3
"""일꾼이 '깨어나면 한 번' 부르는 밀기 확인 — 붙이기 가장 쉬운 형태.

왜: 일꾼들은 크론·자체 루프로 깨어난다. 그 실행 방식을 바꾸지 않고도
    "깨어난 즉시 밀기를 확인"하게 하면 9분 기다림이 사라진다.

쓰는 법 (일꾼 스크립트 맨 앞에 한 줄):
    python3 ~/.hermes/scripts/pull_next.py --who keyring_3
    python3 ~/.hermes/scripts/pull_next.py --who keyring_3 --json
    python3 ~/.hermes/scripts/pull_next.py --who keyring_3 --claim   # 바로 선점까지

동작:
  1. 레디스 밀기 줄(q:dispatch:<이름>)에서 티켓을 꺼낸다.
  2. 그 티켓이 아직 대기 중이고 내 것(또는 any)인지 확인한다.
  3. 유효하면 알려준다(--claim 이면 queue_board.py 로 선점까지).
  4. 밀기가 없으면 그냥 종료(0). 일꾼은 평소처럼 진행하면 된다.

절대 하지 않는 것:
  - 파일 대기열을 옮기지 않는다(--claim 일 때 기존 queue_board.py 가 한다).
  - 남의 티켓을 가로채지 않는다(내 것 또는 any 만).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path("/home/fred9303/.hermes/scripts")
ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")


def redis(args, timeout=5):
    try:
        r = subprocess.run(["redis-cli"] + args, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip()
    except Exception:
        return ""


def pop_dispatch(who):
    """내 밀기 줄에서 하나 꺼낸다."""
    return redis(["LPOP", f"q:dispatch:{who}"])


def ticket_state(tid):
    """티켓이 대기 중인지, 누구 것인지 돌려준다."""
    hits = list((ROOT / "대기").glob(f"*{tid}*.md")) + list((ROOT / "보조").glob(f"*{tid}*.md"))
    if not hits:
        return None
    p = hits[0]
    owner = ""
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
        for line in text.split("\n")[:15]:
            if line.startswith("owner:"):
                owner = line.split(":", 1)[1].strip().strip('"').strip("'")
                break
    except Exception:
        pass
    return {"id": tid, "file": p.name, "owner": owner}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", required=True)
    ap.add_argument("--claim", action="store_true", help="유효하면 바로 선점까지")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    who = a.who.strip().lower()

    # 밀기가 없으면 조용히 끝낸다
    if not redis(["LLEN", f"q:dispatch:{who}"]).isdigit():
        if a.json:
            print(json.dumps({"ok": True, "ticket": None, "reason": "redis 없음"}))
        return 0

    tried = 0
    while tried < 5:
        tid = pop_dispatch(who)
        if not tid:
            if a.json:
                print(json.dumps({"ok": True, "ticket": None, "reason": "밀기 없음"}, ensure_ascii=False))
            return 0
        tried += 1
        st = ticket_state(tid)
        if st is None:
            continue                                  # 이미 잡혔거나 사라짐 → 다음 것
        if st["owner"] and st["owner"].lower() not in (who, "any"):
            continue                                  # 남의 티켓 → 건드리지 않음
        # 유효한 내 티켓
        if a.claim:
            r = subprocess.run([sys.executable, str(SCRIPTS / "queue_board.py"),
                                "claim", "--id", tid, "--who", who],
                               capture_output=True, text=True, timeout=60)
            out = (r.stdout or "").strip()
            ok = out.startswith("CLAIMED")
            if a.json:
                print(json.dumps({"ok": ok, "ticket": tid, "claim": out}, ensure_ascii=False))
            else:
                print(f"{'선점 완료' if ok else '선점 못함'}: {tid}")
                if not ok:
                    print(f"  {out[:160]}")
            return 0 if ok else 3
        if a.json:
            print(json.dumps({"ok": True, "ticket": tid, "file": st["file"], "owner": st["owner"]},
                             ensure_ascii=False))
        else:
            print(tid)
        return 0

    if a.json:
        print(json.dumps({"ok": True, "ticket": None, "reason": "유효한 밀기 없음"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
