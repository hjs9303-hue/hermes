#!/usr/bin/env python3
import glob, os
base = "/home/fred9303/.hermes/local_queue/백로그_큐"
found = []
for tid in ("261223-83", "261223-84", "261223-85"):
    hits = [f for f in glob.glob(base + "/대기/*" + tid + "*") + glob.glob(base + "/진행중/*") + glob.glob(base + "/진행중/*/*" + tid + "*") if tid in f]
    found.append(bool(hits))
assert all(found), found
mod = "/home/fred9303/.hermes/scripts/zr_modules/advisor_pipeline_v2.py"
assert os.path.isfile(mod) and os.path.getsize(mod) > 1000
print("SPLIT_OK tickets=%d/3 advisor_pipeline_v2=%dB" % (sum(found), os.path.getsize(mod)))
