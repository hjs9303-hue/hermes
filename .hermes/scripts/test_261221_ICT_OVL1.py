#!/usr/bin/env python3
"""261221-ICT-OVL1 검증: ict_overlay_build.py 산출물·API 응답·1d killzones:[]·50ms 이하."""
import json, os, sys, time, urllib.request

HOME = os.path.expanduser("~/.hermes")
D = os.path.join(HOME, "data", "invest_overlay", "ict")
fails, oks = [], []


def chk(name, cond, detail=""):
    (oks if cond else fails).append(name + (" " + detail if detail else ""))


chk("script exists", os.path.exists(os.path.join(HOME, "scripts", "ict_overlay_build.py")))
chk("out dir", os.path.isdir(D))
files = [f for f in os.listdir(D) if f.endswith(".json") and not f.startswith("_")] if os.path.isdir(D) else []
chk("14 json", len(files) >= 14, str(len(files)))
nv = os.path.join(D, "NVDA_1d.json")
if os.path.exists(nv):
    p = json.load(open(nv, encoding="utf-8"))
    chk("1d killzones empty", p.get("killzones") == [], str(p.get("killzones")))
    chk("status ready", p.get("status") == "ready", str(p.get("status")))
    chk("modules 5", len(p.get("modules") or []) == 5)
    chk("markers", len(p.get("markers") or []) > 0, str(len(p.get("markers") or [])))
    chk("read_only", p.get("read_only") is True)
else:
    chk("NVDA_1d.json", False)
w1 = os.path.join(D, "NVDA_1wk.json")
if os.path.exists(w1):
    p = json.load(open(w1, encoding="utf-8"))
    chk("1wk killzones empty", p.get("killzones") == [])
else:
    chk("NVDA_1wk.json", False)
chk("dashboard ict_overlay.json", os.path.exists(os.path.join(HOME, "services/runtime/dashboard/data/ict_overlay.json")))
try:
    t0 = time.time()
    r = json.loads(urllib.request.urlopen("http://127.0.0.1:8082/api/investment/ict-overlay", timeout=10).read().decode())
    ms = (time.time() - t0) * 1000
    chk("api ready", r.get("status") == "ready", str(r.get("status")))
    chk("api <=50ms", ms <= 50, "%.1fms" % ms)
    chk("api modules", len(r.get("modules") or []) == 5)
except Exception as e:
    chk("api", False, str(e)[:120])

print("VERDICT", "OK" if not fails else "FAIL", "pass=%d fail=%d" % (len(oks), len(fails)))
for f in fails:
    print("  FAIL:", f)
sys.exit(0 if not fails else 1)
