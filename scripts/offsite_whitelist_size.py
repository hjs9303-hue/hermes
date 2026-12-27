#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""offsite_whitelist_size.py — 미개척지 Wave1 #5: 오프사이트 화이트리스트 실제 용량 실측.

~/.hermes/state/offsite_include.txt 의 경로들을 ~/.hermes/state/offsite_exclude.txt
제외 패턴(restic --exclude-file 과 같은 의미)으로 걸러 파일 수·바이트를 계산하고
10GB 상한과 비교한다. 파일은 읽지 않는다(stat 만).

사용
  python3 offsite_whitelist_size.py            # 사람이 읽는 표
  python3 offsite_whitelist_size.py --json     # JSON 1줄
  python3 offsite_whitelist_size.py --selftest # /tmp 임시 트리로 제외 로직·상한 검증
  옵션: --include PATH · --exclude PATH · --cap-bytes N (기본 10,000,000,000)

롤백: OFFSITE_BACKUP_V1=0 → 실측 없이 skipped rc=0.
종료코드: 0 정상(상한 이하) · 1 상한 초과 · 2 include 경로 누락/파일 오류.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import sys
import tempfile

CAP_BYTES = 10_000_000_000  # 10GB(십진) — Cloudflare R2 / Backblaze B2 무료 10GB 기준
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_HERMES = os.path.join(os.path.expanduser("~"), ".hermes")
DEFAULT_INCLUDE = os.path.join(DEFAULT_HERMES, "state", "offsite_include.txt")
DEFAULT_EXCLUDE = os.path.join(DEFAULT_HERMES, "state", "offsite_exclude.txt")


def flag_on(name: str) -> bool:
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "off", "no")


def load_lines(path: str) -> list:
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            out.append(s)
    return out


def _match_one(path: str, patterns: list) -> bool:
    base = os.path.basename(path.rstrip("/")) or path
    for pat in patterns:
        if fnmatch.fnmatchcase(path, pat):
            return True
        if fnmatch.fnmatchcase(base, pat):
            return True
        if pat.startswith("**/"):
            sub = pat[3:]
            if fnmatch.fnmatchcase(path, sub) or fnmatch.fnmatchcase(base, sub):
                return True
    return False


def is_excluded(path: str, patterns: list, stop_at: str = "") -> bool:
    """path 와 그 조상 디렉터리 중 하나라도 제외 패턴에 걸리면 True."""
    cur = os.path.normpath(path)
    stop = os.path.normpath(stop_at) if stop_at else ""
    while True:
        if _match_one(cur, patterns):
            return True
        if stop and cur == stop:
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        if parent in ("/", os.path.expanduser("~")):
            break
        cur = parent
    return False


def measure(include_path: str, exclude_path: str, cap_bytes: int = CAP_BYTES) -> dict:
    includes = load_lines(include_path)
    patterns = load_lines(exclude_path) if exclude_path and os.path.exists(exclude_path) else []
    per_path = []
    total_bytes = 0
    total_files = 0
    excluded_entries = 0
    missing = []
    for raw in includes:
        p = os.path.abspath(os.path.expanduser(raw))
        if not os.path.lexists(p):
            missing.append(raw)
            per_path.append({"path": raw, "files": 0, "bytes": 0, "excluded_entries": 0, "missing": True})
            continue
        b = 0
        n = 0
        ex = 0
        if os.path.islink(p) or os.path.isfile(p):
            if is_excluded(p, patterns):
                ex += 1
            else:
                try:
                    b += os.lstat(p).st_size
                    n += 1
                except OSError:
                    pass
        elif os.path.isdir(p):
            for dp, dns, fns in os.walk(p, topdown=True, followlinks=False):
                keep = []
                for d in dns:
                    full = os.path.join(dp, d)
                    if is_excluded(full, patterns, stop_at=p):
                        ex += 1
                    else:
                        keep.append(d)
                dns[:] = keep
                for fn in fns:
                    full = os.path.join(dp, fn)
                    if is_excluded(full, patterns, stop_at=p):
                        ex += 1
                        continue
                    try:
                        b += os.lstat(full).st_size
                        n += 1
                    except OSError:
                        pass
        per_path.append({"path": raw, "files": n, "bytes": b, "excluded_entries": ex, "missing": False})
        total_bytes += b
        total_files += n
        excluded_entries += ex

    return {
        "ok": (not missing) and total_bytes <= cap_bytes,
        "total_bytes": total_bytes,
        "total_gib": round(total_bytes / (1024 ** 3), 3),
        "total_gb_decimal": round(total_bytes / (10 ** 9), 3),
        "cap_bytes": cap_bytes,
        "cap_gib": round(cap_bytes / (1024 ** 3), 3),
        "cap_used_pct": round(100.0 * total_bytes / cap_bytes, 2) if cap_bytes else None,
        "files": total_files,
        "include_paths": len(includes),
        "excluded_entries": excluded_entries,
        "missing": missing,
        "per_path": per_path,
    }


