#!/usr/bin/env python3
"""261220-NVME4 검증 — nas_db_find.py 가 NAS 죽은 경로로 폴백하지 않는지 확인."""
import os
import subprocess
import sys

S = os.path.expanduser("~/.hermes/scripts")
TARGET = os.path.join(S, "nas_db_find.py")
ok = True


def run(args):
    return subprocess.run([sys.executable, TARGET] + args, capture_output=True, text=True, timeout=60)


# 1) 문법
r = subprocess.run([sys.executable, "-m", "py_compile", TARGET], capture_output=True, text=True)
print("[1] py_compile:", "OK" if r.returncode == 0 else "FAIL")
ok &= r.returncode == 0

# 2) 죽은 NAS 폴백 경로가 실제 DB 경로 대입(코드)에 남아 있지 않다 (주석·docstring 은 제외)
src = open(TARGET, encoding="utf-8").read()
dead = "99_시스템_운영_백업/shared_cache/nas_index.db"
code_lines = [ln for ln in src.splitlines() if ln.strip() and not ln.strip().startswith("#")]
has_dead_default = any(dead in ln and "DB" in ln and "=" in ln.split(dead)[0] for ln in code_lines)
print("[2] 죽은 NAS 폴백이 기본 경로에 없음:", "OK" if not has_dead_default else "FAIL")
ok &= not has_dead_default

# 3) 정상 조회 — 로컬 NVMe 인덱스에서 결과가 나온다
r = run([".md", "--limit", "3"])
print("[3] 정상 조회 rc=%d, HITS 줄=%s" % (r.returncode, "HITS:" in r.stdout))
ok &= (r.returncode == 0 and "HITS:" in r.stdout)

# 4) DB 없는 경로 — 죽지 않고 rc=2 + 안내 문구
r = run(["x", "--db", "/mnt/nas_10tb/hermes/99_시스템_운영_백업/shared_cache/nas_index.db", "--limit", "1"])
clear = ("인덱스 파일이 없습니다" in r.stderr)
print("[4] 없는 DB: rc=%d, 안내=%s (Traceback 없음=%s)" % (r.returncode, clear, "Traceback" not in r.stderr))
ok &= (r.returncode == 2 and clear and "Traceback" not in r.stderr)

print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
