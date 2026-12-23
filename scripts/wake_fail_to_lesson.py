#!/usr/bin/env python3
"""LESSON_LOOP_V1 (261223-56): wake_fail.log 반복 실패(>=2회) -> data/kg.db hive_lessons 후보 자동 승격.
- 0토큰, delete=0(archived=1 상태 전이만), auto_core_edit=0(CORE.md 등 어떤 파일도 자동 수정 안 함)
- 롤백: LESSON_LOOP_V1=0 / 최소반복 LESSON_MIN_REPEAT=2 / TTL LESSON_TTL_DAYS=30
"""
import hashlib, json, os, re, sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

FLAG = os.environ.get("LESSON_LOOP_V1", "1") != "0"
MIN_REPEAT = int(os.environ.get("LESSON_MIN_REPEAT", "2"))
TTL_DAYS = int(os.environ.get("LESSON_TTL_DAYS", "30"))
KST = timezone(timedelta(hours=9))
H = Path(os.environ.get("HERMES_HOME") or ("/home/fred9303/.hermes" if Path("/home/fred9303/.hermes/data/kg.db").is_file() else str(Path.home() / ".hermes")))
WAKE_LOG = H / "state" / "wake_fail.log"
KG = H / "data" / "kg.db"
OUT = H / "state" / "wake_fail_to_lesson.json"
SCOPE = "wake_fail_candidate"

def _norm(v):
    v = re.sub(r"\d+", "N", str(v or "").strip())
    return re.sub(r"\s+", " ", v)[:80]

def extract(path: Path, max_bytes: int = 262144) -> Counter:
    c = Counter()
    if not path.is_file():
        return c
    size = path.stat().st_size
    with open(path, "rb") as fh:
        if size > max_bytes:
            fh.seek(size - max_bytes)
        text = fh.read().decode("utf-8", errors="replace")
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        who, reason = _norm(parts[1]), _norm(parts[2])
        if who and reason and not who.startswith("__test"):
            c[who + "\t" + reason] += 1
    return c

def main() -> int:
    if not FLAG:
        print(json.dumps({"status": "disabled", "flag": "LESSON_LOOP_V1=0"}, ensure_ascii=False))
        return 0
    now = datetime.now(KST)
    now_iso = now.isoformat(timespec="seconds")
    counts = extract(WAKE_LOG)
    promoted = updated = 0
    top = counts.most_common(30)
    con = sqlite3.connect(str(KG), timeout=10.0)
    try:
        con.execute("PRAGMA busy_timeout=5000;")
        for sig, cnt in top:
            if cnt < MIN_REPEAT:
                continue
            row = con.execute("SELECT id, hits FROM hive_lessons WHERE scope=? AND symptom=?", (SCOPE, sig)).fetchone()
            if row:
                con.execute("UPDATE hive_lessons SET hits=?, archived=0, updated_ts=? WHERE id=?",
                            (max(int(row[1] or 0), int(cnt)), now_iso, int(row[0])))
                updated += 1
            else:
                fp = "wf_" + hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]
                con.execute(
                    "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                    (fp, SCOPE, sig, "[후보] 원인 점검 후 수동 승격 필요", "state/wake_fail.log", int(cnt), now_iso))
                promoted += 1
        cutoff = (now - timedelta(days=TTL_DAYS)).isoformat(timespec="seconds")
        cur = con.execute("UPDATE hive_lessons SET archived=1 WHERE scope=? AND archived=0 AND updated_ts < ?", (SCOPE, cutoff))
        expired = cur.rowcount
        con.commit()
        total = con.execute("SELECT COUNT(*) FROM hive_lessons WHERE scope=? AND archived=0", (SCOPE,)).fetchone()[0]
    finally:
        con.close()
    res = {"ts": now_iso, "lines_sig": len(counts), "min_repeat": MIN_REPEAT, "promoted_new": promoted,
           "updated": updated, "expired": expired, "active_candidates": total, "top": top[:5],
           "auto_core_edit": 0, "delete": 0}
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
