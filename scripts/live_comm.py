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

TB_EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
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


# ══════════ 261228-CONTROL-CORE-SLIM-2 (슬롯3): poll_asks 서브프로세스 10회 → Redis 파이프라인 0회 ══════════
# 실측(전): live_comm.py --poll-asks 1회 = subprocess 10회(redis-cli 2 + team_bus.py inbox 8명),
#   벽 7.1초 · CPU 1.43초, systemd 타이머 2분 주기로 반복.
# 해법: RESP2 소켓 1연결 파이프라인으로 인박스 8명 + #코어 워터마크를 읽고, team_bus.py inbox 가 하던
#   ack 부작용(q:team:ack_wait→q:team:acked · q:team:ack_stats · team:ack:last)을 같은 규칙으로 재현한다
#   (감사 답장/회신 ack 누락 0 — ticket_wake_core._team_bus_acked_since 가 읽는 값 그대로).
# 롤백: LIVE_COMM_PIPE_V1=0 → 종전 subprocess 경로 100% 그대로(1초 원복).
def _lc_pipe_on() -> bool:
    return os.environ.get("LIVE_COMM_PIPE_V1", "1").strip() != "0"


def _lc_resp_encode(cmd) -> bytes:
    out = [b"*%d\r\n" % len(cmd)]
    for a in cmd:
        b = a if isinstance(a, bytes) else str(a).encode("utf-8")
        out.append(b"$%d\r\n%s\r\n" % (len(b), b))
    return b"".join(out)


def _lc_resp_read(f) -> str:
    line = f.readline()
    if not line:
        raise OSError("redis eof")
    t, body = line[:1], line[1:-2]
    if t in (b"+", b"-"):
        return body.decode("utf-8", "replace")
    if t == b":":
        return body.decode("ascii", "replace")
    if t == b"$":
        n = int(body)
        if n < 0:
            return ""
        data = f.read(n + 2)
        if len(data) < n + 2:
            raise OSError("redis short read")
        return data[:n].decode("utf-8", "replace")
    if t == b"*":
        n = int(body)
        if n < 0:
            return ""
        return "\n".join(_lc_resp_read(f) for _ in range(n))
    raise OSError("redis bad reply")


def _lc_pipe(cmds, timeout: float = 8.0) -> list:
    """RESP2 소켓 1연결 파이프라인 — team_bus _tb_fast_pipe 와 같은 응답 규칙."""
    import socket
    host = os.environ.get("TEAM_BUS_REDIS_HOST", "127.0.0.1")
    port = int(os.environ.get("TEAM_BUS_REDIS_PORT", "6379"))
    payload = b"".join(_lc_resp_encode(c) for c in cmds)
    s = socket.create_connection((host, port), timeout=timeout)
    try:
        s.settimeout(timeout)
        s.sendall(payload)
        f = s.makefile("rb")
        try:
            out = []
            for _ in cmds:
                try:
                    out.append(_lc_resp_read(f).strip())
                except Exception:
                    break
            return out
        finally:
            try:
                f.close()
            except Exception:
                pass
    finally:
        try:
            s.close()
        except Exception:
            pass


def _lc_retired_set():
    try:
        with open(os.path.expanduser("~/.hermes/registry/teams.json"), encoding="utf-8") as _f:
            _d = json.load(_f)
        return set(_d.get("retired") or []) | {"조율팀", "gemini_2", "gemini_3", "gemini_4", "gemini_5"}
    except Exception:
        return {"조율팀", "gemini_2", "gemini_3", "gemini_4", "gemini_5"}


