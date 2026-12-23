#!/usr/bin/env python3
"""0-token SQLite PRAGMA data_version change detector (EFF-002)."""
import json, sqlite3, sys

def get_data_version(db_path: str) -> int:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    try:
        return int(con.execute("PRAGMA data_version;").fetchone()[0])
    finally:
        con.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: sqlite_version_watch.py <db_path>", file=sys.stderr)
        sys.exit(2)
    dv = get_data_version(sys.argv[1])
    print(json.dumps({"db": sys.argv[1], "data_version": dv}))
