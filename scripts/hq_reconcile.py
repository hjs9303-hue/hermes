#!/usr/bin/env python3
"""저장소(hq/state.db)를 파일 정본에 맞춘다.

5434 실행 원장의 원칙을 그대로 가져왔다:
  파일이 정본이고, DB는 그 사본이다. 사본이 어긋나면 파일에서 다시 재생(replay)한다.
  다만 파일을 DB에 맞춰 옮기지는 않는다 — DB만 고친다.

    python3 hq_reconcile.py            # 무엇이 어긋났는지 보기만
    python3 hq_reconcile.py --apply    # 저장소를 파일에 맞춤
"""
import argparse
import glob
import json
import os
import re
import sqlite3
import sys

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
DB = os.path.expanduser("~/.hermes/hq/state.db")
MAP = {"대기": "대기", "진행중": "진행", "완료": "완료", "보류": "보류", "취소": "반납"}


def scan_files():
    """폴더별 티켓 id 를 모은다. 같은 id가 여러 곳이면 살아 있는 쪽이 이긴다."""
    found = {}
    # 낮은 우선순위부터 넣고 높은 우선순위가 덮는다.
    for folder, state in (("취소", "반납"), ("완료", "완료"), ("보류", "보류"), ("대기", "대기")):
        _paths = list(glob.glob(os.path.join(QUEUE, folder, "*.md")))
        if folder == "보류":
            for _hsub in ("입구우회", "선행대기", "투자"):
                _paths.extend(glob.glob(os.path.join(QUEUE, folder, _hsub, "*.md")))
        for p in _paths:
            if ".bak" not in os.path.basename(p):
                found[canonical(ticket_id(p))] = state
    for p in glob.glob(os.path.join(QUEUE, "진행중", "*", "*.md")):
        if ".bak" not in os.path.basename(p):
            found[canonical(ticket_id(p))] = "진행"
    return found


def ticket_id(path):
    # 파일 이름보다 티켓이 스스로 적은 id를 먼저 믿는다.
    try:
        head = open(path, encoding="utf-8", errors="replace").read(1200)
        m = re.search(r"^id:\s*\"?([^\"\n]+)\"?\s*$", head, re.M)
        if m:
            tid = m.group(1).strip()
            n = re.search(r"(\d{6}-\d+)", tid)
            return n.group(1) if n else tid
    except Exception:
        pass
    b = os.path.basename(path)
    if b.endswith(".md"):
        b = b[:-3]
    m = re.match(r"^(?:auto_)?(\d{6}-\d+)", b)
    return m.group(1) if m else b


def canonical(tid):
    tid = str(tid or "").strip()
    m = re.search(r"(\d{6}-\d+)", tid)
    if m:
        return m.group(1)
    m = re.match(r"^(?:auto_)?(AP\d+)", tid)
    if m:
        return m.group(1)
    m = re.match(r"^(?:auto_)?((?:qa|dash)_261214_[A-Za-z0-9_]+)", tid)
    if m:
        # 파일 이름 뒤 한글 제목은 id가 아니다. 알려진 영문 부분까지만 쓴다.
        x = m.group(1)
        for known in ("qa_261214_core_and_queue", "dash_261214_worker_filter_tabs"):
            if x.startswith(known):
                return known
        return x
    return tid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    files = scan_files()
    c = sqlite3.connect(DB, timeout=15)
    rows = c.execute("SELECT id, state FROM tickets").fetchall()
    # DB에는 파일 이름 전체가, 파일에는 짧은 id가 들어간 경우가 있어 같은 규칙으로 맞춘다.
    db = {}
    db_actual = {}
    for rid, state in rows:
        key = canonical(rid)
        # 짧은 정본 id 행을 우선한다.
        if key not in db or rid == key:
            db[key] = state
            db_actual[key] = rid

    ghost = [db_actual[i] for i in db if i not in files]  # DB에만 있음(유령)
    missing = [i for i in files if i not in db]          # 파일에만 있음
    differ = [(db_actual[i], db[i], files[i]) for i in files if i in db and db[i] != files[i]]

    print(json.dumps({
        "files_total": len(files),
        "db_total": len(db),
        "ghost_in_db": len(ghost),
        "missing_in_db": len(missing),
        "state_differs": len(differ),
        "sample_ghost": ghost[:5],
        "sample_missing": missing[:5],
        "sample_differ": differ[:5],
    }, ensure_ascii=False, indent=1))

    if not a.apply:
        print("\n보기만 했습니다. 실제로 맞추려면 --apply")
        return 0

    fixed = 0
    # 1) 유령: 파일에 없는 티켓은 저장소에서 지운다
    for i in ghost:
        c.execute("DELETE FROM tickets WHERE id=?", (i,))
        c.execute("DELETE FROM events WHERE ticket_id=?", (i,))
        fixed += 1
    # 2) 상태 어긋남: 파일 쪽으로 고친다
    for i, cur, want in differ:
        c.execute("UPDATE tickets SET state=? WHERE id=?", (want, i))
        fixed += 1
    # 3) 파일에만 있는 것: 새로 넣는다(종류는 문서로 두고, 게이트가 나중에 고친다)
    for i in missing:
        try:
            c.execute("INSERT INTO tickets(id, title, kind, state, owner, created_at, updated_at) "
                      "VALUES(?,?,?,?,?,strftime('%s','now'),strftime('%s','now'))",
                      (i, i, "운영", files[i], ""))
            fixed += 1
        except Exception:
            pass
    c.commit()
    print(json.dumps({"ok": True, "fixed": fixed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
