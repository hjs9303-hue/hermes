#!/usr/bin/env python3
"""NAS 파일 색인 조회 (읽기 전용).

2026-12-20 (261220-NVME4 keyring_2) 수리:
  예전에는 로컬 NVMe 인덱스가 없을 때 NAS 경로
  '/mnt/nas_10tb/hermes/99_시스템_운영_백업/shared_cache/nas_index.db' 로 폴백했다.
  그 폴더에는 summaries 만 있고 nas_index.db 가 없어서, 폴백이 걸리면
  sqlite3 가 "unable to open database file" 로 죽었다(조용한 고장).
  이제 인덱스는 로컬 NVMe(~ /hot_cache/nas_index.db) 한 곳만 본다.
  파일이 없으면 NAS 로 넘어가지 않고 무엇이 없는지 분명히 알려 준다.
"""
import argparse
import os
import sqlite3
import sys

DB = os.path.expanduser("~/hot_cache/nas_index.db")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keyword", nargs="?", default="")
    ap.add_argument("--ext", default="")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--db", default=DB, help="인덱스 경로 (기본 ~/hot_cache/nas_index.db)")
    args = ap.parse_args()

    db = os.path.expanduser(args.db)
    if not os.path.isfile(db):
        print(
            f"인덱스 파일이 없습니다: {db}\n"
            "야간 색인(nas-indexer.timer, 02:30) 또는 "
            "fast_nas_index.py 를 한 번 돌려 주세요.",
            file=sys.stderr,
        )
        return 2

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    try:
        con.execute("PRAGMA busy_timeout=10000")
        sql, params = "SELECT size, path FROM files WHERE 1=1", []
        if args.keyword:
            sql += " AND (name LIKE ? OR path LIKE ?)"
            params += [f"%{args.keyword}%", f"%{args.keyword}%"]
        if args.ext:
            sql += " AND ext = ?"
            params.append(args.ext.lower().lstrip("."))
        sql += " ORDER BY mtime DESC LIMIT ?"
        params.append(args.limit)
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()

    for sz, p in rows:
        print(f"{(sz or 0) / 1048576:7.2f}MB | {p}")
    print("HITS:", len(rows))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
