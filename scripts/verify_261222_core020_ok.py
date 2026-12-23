#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261222-CORE-020 검증: r82_script_sprawl_gate 등록·동작(상한 초과 warn / 상한 이하 정상 / ENV OFF)."""
import os, subprocess, sys

S = "/home/fred9303/.hermes/scripts"
ZR = os.path.join(S, "zero_routines.py")
HYG = os.path.join(S, "zr_modules", "zr_hygiene.py")


def main():
    ok = True
    z = open(ZR, encoding="utf-8").read()
    h = open(HYG, encoding="utf-8").read()
    if "r82_script_sprawl_gate" not in z:
        print("FAIL: zero_routines.py 에 r82 미등록"); ok = False
    if "def r82_script_sprawl_gate" not in h:
        print("FAIL: zr_hygiene.py 에 r82 함수 없음"); ok = False
    for f in (ZR, HYG):
        rc = subprocess.run([sys.executable, "-m", "py_compile", f], timeout=60).returncode
        if rc != 0:
            print("FAIL: py_compile", os.path.basename(f)); ok = False
    env = dict(os.environ)
    env["SCRIPTS_PY_CAP"] = "100000"
    out = subprocess.run([sys.executable, ZR, "--only=r82"], capture_output=True, text=True, env=env, cwd=S, timeout=60).stdout
    if "정상" not in out or "> 상한" in out:
        print("FAIL: 상한 이하에서 정상 아님:", out.strip()[:200]); ok = False
    out2 = subprocess.run([sys.executable, ZR, "--only=r82"], capture_output=True, text=True, cwd=S, timeout=60).stdout
    if "> 상한" not in out2:
        print("FAIL: 상한 초과 경고 없음:", out2.strip()[:200]); ok = False
    env["SCRIPT_CAP_GATE_V1"] = "0"
    out3 = subprocess.run([sys.executable, ZR, "--only=r82"], capture_output=True, text=True, env=env, cwd=S, timeout=60).stdout
    if "OFF(ENV)" not in out3:
        print("FAIL: ENV OFF 롤백 안 됨:", out3.strip()[:200]); ok = False
    print("VERDICT", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
