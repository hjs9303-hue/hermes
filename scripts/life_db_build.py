#!/usr/bin/env python3
"""life_db_build.py — 생활앱 항목을 SQLite(life_items.db)로 옮긴다 (261217-DB06).

원본: dashboard/data/life_items.json  (items: family/ home/ money/ yuju 탭)
대상: dashboard/life_items.db  (표 life_items)
--check: 건수 대조. --sync: JSON -> DB 덮어쓰기.
"""
import json, sqlite3, sys, time
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
SRC = DASH / "data" / "life_items.json"
DB = DASH / "life_items.db"

COLS = ("id", "tab", "title", "date", "who", "note", "done", "done_at", "created", "cat",
        "protein", "kind", "amount", "day", "height_cm", "weight_kg", "photo")

def _load_json():
    try:
        d = json.loads(SRC.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"items": [], "updated": None}

def _row(it):
    out = []
    for c in COLS:
        v = it.get(c)
        if c == "done":
            v = 1 if v else 0
        out.append(v)
    return out

def build(check=False):
    doc = _load_json()
    conn = sqlite3.connect(DB, timeout=15)
    conn.execute("CREATE TABLE IF NOT EXISTS life_items (id TEXT PRIMARY KEY, tab TEXT, title TEXT, date TEXT, who TEXT, note TEXT, done INTEGER, done_at TEXT, created TEXT, cat TEXT, protein INTEGER, kind TEXT, amount INTEGER, day INTEGER, height_cm REAL, weight_kg REAL, photo TEXT)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_life_date ON life_items(date)")
    conn.execute("DELETE FROM life_items")
    for it in doc.get("items") or []:
        if not isinstance(it, dict): continue
        conn.execute("INSERT OR REPLACE INTO life_items VALUES (%s)" % ",".join("?"*len(COLS)), _row(it))
    conn.commit()
    n = conn.execute("SELECT count(*) FROM life_items").fetchone()[0]
    conn.close()
    if check:
        ok = n == len(doc.get("items") or [])
        print("VERDICT", "OK" if ok else "FAIL", json.dumps({"db": n, "json": len(doc.get("items") or [])}, ensure_ascii=False))
        return 0 if ok else 1
    print(json.dumps({"items": n, "db": str(DB), "bytes": DB.stat().st_size}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(build(check="--check" in sys.argv))
