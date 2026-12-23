#!/usr/bin/env python3
"""CORE-009 hub: absorbed watch/nightly timers. TIMER_MERGE_V1=0 disables hub (rollback: re-enable archived originals)."""
import fcntl, json, os, subprocess, sys, time
from datetime import datetime
from pathlib import Path
HOME = Path.home()
ITEMS = {
 "bridge-watchdog": [str(HOME/".local/bin/bridge_watchdog")],
 "service_watchdog": ["/usr/bin/python3", str(HOME/".hermes/scripts/service_watchdog.py")],
 "hq-checks": ["/usr/bin/flock","-n","-E","0","/tmp/hermes_heavy_cpu.flock","/usr/bin/python3",str(HOME/".hermes/scripts/hq_check_all.py")],
 "state-heal": ["/usr/bin/python3", str(HOME/".hermes/scripts/state_heal.py"), "--apply"],
 "nightly-full-qa": ["/usr/bin/python3", str(HOME/".hermes/scripts/nightly_full_qa.py"), "--label", "nightly"],
}
GROUPS = {"watch": ["bridge-watchdog","service_watchdog","hq-checks","state-heal"],
          "nightly": ["nightly-full-qa"]}
def run(names):
    if os.getenv("TIMER_MERGE_V1","1") == "0":
        print("TIMER_MERGE_V1=0 hub disabled"); return 0
    lock = open("/tmp/timer_hub_core009.lock","w")
    try: fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: print("SKIP_LOCKED"); return 0
    results=[]; worst=0; t0=time.monotonic()
    throttle={"hq-checks":900,"state-heal":600}
    stampdir=HOME/".hermes/state"; stampdir.mkdir(parents=True,exist_ok=True)
    if len(names)>1:
        kept=[]
        for n in names:
            f=stampdir/f"hub_core009_{n}.ts"
            try: last=float(f.read_text())
            except Exception: last=0
            if n in throttle and time.time()-last < throttle[n]:
                print(f"{n}: throttled"); continue
            kept.append(n)
        names=kept
    for n in names:
        (stampdir/f"hub_core009_{n}.ts").write_text(str(time.time()))
        try:
            r=subprocess.run(ITEMS[n], capture_output=True, text=True, timeout=600)
            rc=r.returncode; tail=(r.stdout+r.stderr)[-300:]
        except Exception as e:
            rc=1; tail=type(e).__name__
        # EXIT_CONTRACT_V1: 0 ok, 2 warn, 1 fail; map other rc to 1
        norm = rc if rc in (0,2) else 1
        if norm==1: worst=1
        elif norm==2 and worst==0: worst=2
        results.append({"name":n,"rc":rc,"tail":tail})
        print(f"{n}: rc={rc}")
    d=HOME/".hermes/state/receipts"; d.mkdir(parents=True,exist_ok=True)
    (d/"hub_core009.json").write_text(json.dumps({"ts":datetime.now().isoformat(timespec="seconds"),"rc":worst,"elapsed_ms":int((time.monotonic()-t0)*1000),"results":results},ensure_ascii=False,indent=1),encoding="utf-8")
    return worst
if __name__=="__main__":
    if "--list" in sys.argv:
        print("CORE009_ITEMS:", ",".join(ITEMS)); raise SystemExit(0)
    only=[a.split("=",1)[1] for a in sys.argv if a.startswith("--only=")]
    grp=[a.split("=",1)[1] for a in sys.argv if a.startswith("--group=")]
    names=only or (GROUPS.get(grp[0],[]) if grp else [])
    if not names or any(n not in ITEMS for n in names): print("usage --only=<item>|--group=watch|nightly"); raise SystemExit(1)
    raise SystemExit(run(names))
