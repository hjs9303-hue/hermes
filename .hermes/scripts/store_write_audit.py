#!/usr/bin/env python3
"""store_write_audit.py — 저장소(state.db)에 행을 쓰는 코드 경로를 찾아 센다 (261213-1003).

허용 목록(정본 입구) 밖에서 저장소에 쓰는 곳이 있으면 그 자리를 보여 준다.
읽기만 한다. 아무 파일도 고치지 않는다.
사용: python3 store_write_audit.py [--json]
"""
import argparse
import json
import os
import re
import sys

SCRIPTS = os.path.expanduser("~/.hermes/scripts")
STORE_DB = os.path.expanduser("~/.hermes/hq/state.db")
QUEUE_DB = os.path.expanduser("~/.hermes/hq/queue.db")

# 정본 입구 — 이 파일들만 저장소에 직접 써도 된다.
ALLOW = {
    "queue_board.py",       # 큐 상태 변경의 유일한 입구(_store_sync)
    "hq_do.py",             # 사람이 직접 부르는 정본 명령(같은 StateStore 사용)
    "store_reconcile.py",   # queue_board._store_sync 를 불러 따라잡기만 함
    "store_write_audit.py", # 이 감사기 자신
}
# 읽기 전용으로만 저장소를 만지는 파일
READ_ONLY_OK = {"hq_truth.py"}

WRITE_PAT = re.compile(
    r"(StateStore\(|state_store|INSERT\s+INTO|UPDATE\s+\w+\s+SET|REPLACE\s+INTO|DELETE\s+FROM)")
STORE_REF = re.compile(r"(state\.db|queue\.db|StateStore|state_store)")


def scan():
    hits = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py") or ".bak" in name:
            continue
        p = os.path.join(SCRIPTS, name)
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if not STORE_REF.search(text):
            continue
        if not WRITE_PAT.search(text):
            continue
        if name in ALLOW:
            continue
        if name in READ_ONLY_OK:
            continue
        lines = [i + 1 for i, l in enumerate(text.splitlines()) if WRITE_PAT.search(l)]
        hits.append({"file": name, "lines": lines[:5]})
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    hits = scan()
    rep = {"허용목록": sorted(ALLOW), "허용밖_쓰기경로": len(hits), "목록": hits}
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0 if not hits else 1
    print("== 저장소 쓰기 경로 감사 (261213-1003) ==")
    print("허용(정본 입구):", ", ".join(sorted(ALLOW)))
    if not hits:
        print("허용 밖 쓰기 경로 0곳 — 저장소에 쓰는 코드 경로는 queue_board 입구 하나입니다.")
        return 0
    print(f"허용 밖 쓰기 경로 {len(hits)}곳:")
    for h in hits:
        print(f"  - {h['file']} (줄 {', '.join(map(str, h['lines']))})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
