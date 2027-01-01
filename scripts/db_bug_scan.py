#!/usr/bin/env python3
"""0-token DB health scanner registered in state/scan_registry.json.
Checks: SQLite NON_WAL, EMPTY_DB (0 tables), PostgreSQL 5434/5435 reachability, BIG_JSON (>30MB).
"""
import json, os, pathlib, socket, sqlite3, sys

H = pathlib.Path.home() / ".hermes"
non_wal, empty_db, big_json = [], [], []
total_db = 0

for sub in ("data", "state"):
    d = H / sub
    if not d.exists():
        continue
    for p in sorted(d.glob("*.db")):
        if not p.is_file():
            continue
        total_db += 1
        try:
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
            jm = con.execute("PRAGMA journal_mode").fetchone()[0]
            tbls = con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            con.close()
            if tbls == 0:
                empty_db.append(str(p.relative_to(H)))
            elif jm.lower() != "wal" and p.stat().st_size >= 256 * 1024:
                non_wal.append(f"{p.relative_to(H)}({jm})")
        except Exception as e:
            non_wal.append(f"{p.relative_to(H)}(ERR:{str(e)[:20]})")
    for p in sorted(d.glob("*.json")):
        if p.is_file() and p.stat().st_size >= 30 * 1024 * 1024:
            big_json.append(f"{p.relative_to(H)}({round(p.stat().st_size/1048576,1)}MB)")

pg = {}
for port in (5434, 5435):
    s = socket.socket()
    s.settimeout(1.5)
    try:
        pg[str(port)] = (s.connect_ex(("127.0.0.1", port)) == 0)
    except Exception:
        pg[str(port)] = False
    finally:
        s.close()

# 261231-786 check2 honesty: hits/NOT_SEEN must not fake-pass rc0 (rollback DB_BUG_SCAN_HONEST_V1=0)
_honest = os.getenv("DB_BUG_SCAN_HONEST_V1", "1").strip() != "0"
_pg_down = [k for k, v in pg.items() if not v]
_hits = len(non_wal) + len(empty_db) + len(big_json) + len(_pg_down)
_status = "NOT_SEEN" if total_db == 0 else ("HITS" if _hits else "OK")
print(json.dumps({
    "ok": _status == "OK",
    "status": _status,
    "hits": _hits,
    "total_db": total_db,
    "active_non_wal": non_wal,
    "empty_db": empty_db,
    "big_json_30mb": big_json,
    "pg_ports": pg,
    "pg_down": _pg_down,
}, ensure_ascii=False))
if _honest and _status != "OK":
    sys.exit(2 if _status == "NOT_SEEN" else 1)
