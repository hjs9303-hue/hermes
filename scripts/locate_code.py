# locate_code.py - Code mapping utility (TOP10 analysis)
"""핵심 작업 폴더 키워드 위치 찾기 (백업·아카이브·대용량 제외, 0토큰)
2026-12-26 muse4: grep 전수(대시보드 11G) 7.3초 -> rg + 소스 확장자·크기 제한."""
import subprocess, sys, shutil
from pathlib import Path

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
if shutil.which("rg"):
    cmd = ["rg", "-n", "-j", "2", "--max-filesize", "2M",
           "-g", "*.py", "-g", "*.js", "-g", "*.html", "-g", "*.css", "-g", "*.md", "-g", "*.sh",
           "-g", "!_archive/**", "-g", "!backups/**", "-g", "!dashboard-backups/**",
           "-g", "!__pycache__/**", "-g", "!.venv/**", "-g", "!node_modules/**",
           "-g", "!*.bak*", "-g", "!data/**", "-g", "!logs/**",
           "--fixed-strings", kw] + roots
else:
    cmd = ["grep", "-rnI", "--include=*.py", "--include=*.js", "--include=*.html",
           "--exclude-dir=_archive", "--exclude-dir=backups", "--exclude-dir=dashboard-backups",
           "--exclude-dir=__pycache__", "--exclude-dir=.venv", "--exclude-dir=node_modules",
           "--exclude=*.bak*", "-F", kw] + roots
try:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
except subprocess.TimeoutExpired:
    print("locate_code 시간 초과", file=sys.stderr)
    raise SystemExit(2)
if r.returncode > 1:
    print("locate_code 검색 오류 rc=%d" % r.returncode, file=sys.stderr)
    raise SystemExit(2)
lines = [ln[:160] for ln in r.stdout.splitlines() if ln.strip()][:15]
for ln in lines:
    print(ln)
if not lines:
    print("NO_MATCH")