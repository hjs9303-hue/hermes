#!/usr/bin/env python3
"""weekly_bak_log_clean.py — 30일 지난 .bak / 임시 로그를 안전하게 아카이브하는 주간 정리기.

만든 곳: keyring_2 / 티켓 261212-101 (2026-12-12)

안전 원칙
  * 기본은 dry-run. 실제 이동은 --apply 를 줘야 한다.
  * 삭제하지 않는다. `~/.hermes/trash_bak_archive/<YYYYMMDD>/<원래경로>` 로 옮겨 되돌릴 수 있게 한다.
  * 허용된 뿌리 디렉터리 화이트리스트 안에서만 본다.
  * `인우` 가 들어간 경로, `flag` 가 들어간 경로, .git / node_modules / venvs / site-packages 는 절대 건드리지 않는다.
  * 현재 서비스가 쓰는 로그(최근 30일 안에 수정된 것)는 후보에서 빠진다.
  * 이동 후보는 .bak* / .tmp / .log 확장자로 한정한다. 그 외 파일은 손대지 않는다.

사용
  python3 weekly_bak_log_clean.py            # 점검만 (보고서 JSON 출력)
  python3 weekly_bak_log_clean.py --apply    # 실제 아카이브 이동
  python3 weekly_bak_log_clean.py --days 30 --json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

HOME = Path("/home/fred9303")
ARCHIVE_ROOT = HOME / ".hermes" / "trash_bak_archive"

# 이 뿌리들 안에서만 본다. (maxdepth 로 깊이를 제한한다)
ROOTS = [
    (HOME, 1),
    (HOME / ".hermes" / "scripts", 1),
    (HOME / ".hermes" / "services" / "runtime" / "dashboard", 1),
    (HOME / "work_staging", 1),
    (HOME / ".hermes" / "logs", 2),
]

BLOCK_WORDS = ("인우", "flag", "node_modules", ".git", "venvs", "site-packages",
               "trash_bak_archive", "_bak_archive")
SUFFIXES = (".bak", ".tmp", ".log")
PATTERNS = (".bak_", ".bak2", ".bak3", ".bak.", ".bak-")

MAX_FILES = 5000  # 폭주 방지


def blocked(path: Path) -> bool:
    s = str(path)
    return any(w in s for w in BLOCK_WORDS)


def is_candidate(p: Path) -> bool:
    name = p.name
    if name.endswith(".bak") or name.endswith(".tmp") or name.endswith(".log"):
        return True
    return any(m in name for m in PATTERNS)


def walk_root(root: Path, maxdepth: int, cutoff: float, out: list):
    if not root.exists() or blocked(root):
        return
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        if blocked(d) or len(d.parts) - root_depth >= maxdepth:
            dirnames[:] = []
        else:
            dirnames[:] = [x for x in dirnames if not blocked(d / x)]
        for fn in filenames:
            if len(out) >= MAX_FILES:
                return
            p = d / fn
            if blocked(p) or p.is_symlink() or not p.is_file():
                continue
            if not is_candidate(p):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime >= cutoff:
                continue
            out.append({"path": str(p), "bytes": st.st_size,
                        "mtime": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cutoff = time.time() - args.days * 86400
    found: list = []
    for root, depth in ROOTS:
        walk_root(root, depth, cutoff, found)

    found.sort(key=lambda x: -x["bytes"])
    total = sum(f["bytes"] for f in found)

    moved, failed = [], []
    if args.apply and found:
        stamp = time.strftime("%Y%m%d")
        for f in found:
            src = Path(f["path"])
            try:
                rel = src.relative_to(HOME)
            except ValueError:
                failed.append({"path": str(src), "error": "outside_home"})
                continue
            dst = ARCHIVE_ROOT / stamp / rel
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                moved.append({"from": str(src), "to": str(dst), "bytes": f["bytes"]})
            except OSError as e:
                failed.append({"path": str(src), "error": str(e)})

    report = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "mode": "apply" if args.apply else "dry-run",
        "older_than_days": args.days,
        "candidates": len(found),
        "candidate_bytes": total,
        "candidate_mb": round(total / 1048576, 2),
        "moved": len(moved),
        "failed": len(failed),
        "top": found[:15],
        "failures": failed[:10],
        "archive_root": str(ARCHIVE_ROOT),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"[{report['mode']}] {args.days}일 지난 .bak·임시로그 후보 "
              f"{report['candidates']}건 / {report['candidate_mb']}MB")
        for f in found[:15]:
            print(f"  - {f['mtime']} {f['bytes']:>10,}B  {f['path']}")
        if args.apply:
            print(f"  아카이브 이동 {len(moved)}건, 실패 {len(failed)}건 → {ARCHIVE_ROOT}")
        else:
            print("  (점검 모드: 아무것도 옮기지 않았습니다. 실제 정리는 --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
