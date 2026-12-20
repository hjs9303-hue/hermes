#!/usr/bin/env python3
"""*_watch*.py 전수 인자 가드 점검 (261220-338).

분류: guarded(argparse/arg_guard/argv 가드) · argv-handled(argv를 읽지만 가드 형태 아님)
      · missing(argv 참조 없음 — 도움말/오타에도 본작업 실행)
기본은 목록만 내고 rc0, --strict면 missing이 있을 때 rc1.
"""
import glob
import os
import sys

USAGE = "사용법: check_watcher_arg_guard.py [--strict]  (감시자 인자 가드 전수 점검)"


def classify(text):
    if "__main__" not in text and "\nclass " in text:
        return "library"
    if "arg_guard" in text or "guard_no_args" in text:
        return "guarded"
    if "parse_args" in text:
        return "guarded"
    if "argv" in text and ("--help" in text or '"-h"' in text or "'-h'" in text):
        return "guarded"
    if "argv" in text:
        return "argv-handled"
    return "missing"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args not in ([], ["--strict"]):
        print(USAGE, file=sys.stderr)
        return 2
    here = os.path.dirname(os.path.abspath(__file__))
    rows = []
    for path in sorted(glob.glob(os.path.join(here, "*watch*.py"))):
        try:
            text = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        rows.append((os.path.basename(path), classify(text)))
    counts = {}
    for _, kind in rows:
        counts[kind] = counts.get(kind, 0) + 1
    for name, kind in rows:
        print(f"{kind:12s} {name}")
    print("합계 %d개 · guarded %d · argv-handled %d · missing %d · library %d" % (
        len(rows), counts.get("guarded", 0), counts.get("argv-handled", 0),
        counts.get("missing", 0), counts.get("library", 0)))
    if "--strict" in args and counts.get("missing"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
