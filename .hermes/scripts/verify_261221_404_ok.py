#!/usr/bin/env python3
"""261221-404 검증: timer_override_check 자동 점검 배선(hq_check_all '타이머override')."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

S = Path("/home/fred9303/.hermes/scripts")
ok = True
def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

src = (S / "hq_check_all.py").read_text(encoding="utf-8")
chk("CHECKS 에 타이머override", "('타이머override', ['timer_override_check.py', '--json'])" in src)
chk("warn 분기 있음", "name == '타이머override' and d.get('bad')" in src)

r = subprocess.run([sys.executable, "-m", "py_compile", str(S / "hq_check_all.py"), str(S / "timer_override_check.py")],
                   capture_output=True, text=True)
chk("py_compile 두 파일", r.returncode == 0, (r.stderr or "")[:120])

r = subprocess.run([sys.executable, str(S / "timer_override_check.py"), "--json"], capture_output=True, text=True, timeout=30)
try:
    j = json.loads((r.stdout or "").strip().splitlines()[-1])
except Exception:
    j = {}
chk("--json 출력", "bad" in j and "total" in j, str(j)[:120])
chk("운영 override 8개 정상(bad=0)", j.get("bad") == 0 and j.get("total", 0) >= 8, str(j)[:120])

# 합성: 값 없는 OnCalendar= 만 있는 override → bad 1, rc=1
T = Path(tempfile.mkdtemp())
D = T / "x.timer.d"; D.mkdir()
(D / "override.conf").write_text("[Timer]\nOnCalendar=\n", encoding="utf-8")
env = dict(os.environ, TIMER_UNIT_DIR=str(T))
r = subprocess.run([sys.executable, str(S / "timer_override_check.py"), "--json"], capture_output=True, text=True, timeout=30, env=env)
try:
    jb = json.loads((r.stdout or "").strip().splitlines()[-1])
except Exception:
    jb = {}
chk("합성 깨진 override → bad=1 rc=1", jb.get("bad") == 1 and r.returncode == 1, "%s rc=%s" % (jb, r.returncode))

# hq_check_all.run 으로도 돌아 JSON 이 온다
sys.path.insert(0, str(S))
os.environ["TIMER_UNIT_DIR"] = str(T)
import hq_check_all as h
d = h.run(["timer_override_check.py", "--json"])
del os.environ["TIMER_UNIT_DIR"]
chk("hq_check_all.run 결과에 bad", d.get("bad") == 1, str(d)[:120])
chk("CHECKS 개수 23→24", len(h.CHECKS) == 24, str(len(h.CHECKS)))

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
