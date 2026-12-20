#!/usr/bin/env python3
"""261220-1081 검증: 공휴일표 없음/깨짐 → rc1 + 기존 파일 유지, 있으면 rc0 + 생성."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile

SRC = os.path.expanduser("~/.hermes/scripts/shift_morning_brief.py")
results = []


def load(tmp):
    spec = importlib.util.spec_from_file_location("smb_%d" % len(results), SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def mkcase(tmp, core_js_text):
    dash = os.path.join(tmp, "dashboard")
    os.makedirs(os.path.join(dash, "data"), exist_ok=True)
    os.makedirs(os.path.join(dash, "shift_src", "modules"), exist_ok=True)
    core = os.path.join(dash, "shift_src", "modules", "00-core.js")
    with open(core, "w", encoding="utf-8") as f:
        f.write(core_js_text)
    sd = os.path.join(dash, "shift_data.json")
    with open(sd, "w", encoding="utf-8") as f:
        json.dump({"gwangan": [["day", 1, "08:00", "17:00"]], "hopo": [["day", 2, "08:00", "17:00"]]}, f)
    out = os.path.join(dash, "data", "shift_morning.json")
    with open(out, "w", encoding="utf-8") as f:
        f.write('{"SENTINEL":"keep-me"}')
    m = load(tmp)
    m.DASH = dash
    m.SHIFT_DATA = sd
    m.CORE_JS = core
    m.OUT_DEFAULT = out
    return m, out


DIA = 'const DIA_T={"1":{"day":["08:00","17:00"]}};\n'
HOLS = "const HOLIDAYS={'2026':{'2026-12-25':1}};\n"

# 1) 공휴일표 없음 → rc1, 기존 파일 유지
tmp = tempfile.mkdtemp()
try:
    m, out = mkcase(tmp, DIA)  # no HOLIDAYS at all
    sys.argv = ["x"]
    rc = m.main()
    body = open(out, encoding="utf-8").read()
    ok = (rc == 1 and "SENTINEL" in body)
    results.append(("공휴일표없음 rc=%s 파일유지=%s" % (rc, "SENTINEL" in body), ok))
finally:
    shutil.rmtree(tmp)

# 2) 공휴일표 깨짐(빈 객체) → rc1, 기존 파일 유지
tmp = tempfile.mkdtemp()
try:
    m, out = mkcase(tmp, DIA + "const HOLIDAYS={};\n")
    sys.argv = ["x"]
    rc = m.main()
    body = open(out, encoding="utf-8").read()
    ok = (rc == 1 and "SENTINEL" in body)
    results.append(("공휴일표빈값 rc=%s 파일유지=%s" % (rc, "SENTINEL" in body), ok))
finally:
    shutil.rmtree(tmp)

# 3) 공휴일표 있음 → rc0, 새로 생성
tmp = tempfile.mkdtemp()
try:
    m, out = mkcase(tmp, DIA + HOLS)
    sys.argv = ["x", "--days", "5"]
    rc = m.main()
    body = open(out, encoding="utf-8").read()
    ok = (rc == 0 and "SENTINEL" not in body and "offices" in body)
    results.append(("공휴일표있음 rc=%s 생성=%s" % (rc, "SENTINEL" not in body), ok))
finally:
    shutil.rmtree(tmp)

# 4) --help rc0, 모르는 인자 rc2, 문법 rc0
h = subprocess.run([sys.executable, SRC, "--help"], capture_output=True)
results.append(("--help rc=%d" % h.returncode, h.returncode == 0))
u = subprocess.run([sys.executable, SRC, "--없는인자"], capture_output=True)
results.append(("모르는인자 rc=%d" % u.returncode, u.returncode == 2))
c = subprocess.run([sys.executable, "-m", "py_compile", SRC], capture_output=True)
results.append(("문법 rc=%d" % c.returncode, c.returncode == 0))

bad = [n for n, ok in results if not ok]
for n, ok in results:
    print(("PASS " if ok else "FAIL ") + n)
print("VERDICT", "OK" if not bad else "BAD " + str(bad))
sys.exit(0 if not bad else 1)
