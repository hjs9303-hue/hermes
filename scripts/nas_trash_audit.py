#!/usr/bin/env python3
import os, sqlite3, time
DB = "/home/fred9303/hot_cache/nas_index.db"
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/NAS_용량감사.md"
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    lines = [f"# NAS 주간 용량 감사 ({time.strftime('%Y-%m-%d %H:%M')})\n"]
    if os.path.exists(DB):
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
        old = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE path LIKE '%99_구판%'").fetchone()
        big = con.execute("SELECT size, path FROM files ORDER BY size DESC LIMIT 15").fetchall()
        lines.append(f"- `99_구판` 누적: {old[0]}개 / {old[1]/1073741824:.2f} GB\n")
        lines.append("## 대용량 Top 15")
        for sz, fp in big:
            lines.append(f"- {sz/1048576:.1f} MB | `{fp}`")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write("\n".join(lines))
    print("AUDIT_WRITTEN:", OUT)
if __name__ == "__main__": main()
