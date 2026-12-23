#!/usr/bin/env python3
"""0-token DB health scanner registered in state/scan_registry.json.
Checks: SQLite NON_WAL, EMPTY_DB (0 tables), PostgreSQL 5434/5435 reachability, BIG_JSON (>30MB).
"""
import json, pathlib, socket, sqlite3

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

print(json.dumps({
    "total_db": total_db,
    "active_non_wal": non_wal,
    "empty_db": empty_db,
    "big_json_30mb": big_json,
    "pg_ports": pg,
}, ensure_ascii=False))