def _lc_pipe_inboxes(agents, seen) -> int:
    """team_bus.py inbox N회 subprocess 를 소켓 1연결 파이프라인으로 대체(같은 내용·같은 ack 부작용)."""
    cmds = [("LRANGE", "team:inbox:" + ag, "0", "19") for ag in agents]
    cmds.append(("HKEYS", "q:team:ack_wait"))
    res = _lc_pipe(cmds, timeout=8.0)
    if len(res) < len(cmds):
        raise OSError("redis pipeline short reply %d/%d" % (len(res), len(cmds)))
    ack_keys = [k for k in (res[-1] or "").splitlines() if k]
    retired = _lc_retired_set()
    now_ts = str(time.time())
    # 1) 받은편지함에 줄이 있는(퇴역명이 아닌) 일꾼의 ack 부작용 = team_bus.py inbox 패스트패스와 같은 규칙.
    ack_cmds = []
    for idx, ag in enumerate(agents):
        out = res[idx] or ""
        if not out.strip():
            continue
        w = (ag or "").strip().lstrip("@")
        if not w or w in retired:
            continue
        hits = [k for k in ack_keys if k.startswith(w + "|")]
        ack_cmds.append((w, hits))
    if ack_cmds:
        flat = []
        for w, hits in ack_cmds:
            for k in hits:
                flat += [("HDEL", "q:team:ack_wait", k), ("HSET", "q:team:acked", k, now_ts)]
        outs = _lc_pipe(flat, timeout=8.0) if flat else []
        tail = []
        pos = 0
        for w, hits in ack_cmds:
            moved = 0
            for k in hits:
                if pos < len(outs) and outs[pos] == "1":
                    moved += 1
                pos += 2
            if moved:
                tail.append(("HINCRBY", "q:team:ack_stats", "by_team_bus", str(moved)))
            tail.append(("HSET", "team:ack:last", w, json.dumps(
                {"at": time.strftime("%F %T"), "note": "inbox_read", "moved": moved}, ensure_ascii=False)))
        if tail:
            _lc_pipe(tail, timeout=8.0)
    # 2) [ASK] 라인 → 쉬고 있는 일꾼이면 즉시 깨운다(종전 poll_asks 와 같은 판정·같은 seen).
    woke_cnt = 0
    for idx, ag in enumerate(agents):
        out = res[idx] or ""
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
    return woke_cnt


def _zpr_load_items() -> list:
    """기존 team_bus Redis 저장소(받은편지함·#코어 토픽)를 읽기 전용으로만 읽는다."""
    if ZPR_EVENTS_FILE:
        raw = Path(ZPR_EVENTS_FILE).read_text(encoding="utf-8")
        chunks = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    else:
        chunks = []
        keys = (("team:inbox:gemini_agent", "199"), ("team:topic:#코어", "399"))
        _got = None
        if _lc_pipe_on():
            try:
                _got = _lc_pipe([("LRANGE", k, "0", s) for k, s in keys], timeout=5.0)
            except Exception:
                _got = None
        if _got is not None and len(_got) == len(keys):
            for _raw in _got:
                chunks += [ln.strip() for ln in (_raw or "").splitlines() if ln.strip().startswith("{")]
        else:
            for key, stop in keys:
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


def _comms3_contract():
    """261228 COMMS_3LAYER_V1: 통신 3단(공지·요청·영수증) + 클라우드 봉투 계약 어댑터(관측 전용 · 차단 0).

    요청(ASK/REPLY) 계층 판정만 빌려 쓴다. 발신·깨우기 동작은 종전과 동일하다.
    롤백(1초): COMMS_3LAYER_V1=0 → None(종전 그대로, 호출 0).
    """
    if os.environ.get("COMMS_3LAYER_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    try:
        from zr_modules import comms_3layer_contract as _c3
        return _c3
    except Exception:
        return None


def ask_worker(agent: str, msg: str, wake: bool = True, sender: str = "pickle_3") -> dict:
    fact = live_fact(agent)
    _c3 = _comms3_contract()
    _req3 = None
    if _c3 is not None:
        try:  # 261228 COMMS_3LAYER_V1 요청 계층 — 요청 ID 해시·구조 판정(관측 전용, 차단 0)
            _req3 = _c3.request_decision(agent, msg, sender=sender, wake=wake)
        except Exception:
            _req3 = None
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
    out = {"ok": r.returncode == 0, "fact": fact, "woke_now": woke, "bus": r.stdout.strip()}
    if _req3 is not None:
        out["comms3"] = _req3
    return out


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
    _pipe_ok = False
    if _lc_pipe_on():
        try:
            woke_cnt = _lc_pipe_inboxes(_agents, seen)
            _pipe_ok = True
        except Exception as _pe:
            print("POLL_ASKS_PIPE_FALLBACK: %s: %s" % (type(_pe).__name__, str(_pe)[:100]))
    if not _pipe_ok:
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
