#!/usr/bin/env python3
"""261228-403 검증: zr_hygiene.r84_token_spike_guard est:true 추정행 분리."""
import json, os, py_compile, sys, tempfile
from datetime import datetime, timedelta

TARGET = "/home/fred9303/.hermes/scripts/zr_modules/zr_hygiene.py"
sys.path.insert(0, "/home/fred9303/.hermes/scripts")

py_compile.compile(TARGET, doraise=True)

import zr_modules.zr_hygiene as zh

os.environ.pop("R84_OFF", None)
os.environ.pop("ZERO_AUTO2_OFF", None)
os.environ.pop("R84_IGNORE_EST_V1", None)

now = datetime.now().astimezone()


def rec(ts, out, agent="caller_a", est=None):
    d = {"ts": ts.isoformat(), "in": 0, "out": out, "agent": agent}
    if est is not None:
        d["est"] = est
    return d


def run(rows, env_ignore=None):
    tmp = tempfile.mkdtemp(prefix="r84estv_")
    up = os.path.join(tmp, "usage.jsonl")
    with open(up, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    if env_ignore is None:
        os.environ.pop("R84_IGNORE_EST_V1", None)
    else:
        os.environ["R84_IGNORE_EST_V1"] = env_ignore
    res = zh.r84_token_spike_guard(apply=False, _usage_path=up, _state_path=os.path.join(tmp, "state.json"),
                                   _summary_path=os.path.join(tmp, "sum.json"))
    os.environ.pop("R84_IGNORE_EST_V1", None)
    return res


fails = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


rows = [rec(now - timedelta(minutes=i), 1000, "google_news_digest", est=True) for i in range(20)]
r = run(rows)
check("est_only_no_alert_default", r["detail"] == [])
check("est_only_1h_zero", "1h=0 " in r["summary"])
check("est_only_est24h_20", "est24h=20" in r["summary"])
r = run(rows, "0")
check("rollback_alert", any("1h토큰급증=20000" in a for a in r["detail"]))
rows3 = [rec(now - timedelta(minutes=i), 2000, "caller_a") for i in range(10)] + rows
r = run(rows3)
check("normal_alert_still_fires", any("1h토큰급증=20000" in a for a in r["detail"]))
check("normal_plus_est_excludes_est", "24h=20000 " in r["summary"])
rows4 = [rec(now - timedelta(hours=3), 5000, "x", est=True) for _ in range(4)]
r = run(rows4)
check("est_24h_only", "est24h=4" in r["summary"] and "1h=0 " in r["summary"] and r["detail"] == [])
rows5 = [rec(now - timedelta(minutes=1), 100, "", est=True)]
r = run(rows5)
check("est_empty_agent_counted", "empty24h=1" in r["summary"])
rows6 = [rec(now - timedelta(minutes=i), 1000, "a", est="true") for i in range(20)]
r = run(rows6)
check("est_string_true", r["detail"] == [] and "est24h=20" in r["summary"])

print("RESULT:", "ALL_PASS" if not fails else "FAILED:" + ",".join(fails), "| est24h_real=", r["summary"])
sys.exit(1 if fails else 0)
