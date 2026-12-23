#!/usr/bin/env python3
import json, os, subprocess, sys, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
STATE = "/tmp/n100_watch_state.json"
def main():
    failed = subprocess.check_output(["systemctl", "--user", "--failed", "--no-legend"], text=True, timeout=60).strip().splitlines()
    load1 = os.getloadavg()[0]
    prev = json.load(open(STATE)) if os.path.exists(STATE) else {}
    cur = {"failed": len(failed), "high_load": load1 > 20.0}
    if cur != prev and (cur["failed"] > 0 or cur["high_load"]):
        msg = f"N100 감시 알림: failed_units={len(failed)}, load1={load1:.1f}"
        req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({"source":"hermes","task":"N100 상태 경고","status":"warn","summary":msg}).encode(), headers={"Authorization":"Bearer " + _hs_read("factory_supervisor"),"Content-Type":"application/json"})
        try: urllib.request.urlopen(req, timeout=5)
        except Exception: pass
    json.dump(cur, open(STATE, "w"))
    print(json.dumps(cur))
if __name__ == "__main__":
    # 261220-387: 도움말/오타 인자에도 실패 유닛 조회·상태 저장·알림이 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: n100_watch.py  (무인자만 N100 상태 감시자 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    main()
