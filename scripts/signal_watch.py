#!/usr/bin/env python3
import json, os, sys, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
STATE = "/tmp/signal_watch_state.json"

def main():
    H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
    d = json.loads(urllib.request.urlopen("http://127.0.0.1:8082/api/home/snapshot", timeout=5).read().decode())
    sig = d.get("signals") or d.get("pending_signals") or d.get("signal_count") or 0
    cnt = len(sig) if isinstance(sig, list) else int(sig) if isinstance(sig, (int, float)) else 0
    prev = json.load(open(STATE)) if os.path.exists(STATE) else {"cnt": 0}
    if cnt > prev.get("cnt", 0):
        req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({"source":"hermes","task":"8082 새 투자 시그널","status":"warn","summary":f"대기 시그널 {cnt}건 감지 (8082 대시보드 확인 필요)"}).encode(), headers=H)
        try: urllib.request.urlopen(req, timeout=5)
        except Exception: pass
    json.dump({"cnt": cnt}, open(STATE, "w"))
    print(json.dumps({"ok": True, "signal_cnt": cnt}))

if __name__ == "__main__":
    # 261220-379: 도움말/오타 인자에도 시그널 조회·상태 저장·알림이 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: signal_watch.py  (무인자만 신호 감시자 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    main()
