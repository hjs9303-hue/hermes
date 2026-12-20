#!/usr/bin/env python3
"""조사기록 승격 구조 — 5435 의 raw→saved→verified 를 우리 구조에 맞게.

5435 concepts 는 current_status(raw/saved/active/verified) + promotion_decision 으로
지식을 승격시킨다. 그 뼈대만 가져와 qlog 에 붙인다. 다른 테이블·DB 는 건드리지 않는다.

  raw      방금 남긴 기록. 아직 아무도 안 써 봤다.
  saved    근거(evidence 경로)가 실존한다. 최소한 확인 가능한 기록.
  verified 두 번 이상 다시 쓰였고(uses>=2) 낡지 않았다. 실제로 도움된 기록.

    python3 qlog_promote.py            # 승격 후보 보기만
    python3 qlog_promote.py --apply    # 실제로 승격
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

DB = os.path.expanduser("~/.hermes/investigation_log.db")
KST = timezone(timedelta(hours=9))

NATURES = ("실전경험", "규칙", "사례", "시험지식", "환경")
STATUS_KR = {"raw": "새 기록", "saved": "확인됨", "verified": "검증됨"}


def connect():
    c = sqlite3.connect(DB, timeout=20)
    cols = {r[1] for r in c.execute("PRAGMA table_info(entries)")}
    if "status" not in cols:
        c.execute("ALTER TABLE entries ADD COLUMN status TEXT DEFAULT 'raw'")
    if "nature" not in cols:
        c.execute("ALTER TABLE entries ADD COLUMN nature TEXT DEFAULT ''")
    if "promoted_at" not in cols:
        c.execute("ALTER TABLE entries ADD COLUMN promoted_at TEXT DEFAULT ''")
    c.execute("UPDATE entries SET status='raw' WHERE status IS NULL OR status=''")
    c.commit()
    return c


def evidence_alive(ev):
    """근거 경로가 실존하는지. 쉼표로 여럿이면 하나라도 있으면 참."""
    if not ev or not ev.strip():
        return False
    parts = [p.strip() for p in ev.split(",") if p.strip()]
    for p in parts:
        if os.path.exists(os.path.expanduser(p)):
            return True
        # 파일명만 적힌 경우 스크립트 폴더에서 찾아본다
        cand = os.path.join(os.path.expanduser("~/.hermes/scripts"), os.path.basename(p))
        if os.path.exists(cand):
            return True
    return False


def candidates(c):
    rows = c.execute(
        "SELECT id, question, answer, evidence, uses, status, created, ttl_days FROM entries"
    ).fetchall()
    now = datetime.now(KST)
    to_saved, to_verified, demote = [], [], []
    for rid, q, a, ev, uses, st, created, ttl in rows:
        uses = uses or 0
        ttl = ttl or 180
        try:
            age = (now - datetime.strptime(created, "%Y-%m-%d %H:%M").replace(tzinfo=KST)).days
        except Exception:
            age = 0
        fresh = age <= ttl
        alive = evidence_alive(ev)
        if st == "raw" and alive:
            to_saved.append((rid, q, ev))
        elif st == "saved" and uses >= 2 and fresh:
            to_verified.append((rid, q, uses))
        elif st in ("saved", "verified") and not fresh:
            demote.append((rid, q, age, ttl))
    return to_saved, to_verified, demote


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    c = connect()
    to_saved, to_verified, demote = candidates(c)

    counts = {STATUS_KR.get(k, k): v for k, v in
              c.execute("SELECT status, count(*) FROM entries GROUP BY status").fetchall()}
    print(json.dumps({
        "status_counts": counts,
        "새기록→확인됨": len(to_saved),
        "확인됨→검증됨": len(to_verified),
        "낡아서 되돌림": len(demote),
        "sample_saved": [{"id": r[0], "q": r[1][:60]} for r in to_saved[:3]],
        "sample_verified": [{"id": r[0], "q": r[1][:60], "uses": r[2]} for r in to_verified[:3]],
    }, ensure_ascii=False, indent=1))

    if not a.apply:
        print("\n보기만 했습니다. 실제로 승격하려면 --apply")
        return 0

    ts = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    n = 0
    for rid, _, _ in to_saved:
        c.execute("UPDATE entries SET status='saved', promoted_at=? WHERE id=?", (ts, rid))
        n += 1
    for rid, _, _ in to_verified:
        c.execute("UPDATE entries SET status='verified', promoted_at=? WHERE id=?", (ts, rid))
        n += 1
    # 낡은 기록은 raw 로 되돌린다(다시 확인받게)
    for rid, _, _, _ in demote:
        c.execute("UPDATE entries SET status='raw', promoted_at=? WHERE id=?", (ts, rid))
        n += 1
    c.commit()
    print(json.dumps({"ok": True, "changed": n}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