def selftest() -> int:
    tmp = tempfile.mkdtemp(prefix="offsite_wl_test_")
    try:
        root = os.path.join(tmp, "src")
        os.makedirs(os.path.join(root, "keep", "sub"))
        os.makedirs(os.path.join(root, "restic_repo", "data"))
        os.makedirs(os.path.join(root, "secrets"))
        with open(os.path.join(root, "keep", "a.txt"), "wb") as f:
            f.write(b"a" * 100)
        with open(os.path.join(root, "keep", "sub", "b.txt"), "wb") as f:
            f.write(b"b" * 200)
        with open(os.path.join(root, "keep", "skip.env"), "wb") as f:
            f.write(b"s" * 999)
        with open(os.path.join(root, "restic_repo", "data", "x"), "wb") as f:
            f.write(b"x" * 5000)
        with open(os.path.join(root, "secrets", "k"), "wb") as f:
            f.write(b"k" * 4000)
        with open(os.path.join(tmp, "top.txt"), "wb") as f:
            f.write(b"t" * 50)

        inc = os.path.join(tmp, "inc.txt")
        exc = os.path.join(tmp, "exc.txt")
        with open(inc, "w", encoding="utf-8") as f:
            f.write("# comment\n%s\n%s\n%s\n" % (root, os.path.join(tmp, "top.txt"), os.path.join(tmp, "nope")))
        with open(exc, "w", encoding="utf-8") as f:
            f.write("# comment\n**/restic_repo\n**/secrets\n**/*.env\n")

        r = measure(inc, exc, cap_bytes=1000)
        # 기대: keep/a(100)+keep/sub/b(200)+top(50)=350 bytes, 3 files, excluded 3 entries, missing 1
        assert r["total_bytes"] == 350, r["total_bytes"]
        assert r["files"] == 3, r["files"]
        assert r["excluded_entries"] == 3, r["excluded_entries"]
        assert r["missing"] == [os.path.join(tmp, "nope")], r["missing"]
        assert r["ok"] is False  # missing 이 있으면 실패

        # 누락 없는 정상 include + 상한 통과
        inc2 = os.path.join(tmp, "inc2.txt")
        with open(inc2, "w", encoding="utf-8") as f:
            f.write("%s\n%s\n" % (root, os.path.join(tmp, "top.txt")))
        r2 = measure(inc2, exc, cap_bytes=1000)
        assert r2["total_bytes"] == 350 and r2["files"] == 3 and r2["ok"] is True, r2

        # 상한 초과면 ok False
        r3 = measure(inc2, exc, cap_bytes=300)
        assert r3["ok"] is False and r3["total_bytes"] == 350

        print(json.dumps({"ok": True, "selftest": "pass", "bytes": r["total_bytes"], "files": r["files"]}, ensure_ascii=False))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="오프사이트 화이트리스트 용량 실측 (미개척지 Wave1 #5)")
    ap.add_argument("--include", default=DEFAULT_INCLUDE, help="화이트리스트 경로 파일")
    ap.add_argument("--exclude", default=DEFAULT_EXCLUDE, help="제외 패턴 파일")
    ap.add_argument("--cap-bytes", type=int, default=CAP_BYTES, help="상한 바이트(기본 10,000,000,000)")
    ap.add_argument("--json", action="store_true", help="JSON 1줄 출력")
    ap.add_argument("--selftest", action="store_true", help="/tmp 임시 트리로 자체 검증")
    args = ap.parse_args(argv)

    if not flag_on("OFFSITE_BACKUP_V1"):
        out = {"ok": True, "skipped": True, "reason": "OFFSITE_BACKUP_V1=0"}
        print(json.dumps(out, ensure_ascii=False) if args.json else "[offsite_whitelist_size] skipped (OFFSITE_BACKUP_V1=0)")
        return 0

    if args.selftest:
        return selftest()

    if not os.path.exists(args.include):
        msg = "include file not found: %s" % args.include
        print(json.dumps({"ok": False, "error": "include_missing", "detail": msg}, ensure_ascii=False) if args.json else "ERROR " + msg, file=sys.stdout)
        return 2

    res = measure(args.include, args.exclude, args.cap_bytes)
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("[offsite_whitelist_size] include=%s exclude=%s" % (args.include, args.exclude))
        for row in sorted(res["per_path"], key=lambda x: -x["bytes"]):
            print("  %10.1f MiB  %6d files  ex=%-4d %s%s"
                  % (row["bytes"] / (1024.0 ** 2), row["files"], row["excluded_entries"],
                     row["path"], "  (MISSING)" if row.get("missing") else ""))
        print("  TOTAL %d B = %.3f GiB (%.3f GB) · %d files · 제외 %d · 상한 %.2f%% 사용 · ok=%s"
              % (res["total_bytes"], res["total_gib"], res["total_gb_decimal"], res["files"],
                 res["excluded_entries"], res["cap_used_pct"], res["ok"]))

    if res["missing"]:
        return 2
    return 0 if res["total_bytes"] <= res["cap_bytes"] else 1


if __name__ == "__main__":
    sys.exit(main())
