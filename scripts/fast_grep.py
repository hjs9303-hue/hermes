#!/usr/bin/env python3
"""fast_grep.py — 고정 문자열 검색 헬퍼 (ripgrep -F 우선 · grep -F 폴백).
261227-TOOLS-81-100-TOP6-WIRE #91 (신규 설치 0 · 이미 설치된 rg 15.1.0 재사용)

왜: 조사지도(NAS CIFS)는 파일 1,011개(약 4.3MB)를 Python 이 read_text 로 하나씩 열면 7~27초가 걸렸고,
    로그(NVMe 204MB, 995개)는 GNU grep 이 90~140ms, rg 는 24~47ms 였다.
    고정 문자열(정규식 아님)은 `rg -F` 로 먼저 후보 파일만 좁힌 뒤 그 파일만 읽는다.
    기본 타임아웃 12초 → 60초 타임아웃에 매달리지 않는다.

사용:
  fast_grep.py "문자열" [경로...] [--lines] [--limit N] [--glob '*.md'] [--timeout 12] [--json]
  fast_grep.py --selftest

롤백:
  FAST_GREP_RG=0      → rg 대신 grep -F 사용 (grep 폴백)
  FAST_GREP_WIRE_V1=0 → 호출자(research_db.search_survey_map)가 예전 전체 읽기 경로 사용
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time


def rg_available() -> bool:
    """FAST_GREP_RG=0 이면 rg 를 쓰지 않는다(1초 롤백)."""
    if os.environ.get("FAST_GREP_RG", "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    return shutil.which("rg") is not None


def engine() -> str:
    return "rg" if rg_available() else "grep"


def _norm_patterns(patterns):
    if isinstance(patterns, str):
        return [patterns] if patterns else []
    return [str(p) for p in (patterns or []) if str(p)]


def _dedupe(xs):
    out, seen = [], set()
    for x in xs:
        x = str(x).strip()
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def fixed_files(patterns, roots, timeout=12, hidden=True, no_ignore=True, glob=None):
    """고정 문자열(정규식 아님)이 든 파일 목록.

    반환 dict: ok(bool) · engine('rg'|'grep') · ms · files(list) · rc · matched · error
    rg/grep 종료코드 1(일치 없음)은 정상(ok=True, files=[])로 본다.
    """
    pats = _norm_patterns(patterns)
    roots = [str(r) for r in (roots or []) if str(r)]
    if not pats or not roots:
        return {"ok": False, "engine": "", "ms": 0.0, "files": [], "rc": 2, "matched": 0,
                "error": "patterns/roots required"}
    if rg_available():
        used = "rg"
        cmd = ["rg", "-F", "-l", "--no-messages"]
        if hidden:
            cmd.append("--hidden")
        if no_ignore:
            cmd.append("--no-ignore")
        if glob:
            cmd += ["-g", glob]
        for p in pats:
            cmd += ["-e", p]
        cmd += roots
    else:
        used = "grep"
        cmd = ["grep", "-r", "-F", "-l", "--exclude-dir=.git"]
        for p in pats:
            cmd += ["-e", p]
        cmd += roots

    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rc = int(r.returncode)
        out = r.stdout or ""
        err = (r.stderr or "").strip()
        files0 = sorted(_dedupe(out.splitlines()))
        # rg 는 디렉터리 안에 읽기 오류 파일이 하나라도 있으면(--no-messages 로 숨김) 매치가 있어도 rc=2.
        # 매치가 있으면 결과는 유효하므로 ok 로 본다. grep rc>1 도 같은 규칙.
        ok = (rc in (0, 1)) or (rc == 2 and bool(files0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "engine": used, "ms": round((time.perf_counter() - t0) * 1000, 1),
                "files": [], "rc": 124, "matched": 0, "error": "timeout"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "engine": used, "ms": round((time.perf_counter() - t0) * 1000, 1),
                "files": [], "rc": 2, "matched": 0, "error": type(e).__name__}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    files = files0
    return {"ok": bool(ok), "engine": used, "ms": ms, "files": files, "matched": len(files),
            "rc": rc, "error": "" if ok else err[:200]}


def fixed_lines(patterns, roots, limit=50, timeout=12, glob=None, hidden=True, no_ignore=True):
    """고정 문자열이 든 줄 목록(최대 limit). 반환 dict: ok · engine · ms · lines · matched."""
    pats = _norm_patterns(patterns)
    roots = [str(r) for r in (roots or []) if str(r)]
    if not pats or not roots:
        return {"ok": False, "engine": "", "ms": 0.0, "lines": [], "matched": 0, "error": "patterns/roots required"}
    if rg_available():
        used = "rg"
        cmd = ["rg", "-F", "-n", "--no-heading", "--no-messages"]
        if hidden:
            cmd.append("--hidden")
        if no_ignore:
            cmd.append("--no-ignore")
        if glob:
            cmd += ["-g", glob]
        for p in pats:
            cmd += ["-e", p]
        cmd += roots
    else:
        used = "grep"
        cmd = ["grep", "-r", "-F", "-n", "-H", "--exclude-dir=.git"]
        for p in pats:
            cmd += ["-e", p]
        cmd += roots
    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rc = int(r.returncode)
        out = r.stdout or ""
        all_lines0 = [x for x in out.splitlines() if x.strip()]
        ok = (rc in (0, 1)) or (rc == 2 and bool(all_lines0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "engine": used, "ms": round((time.perf_counter() - t0) * 1000, 1),
                "lines": [], "matched": 0, "rc": 124, "error": "timeout"}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    all_lines = all_lines0
    return {"ok": bool(ok), "engine": used, "ms": ms, "lines": all_lines[:limit],
            "matched": len(all_lines), "rc": rc, "error": "" if ok else (r.stderr or "")[:200]}


def log_files(pattern, roots=None, limit=200, timeout=12):
    """로그 고정 문자열 검색 진입점(기본 ~/.hermes/logs)."""
    if roots is None:
        roots = [os.path.expanduser("~/.hermes/logs")]
    res = fixed_files(pattern, roots, timeout=timeout)
    res["lines"] = res.get("files", [])[:limit]
    return res


def _selftest() -> int:
    td = tempfile.mkdtemp(prefix="fast_grep_selftest_")
    a = os.path.join(td, "a.md")
    b = os.path.join(td, "b.md")
    with open(a, "w", encoding="utf-8") as fh:
        fh.write("queue.db EXPLAIN QUERY PLAN\n")
    with open(b, "w", encoding="utf-8") as fh:
        fh.write("다른 내용\n")
    res = fixed_files(["EXPLAIN QUERY PLAN"], [td], timeout=5)
    ok = bool(res.get("ok")) and res.get("matched") == 1 and res["files"][0].endswith("a.md")
    # 정규식 문자가 있어도 고정 문자열(-F)이면 그대로 찾아야 한다.
    c = os.path.join(td, "c.md")
    with open(c, "w", encoding="utf-8") as fh:
        fh.write("literal a.b[0]\n")
    res2 = fixed_files("a.b[0]", [td], timeout=5)
    ok = ok and res2.get("ok") and res2.get("matched") == 1
    out = {"ok": bool(ok), "engine": res.get("engine"), "ms": res.get("ms"),
           "matched": res.get("matched"), "matched_literal": res2.get("matched"),
           "sample": os.path.relpath(res["files"][0], td) if res.get("files") else "",
           "selftest_dir": td}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    as_json = "--json" in argv
    lines_mode = "--lines" in argv
    limit = 50
    glob = None
    timeout = 12
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--limit" and i + 1 < len(argv):
            limit = int(argv[i + 1]); i += 2; continue
        if a == "--glob" and i + 1 < len(argv):
            glob = argv[i + 1]; i += 2; continue
        if a == "--timeout" and i + 1 < len(argv):
            timeout = float(argv[i + 1]); i += 2; continue
        if a in ("--json", "--lines", "-l", "--files"):
            if a in ("-l", "--files"):
                lines_mode = False
            i += 1; continue
        pos.append(a); i += 1
    if not pos:
        print(__doc__.strip())
        return 2
    pattern = pos[0]
    roots = pos[1:] or [os.path.expanduser("~/.hermes/logs")]
    if lines_mode:
        res = fixed_lines(pattern, roots, limit=limit, timeout=timeout, glob=glob)
        if as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for ln in res.get("lines", []):
                print(ln)
        return 0 if res.get("ok") else 2
    res = fixed_files(pattern, roots, timeout=timeout, glob=glob)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        for f in res.get("files", [])[:limit]:
            print(f)
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
