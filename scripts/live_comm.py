#!/usr/bin/env python3
"""실시간 양방향 일꾼 소통기 (0토큰 팩트 상태 응답 + ASK 시 즉시 기동)."""
import argparse
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import ticket_wake as tw  # noqa: E402
import live_redis_bus as lrb  # noqa: E402

TB_EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/team_bus/events.jsonl")
LOCAL_STATE = Path.home() / ".hermes/state/live_comm_seen.json"

# ---------- 261227 ZERO_TOKEN_POLL_REPLACE_V1 ②: last_seen_event_id 워터마크 ----------
# 기존 bus watcher(poll_asks, hermes-live-comm.timer)에 얹는다. 새 타이머·데몬 0.
# 필터: to=gemini_agent | topic=#코어 · 자가 발신(from=gemini_agent) 제외 · heartbeat 제외
# 무변동 0건 → 무음 rc=0 · 유변동 1건+ → flock + tmp(fsync) + os.replace 원자 전진 · 예외 → HOLD
ZPR_WATERMARK = Path(os.environ.get(
    "ZERO_POLL_WATERMARK_PATH", str(Path.home() / ".hermes/state/last_seen_event_id.json")))
ZPR_EVENTS_FILE = os.environ.get("ZERO_POLL_EVENTS_FILE", "")


def _zpr_on() -> bool:
    """ZERO_TOKEN_POLL_REPLACE_V1=0 → 1초 롤백(워터마크 필터 미동작)."""
    return os.environ.get("ZERO_TOKEN_POLL_REPLACE_V1", "1").strip() != "0"


def _zpr_id_key(eid: str, ts: str = "") -> tuple:
    m = re.match(r"^tb_(\d+)_\d+$", str(eid or ""))
    if m:
        return (int(m.group(1)), str(eid))
    t = 0
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            t = int(time.mktime(time.strptime(str(ts)[:19], fmt)) * 1000)
            break
        except Exception:
            continue
    return (t, str(eid))


def _zpr_load_items() -> list:
    """기존 team_bus Redis 저장소(받은편지함·#코어 토픽)를 읽기 전용으로만 읽는다."""
    if ZPR_EVENTS_FILE:
        raw = Path(ZPR_EVENTS_FILE).read_text(encoding="utf-8")
        chunks = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    else:
        chunks = []
        for key, stop in (("team:inbox:gemini_agent", "199"), ("team:topic:#코어", "399")):
            r = subprocess.run(["redis-cli", "--raw", "LRANGE", key, "0", stop],
                               capture_output=True, text=True, timeout=5)
            if r.returncode != 0:
                raise RuntimeError("redis %s rc=%s" % (key, r.returncode))
            chunks += [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip().startswith("{")]
    items, bad = [], 0
    for ln in chunks:
        if not ln.startswith("{"):
            continue
        try:
            items.append(json.loads(ln))
        except Exception:
            bad += 1
    if chunks and not items:
        raise RuntimeError("bus parse_fail bad=%d" % bad)
    return items


def _zpr_state() -> dict:
    if not ZPR_WATERMARK.is_file():
        return {}
    d = json.loads(ZPR_WATERMARK.read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("watermark state not a dict")
    return d


def _zpr_save(eid: str, ms: int) -> None:
    """flock + 임시파일(fsync) + os.replace 원자 저장."""
    ZPR_WATERMARK.parent.mkdir(parents=True, exist_ok=True)
    with open(str(ZPR_WATERMARK) + ".flock", "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            prev = _zpr_state()
        except Exception:
            prev = {}
        data = {"last_seen_event_id": eid, "last_seen_event_ms": int(ms),
                "updated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "source": "live_comm.bus_watermark", "v": 1,
                "advanced_count": int(prev.get("advanced_count") or 0) + 1}
        tmp = Path(str(ZPR_WATERMARK) + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ZPR_WATERMARK)
        dfd = os.open(str(ZPR_WATERMARK.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def poll_gemini_watermark(dry: bool = False) -> dict:
    """② #코어·gemini_agent 지시 수신 워터마크 필터 (0토큰·읽기 전용)."""
    if not _zpr_on():
        return {"ok": True, "skipped": "ZERO_TOKEN_POLL_REPLACE_V1=0"}
    try:
        items = _zpr_load_items()
        cand = []
        for e in items:
            if not isinstance(e, dict):
                continue
            to = e.get("to")
            to_list = [str(x) for x in to] if isinstance(to, (list, tuple)) else [str(to or "")]
            topic = str(e.get("topic") or "")
            if not (("gemini_agent" in to_list) or topic == "#코어"):
                continue
            if str(e.get("from") or "").strip() == "gemini_agent":
                continue
            kind = str(e.get("kind") or "").strip().lower()
            summ = str(e.get("summary") or "")
            if kind == "heartbeat" or "heartbeat" in summ.lower():
                continue
            eid = str(e.get("id") or "").strip()
            if not eid:
                continue
            cand.append((_zpr_id_key(eid, str(e.get("ts") or "")), eid, e))
        cand.sort(key=lambda x: x[0])
        st = _zpr_state()
        wm_id = str(st.get("last_seen_event_id") or "")
        if not wm_id:
            if not cand:
                return {"ok": True, "new": 0, "baseline": None}
            newest = cand[-1]
            if not dry:
                _zpr_save(newest[1], newest[0][0])
            return {"ok": True, "new": 0, "baseline": newest[1]}
        wm_ms = st.get("last_seen_event_ms")
        if wm_ms is None:
            wm_ms = _zpr_id_key(wm_id, "")[0]
        wm_key = (int(wm_ms), wm_id)
        new = [c for c in cand if c[0] > wm_key]
        if not new:
            return {"ok": True, "new": 0, "last_seen_event_id": wm_id}
        newest = new[-1]
        if not dry:
            _zpr_save(newest[1], newest[0][0])
        return {"ok": True, "new": len(new), "last_seen_event_id": newest[1],
                "last_summary": str(newest[2].get("summary") or "")[:80], "dry": bool(dry)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "hold": True, "new": 0,
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}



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
    # 261227 ②: #코어·gemini_agent 지시 수신 워터마크(신규 0건이면 무음)
    try:
        _zpr = poll_gemini_watermark()
        if _zpr.get("new"):
            print("GEMINI_WM_NEW: new=%s last=%s %s" % (
                _zpr.get("new"), _zpr.get("last_seen_event_id"), str(_zpr.get("last_summary") or "")[:60]))
        elif _zpr.get("hold"):
            print("GEMINI_WM_HOLD: %s" % str(_zpr.get("error") or "")[:120])
    except Exception as _ze:
        print("GEMINI_WM_HOLD: %s" % str(_ze)[:120])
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
    ap.add_argument("--gemini-watermark", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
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
    elif args.gemini_watermark:
        _res = poll_gemini_watermark(dry=args.dry_run)
        if _res.get("new") or _res.get("hold") or _res.get("baseline") or args.dry_run or not _res.get("ok"):
            print(json.dumps(_res, ensure_ascii=False))
        sys.exit(0 if _res.get("ok") else 1)
    else:
        ap.print_help()
