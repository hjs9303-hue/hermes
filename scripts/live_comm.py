#!/usr/bin/env python3
"""실시간 양방향 일꾼 소통기 (0토큰 팩트 상태 응답 + ASK 시 즉시 기동)."""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import ticket_wake as tw  # noqa: E402
import live_redis_bus as lrb  # noqa: E402

TB_EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/team_bus/events.jsonl")
LOCAL_STATE = Path.home() / ".hermes/state/live_comm_seen.json"


def live_fact(agent: str) -> dict:
    """폴더 추측 없이 /api/worker-status + ps + worker_status/*.json 3종 팩트만 반환."""
    ws_map = {}
    try:
        raw = urllib.request.urlopen("http://127.0.0.1:8082/api/worker-status", timeout=5).read().decode("utf-8")
        for w in (json.loads(raw).get("workers") or []):
            wid = w.get("id") or w.get("name") or w.get("worker")
            if wid:
                ws_map[wid] = w
    except Exception:
        pass
    # Map English id -> Korean name in /api/worker-status if needed
    kr_alias = {
        "keyring": "키링1", "keyring_2": "키링2", "keyring_3": "키링3",
        "keyring_4": "키링4", "keyring_5": "키링5",
        "muse": "뮤즈1", "muse_2": "뮤즈2", "muse_3": "뮤즈3", "muse_4": "뮤즈4",
        "pickle_3": "피클3", "pickle_4": "피클4",
    }
    w = ws_map.get(agent) or ws_map.get(kr_alias.get(agent, "")) or {}
    js_p = Path.home() / ".hermes/worker_status" / f"{agent}.json"
    js = json.loads(js_p.read_text(encoding="utf-8", errors="ignore")) if js_p.exists() else {}
    return {
        "agent": agent,
        "status": js.get("status") or w.get("status") or "unknown",
        "pid_alive": bool(w.get("agent_pid_alive")) or bool(lrb.is_alive(agent)),
        "quota_dead": bool(tw._quota_dead(agent)),
        "ticket": js.get("ticket") or w.get("ticket") or "-",
        "updated_at": js.get("updated_at") or "-",
    }


def ask_worker(agent: str, msg: str, wake: bool = True, sender: str = "pickle_3") -> dict:
    fact = live_fact(agent)
    r = subprocess.run(
        ["python3", str(Path.home() / ".hermes/scripts/team_bus.py"), "publish", agent, f"[ASK] {msg}", sender],
        capture_output=True, text=True
    , timeout=60)
    try:  # 긴급지시 큐+이벤트(기존 team_bus 병행, 플래그 OFF 시 무동작)
        lrb.push_urgent(agent, msg)
        lrb.publish_event("ask", agent, note=msg)
    except Exception:
        pass
    woke = False
    if wake and not fact["pid_alive"] and not fact["quota_dead"]:
        woke = bool(tw.start_wake(agent, dry=False))
    return {"ok": r.returncode == 0, "fact": fact, "woke_now": woke, "bus": r.stdout.strip()}


def poll_asks() -> int:
    """team_bus inbox에서 미확인 [ASK]를 0토큰 스캔해 대상 일꾼이 쉬고 있으면 즉시 깨운다."""
    try:
        lrb.heartbeat("live_comm", state="polling")
    except Exception:
        pass
    seen = set()
    if LOCAL_STATE.exists():
        try:
            seen = set(json.loads(LOCAL_STATE.read_text(encoding="utf-8")))
        except Exception:
            seen = set()
    woke_cnt = 0
    _agents = (
        ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_4")
        if os.environ.get("LEGACY_PATH_047", "1") != "0"
        else ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_3", "muse_4")
    )
    for ag in _agents:
        r = subprocess.run(
            ["python3", str(Path.home() / ".hermes/scripts/team_bus.py"), "inbox", ag],
            capture_output=True, text=True
        , timeout=60)
        out = r.stdout or ""
        if "[ASK]" not in out:
            continue
        for line in out.splitlines():
            if "[ASK]" in line and '"id":' in line:
                try:
                    ev = json.loads(line.split("inbox=")[-1].strip())
                    eid = ev.get("id")
                except Exception:
                    eid = line[:60]
                if eid in seen:
                    continue
                seen.add(eid)
                f = live_fact(ag)
                if not f["pid_alive"] and not f["quota_dead"]:
                    if tw.start_wake(ag, dry=False):
                        woke_cnt += 1
    LOCAL_STATE.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_STATE.write_text(json.dumps(list(seen)[-200:], ensure_ascii=False), encoding="utf-8")
    print(f"POLL_ASKS_DONE: woke={woke_cnt}")
    return woke_cnt


def selftest():
    f = live_fact("keyring_2")
    assert "pid_alive" in f and "quota_dead" in f
    print("LIVE_COMM_SELFTEST_OK:", json.dumps(f, ensure_ascii=False))


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fact", help="check 3-way live fact for agent")
    ap.add_argument("--ask", nargs=2, metavar=("AGENT", "MSG"))
    ap.add_argument("--no-wake", action="store_true")
    ap.add_argument("--poll-asks", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
    elif args.fact:
        print(json.dumps(live_fact(args.fact), ensure_ascii=False))
    elif args.ask:
        print(json.dumps(ask_worker(args.ask[0], args.ask[1], wake=not args.no_wake), ensure_ascii=False))
    elif args.poll_asks:
        poll_asks()
    else:
        ap.print_help()
