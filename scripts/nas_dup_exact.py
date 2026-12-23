#!/usr/bin/env python3
import hashlib, os, sqlite3, time
DB = "/home/fred9303/hot_cache/nas_index.db"
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/NAS_중복파일목록.md"
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    if not os.path.exists(DB): print("NO_DB"); return
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
    rows = con.execute("SELECT size, COUNT(*) c, GROUP_CONCAT(path, ' || ') FROM files WHERE size > 10485760 GROUP BY size, name HAVING c > 1 ORDER BY size*c DESC LIMIT 30").fetchall()
    lines = [f"# NAS 대용량 동일명·동일크기 중복 후보 ({time.strftime('%Y-%m-%d %H:%M')})\n"]
    for sz, cnt, paths in rows:
        lines.append(f"- **{sz/1048576:.1f} MB × {cnt}개**: `{paths[:240]}`")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write("\n".join(lines))
    print(f"DUP_CANDIDATES={len(rows)} out={OUT}")
if __name__ == "__main__": main()
