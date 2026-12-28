#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_261228_change_log1_ok.py — 261228-CHANGE-LOG1 완료 확인 (껍데기)."""
import os
import py_compile
import subprocess
import sys

S = os.path.expanduser("~/.hermes/scripts/change_attribution.py")
STATE = os.path.expanduser("~/.hermes/state/change_attribution")

py_compile.compile(S, doraise=True)
rc = subprocess.call([sys.executable, S, "selftest"])
if rc != 0:
    print("selftest FAIL rc=%s" % rc)
    sys.exit(1)
for name in ("snapshot.json", "log.jsonl"):
    p = os.path.join(STATE, name)
    if not os.path.exists(p) or os.path.getsize(p) == 0:
        print("missing %s" % p)
        sys.exit(1)
print("OK change_attribution selftest+state")
sys.exit(0)
