#!/usr/bin/env python3
"""핵심 작업 폴더 0.2초 키워드 위치 찾기 (백업·아카이브 제외, 0토큰)"""
import subprocess, sys
from pathlib import Path

# 261220-1059: 모르는 인자를 NO_MATCH 성공으로 숨기지 않는다
if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
    print("사용법: locate_code.py <키워드>")
    raise SystemExit(0)
if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
    print("사용법: locate_code.py <키워드>", file=sys.stderr)
    raise SystemExit(2)
kw = sys.argv[1]
roots = [
    str(Path.home() / ".hermes/scripts"),
    str(Path.home() / ".hermes/services/runtime/dashboard"),
]
cmd = [
    "grep", "-rnI",
    "--exclude-dir=_archive", "--exclude-dir=backups", "--exclude-dir=dashboard-backups",
    "--exclude-dir=__pycache__", "--exclude-dir=.venv", "--exclude=*.bak*",
    kw,
] + roots
r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
if r.returncode > 1:
    print("locate_code grep 오류 rc=%d" % r.returncode, file=sys.stderr)
    raise SystemExit(2)
lines = [ln[:160] for ln in r.stdout.splitlines() if ln.strip()][:15]
for ln in lines:
    print(ln)
if not lines:
    print("NO_MATCH")
