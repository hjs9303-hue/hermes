#!/usr/bin/env python3
"""261220-V3A 검증: queue_board.py WAL·지터 재시도·0원 스코어링·dbself."""
import subprocess, sys, json

S = "/home/fred9303/.hermes/scripts/queue_board.py"
src = open(S, encoding="utf-8").read()
ok = True

def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

chk("_qdb_connect 정의", "def _qdb_connect(" in src)
chk("_qdb_write 정의", "def _qdb_write(" in src)
chk("journ mode WAL", "PRAGMA journal_mode=WAL" in src)
chk("synchronous NORMAL", "PRAGMA synchronous=NORMAL" in src)
chk("busy_timeout 5000", "busy_timeout" in src)
chk("BEGIN IMMEDIATE", "BEGIN IMMEDIATE" in src)
chk("지터 재시도", "0.03" in src and "QDB_WRITE_ATTEMPTS" in src)
chk("simple_score 정의", "def simple_score(" in src)
chk("QUEUE_SORT=score 경로", "score" in src and "quad_sort_mode" in src)
chk("dbself 서브커맨드", '"dbself"' in src or "'dbself'" in src)

r = subprocess.run([sys.executable, "-m", "py_compile", S], capture_output=True, text=True)
chk("py_compile", r.returncode == 0, (r.stderr or "").strip()[:120])

r = subprocess.run([sys.executable, S, "dbself"], capture_output=True, text=True, timeout=120)
j = None
try:
    j = json.loads((r.stdout or "").strip().splitlines()[-1])
except Exception:
    pass
chk("dbself 실행", j is not None, (r.stdout or "")[:160])
if j:
    chk("journal_mode wal", j.get("journal_mode") == "wal", str(j.get("journal_mode")))
    chk("busy_failures 0", j.get("busy_failures") == 0, str(j.get("busy_failures")))
    chk("writes_ok == writes_total", j.get("writes_ok") == j.get("writes_total"), "%s/%s" % (j.get("writes_ok"), j.get("writes_total")))
    chk("유실 0 (sum_counter)", j.get("sum_counter") == j.get("writes_total"), str(j.get("sum_counter")))

# 기존 동작 불변: quadrant 정렬은 기본 (env 없이)
import os
env = dict(os.environ); env.pop("QUEUE_SORT", None)
r = subprocess.run([sys.executable, S, "quadrant"], capture_output=True, text=True, timeout=120, env=env)
chk("quadrant 기본 정상", r.returncode == 0 and "4분면" in (r.stdout or ""), "rc=%s" % r.returncode)

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
