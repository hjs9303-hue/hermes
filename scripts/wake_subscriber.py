#!/usr/bin/env python3
"""Redis 깨우기 채널 -> 담당자 즉시 기동. 쿨다운으로 폭주 방지."""
import json, os, subprocess, sys, time
import redis

# 261217-59 (지우님 승인 #36357): 피클1(pickle)은 '지우님 결재/진짜 비상' 전용.
# 내부 교통정리 이벤트는 피클1을 깨우지 않고 총괄팀(muse)에게 넘긴다. 피클1 쿨다운 30분.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from pickle1_wake_gate import is_pickle1, decide_wake
except Exception:
    is_pickle1 = lambda n: str(n or "").strip().lower() in ("pickle", "pickle_1")
    decide_wake = lambda rec, name="pickle": {"allow": True, "reason": "gate 없음", "route": None}
# 261220-1051: 인자가 있으면 상시 대기에 들어가지 않는다(도움말 확인하다 중복 기동 방지)
if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: wake_subscriber.py  (인자 없이 상시 실행) / --stats (시간당 깨우기 통계)")
        raise SystemExit(0)
    if sys.argv[1] != "--stats":
        print("사용법: wake_subscriber.py  (인자 없이 상시 실행)", file=sys.stderr)
        raise SystemExit(2)
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=None)
COOLDOWN = 300
PICKLE1_COOLDOWN = 1800  # 261217-59: 피클1 협업 감시 30분 주기
SKIP_WHO = {"nvidia_team", "openrouter_team", "any", "all", "전체", "모두",
            "총괄팀", "실행팀", "지원팀", "미정", "unknown"}
last = {}

# 261220-WAKE2: 깨우지 못한 쪽지는 조용히 버리지 않고 실패 기록을 남긴다.
# (쿨다운/부하게이트 스킵, flock 잠금으로 실제 기동 못 한 경우 포함)
WAKE_FAIL_LOG = os.path.expanduser("~/.hermes/state/wake_fail.log")
def record_wake_fail(who, reason):
    try:
        os.makedirs(os.path.dirname(WAKE_FAIL_LOG), exist_ok=True)
        with open(WAKE_FAIL_LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), who, reason))
    except Exception:
        pass
    try:
        r.hset("q:team:wake_fail", who, json.dumps(
            {"ts": time.time(), "reason": reason}, ensure_ascii=False))
        r.expire("q:team:wake_fail", 3 * 24 * 3600)
    except Exception:
        pass
    print("wake_fail", who, reason, flush=True)

# ---------- 261225-87탄: 자동 ack + 지연 재시도 DLQ (TEAM_BUS_AUTO_ACK=0 즉시 롤백) ----------
def _auto_ack_enabled():
    return os.environ.get("TEAM_BUS_AUTO_ACK", "1") != "0"


def _auto_ack_delivered(who, eid):
    """실제 배달 성공 순간 기계가 자동 ack (공지 수신표·ack_wait→acked·DLQ 완료)."""
    if not _auto_ack_enabled() or not eid:
        return None
    try:
        import team_bus as _tb
        res = _tb.auto_ack(who, eid)
        if res.get("ok"):
            print(f"auto_ack {who} {eid} moved={res.get('moved')} notice={res.get('notice_acked')}", flush=True)
        return res
    except Exception as e:  # noqa: BLE001 - 자동 ack 실패가 깨우기를 막지 않는다
        print("auto_ack_write error", e, flush=True)
        return None


def _enqueue_retry(who, payload, reason):
    """쿨다운·부하·잠금·기동오류로 못 깨운 소식을 DLQ에 넣어 지연 재시도한다."""
    if not _auto_ack_enabled():
        return None
    try:
        import team_bus as _tb
        res = _tb.enqueue_retry(who, payload, reason)
        if res.get("ok") and not res.get("duplicate"):
            print(f"retry_dlq enqueue {who} {res.get('key')} {reason}", flush=True)
        return res
    except Exception as e:  # noqa: BLE001
        print("retry_dlq enqueue error", e, flush=True)
        return None


def _tick_retry(last_tick, interval=15.0):
    """ps.get_message 타임아웃마다 불려 기한 지난 DLQ를 재발송한다(새 데몬 0개)."""
    now = time.time()
    if now - last_tick < interval:
        return last_tick
    try:
        import team_bus as _tb
        res = _tb.process_retry_dlq(limit=20)
        if res.get("retried_count") or res.get("dead_count"):
            print(f"retry_dlq tick retried={res.get('retried_count')} dead={res.get('dead_count')}", flush=True)
    except Exception as e:  # noqa: BLE001
        print("retry_dlq tick error", e, flush=True)
    try:
        _wk_flush()
    except Exception as e:  # noqa: BLE001
        print("wk_flush error", e, flush=True)
    return now


def _lock_held(who):
    """agent_wake flock 이 이미 잡혀 있으면 True (기동해도 아무 일 안 일어남)."""
    import fcntl
    try:
        fd = os.open("/tmp/agent-wake-%s.lock" % who, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        except OSError:
            return True
        finally:
            os.close(fd)
    except Exception:
        return False


def route(who, payload):
    """채널 대상 + payload -> (깨울 대상 또는 None, 이유). 피클1 게이트 포함(261217-59)."""
    if who in SKIP_WHO:
        return None, "skip:" + str(who)
    if is_pickle1(who):
        d = decide_wake(payload or {}, who)
        if not d.get("allow"):
            if d.get("route") == "muse":
                return "muse", "gate->muse:" + str(d.get("reason") or "")
            return None, "gate:" + str(d.get("reason") or "")
    return who, "ok"



def _h7_write_open_asks(who: str):
    if os.getenv("HIVE_REPLY_V1", "1") != "1":
        return
    try:
        tb = os.path.expanduser("~/.hermes/scripts/team_bus.py")
        out = subprocess.check_output(["python3", tb, "asks"], text=True, timeout=3, errors="ignore")
        opens = []
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                it = json.loads(line)
            except Exception:
                continue
            if it.get("status") == "open":
                opens.append(it)
        picked = opens[:3]
        dst = os.path.expanduser(f"~/.hermes/state/open_asks_{who}.txt")
        if picked:
            lines = ["[필수 응답 대기 질문 — 작업 전 먼저 team_bus.py reply <qid> 남길 것]"]
            for it in picked:
                lines.append(f"- {it.get('id')}: {str(it.get('summary') or '')[:120]}")
            open(dst, "w", encoding="utf-8").write(chr(10).join(lines) + chr(10))
        elif os.path.exists(dst):
            open(dst, "w", encoding="utf-8").write("")
    except Exception:
        pass

# ===== 261224-5YR-TOKEN-WASTE2 (2026-12-25): 깨우기 시간당 상한 + 비긴급 묶음 =====
# 롤백: WAKE_HOURLY_CAP=0 (상한 끄기)
import re as _re
WAKE_HOURLY_STATE = os.path.expanduser("~/.hermes/state/wake_hourly.json")
WAKE_HOURLY_CAP = int(os.environ.get("WAKE_HOURLY_CAP", "30"))
WAKE_BUNDLE_SEC = int(os.environ.get("WAKE_BUNDLE_SEC", "600"))
URGENT_RE = _re.compile(r"긴급|비상|막힘|차단|결정|중단|장애|다운|복구|실패|오류|urgent|blocked|decision")
_wk = {"window_start": 0.0, "count": 0, "by_cause": {}, "deferred": {}}

def _wk_load():
    global _wk
    try:
        with open(WAKE_HOURLY_STATE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            _wk = {"window_start": float(d.get("window_start") or 0),
                   "count": int(d.get("count") or 0),
                   "by_cause": dict(d.get("by_cause") or {}),
                   "deferred": dict(d.get("deferred") or {})}
    except Exception:
        pass

def _wk_save():
    try:
        os.makedirs(os.path.dirname(WAKE_HOURLY_STATE), exist_ok=True)
        tmp = WAKE_HOURLY_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_wk, f, ensure_ascii=False)
        os.replace(tmp, WAKE_HOURLY_STATE)
    except Exception:
        pass

def _wk_roll(now_ts=None):
    now_ts = now_ts if now_ts is not None else time.time()
    if now_ts - float(_wk.get("window_start") or 0) >= 3600:
        _wk["window_start"] = now_ts
        _wk["count"] = 0
        _wk["by_cause"] = {}

def _wk_cause(payload):
    p = payload or {}
    if p.get("ask"):
        return "ask"
    if p.get("kind") == "wake":
        return "bus_wake:" + str(p.get("topic") or "?")
    return "wake"

def _is_urgent(payload):
    p = payload or {}
    if str(p.get("urgency") or "").lower() in ("urgent", "blocked", "decision"):
        return True
    txt = str(p.get("summary") or "") + " " + str(p.get("topic") or "")
    return bool(URGENT_RE.search(txt))

def _wk_record(cause):
    _wk_roll()
    _wk["count"] = int(_wk.get("count") or 0) + 1
    bc = _wk.setdefault("by_cause", {})
    bc[cause] = int(bc.get(cause) or 0) + 1
    _wk_save()

def _wk_defer(who, payload):
    d = _wk.setdefault("deferred", {}).setdefault(who, [])
    d.append({"id": str((payload or {}).get("id") or ""),
              "summary": str((payload or {}).get("summary") or "")[:160],
              "ticket": str((payload or {}).get("ticket") or ""),
              "epoch": time.time(), "ts": time.strftime("%F %T")})
    if len(d) > 30:
        del d[:-30]
    _wk_save()
    return len(d)

def _wk_flush(now_ts=None):
    now_ts = now_ts if now_ts is not None else time.time()
    _wk_roll(now_ts)
    if WAKE_HOURLY_CAP > 0 and int(_wk.get("count") or 0) >= WAKE_HOURLY_CAP:
        return 0
    flushed = 0
    for who, items in list((_wk.get("deferred") or {}).items()):
        due = [x for x in items if now_ts - float(x.get("epoch") or now_ts) >= WAKE_BUNDLE_SEC]
        if not due:
            continue
        try:
            subprocess.Popen(
                ["/usr/bin/flock", "-n", "-E", "0", "/tmp/agent-wake-%s.lock" % who,
                 "/usr/bin/python3", "/home/fred9303/.hermes/scripts/agent_wake_run.py", who],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("wake_bundle", who, len(due), flush=True)
            _wk_record("bundle")
            flushed += 1
        except Exception as e:
            print("wake_bundle spawn error", e, flush=True)
            continue
        rest = [x for x in items if x not in due]
        if rest:
            _wk["deferred"][who] = rest
        else:
            _wk["deferred"].pop(who, None)
        _wk_save()
    return flushed


def _nerve_tick():
    """261225-P0-HIVE-REAL-WIRING: Stream 소비 + pending_done 즉시 drain.

    NERVE_BUS_V1=0(기본)이면 즉시 반환해 기존 동작이 1비트도 바뀌지 않는다.
    observe_only면 소비·기록만 하고 실제 깨우기/drain은 하지 않는다.
    """
    try:
        from zr_modules import nerve_bus as nb
    except Exception:
        return
    try:
        if not nb.enabled():
            return
        nb.watch_pending_done()
        events = nb.consume("wake_subscriber", count=10, block_ms=20)
        for ev in events:
            etype = str(ev.get("event_type") or "")
            target = str(ev.get("target") or ev.get("worker") or "").strip()
            if nb.observe_only():
                print("nerve_observe", etype, target, ev.get("event_id"), flush=True)
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if etype == "PENDING_DONE":
                try:
                    from zr_modules import workers_rail as _wr
                    _spawned = _wr.spawn_drain()
                except Exception as exc:  # noqa: BLE001
                    _spawned = False
                    print("nerve_drain_error", exc, flush=True)
                print("nerve_drain_pending", _spawned, flush=True)
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if etype not in ("WORKER_FAILURE", "WORKER_DELAY", "WORKER_STALL", "LEASE_EXPIRED",
                             "DEFER_CONFLICT", "HANDOFF"):
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if not target or target in SKIP_WHO:
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if _lock_held(target):
                record_wake_fail(target, "nerve_lock_held")
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if not nb.acquire_inflight(target, ev.get("event_id")):
                print("nerve_inflight_cap", target, etype, flush=True)
                continue
            now_ts = time.time()
            _wk_roll(now_ts)
            _pl = dict(ev.get("payload") or {})
            _urg = _is_urgent(_pl)
            if WAKE_HOURLY_CAP > 0 and not _urg and int(_wk.get("count") or 0) >= WAKE_HOURLY_CAP:
                print("nerve_wake_deferred_cap", target, etype, flush=True)
                continue
            try:
                subprocess.Popen(
                    ["/usr/bin/flock", "-n", "-E", "0", "/tmp/agent-wake-%s.lock" % target,
                     "/usr/bin/python3", "/home/fred9303/.hermes/scripts/agent_wake_run.py", target],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                r.hset("q:team:woken", target, now_ts)
                r.hdel("q:team:wake_fail", target)
                _wk_record("nerve:" + etype.lower())
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                print("nerve_wake", etype, target, ev.get("ticket") or "", flush=True)
            except Exception as exc:  # noqa: BLE001
                record_wake_fail(target, "nerve_spawn_error:%s" % str(exc)[:80])
    except Exception as exc:  # noqa: BLE001
        print("nerve_tick_error", str(exc)[:120], flush=True)


def main():
    ps = r.pubsub()
    ps.psubscribe("q:team:wake:*")
    _wk_load()
    _wk_roll(); _wk_save()
    print("wake subscriber start", flush=True)
    _last_retry_tick = 0.0
    while True:
        msg = ps.get_message(timeout=1.0)
        _last_retry_tick = _tick_retry(_last_retry_tick)
        _nerve_tick()
        if not msg or msg.get("type") != "pmessage":
            continue
        channel = msg.get("channel") or ""
        who = channel.rsplit(":", 1)[-1]
        if who in SKIP_WHO:
            continue
        try:
            payload = json.loads(msg.get("data") or "{}")
        except Exception:
            payload = {}
        # 261219 AA008: 기계 자동 받았음 — 받는 순간(사람 판단 전) 바로 기록
        _eid = str((payload or {}).get("id") or "")
        if _eid:
            try:
                _now = time.time()
                _k = "%s|%s" % (who, _eid)
                r.hset("q:team:auto_ack", _k, _now)
                try:
                    r.expire("q:team:auto_ack", 3 * 24 * 3600)
                except Exception:
                    pass
                _w = r.hget("q:team:ack_wait", _k)
                if _w:
                    _lat = max(0.0, (_now - float(_w)) * 1000.0)
                    r.rpush("q:team:auto_ack_lat_ms", "%.3f" % _lat)
                    r.ltrim("q:team:auto_ack_lat_ms", -500, -1)
            except Exception as _e:
                print("auto_ack error", _e, flush=True)
        if who.startswith("__test"):
            _auto_ack_delivered(who, _eid)
            print("auto_ack test", who, _eid, flush=True)
            continue
        who, _why = route(who, payload)
        if not who:
            print("skip:", _why, flush=True)
            continue
        if _why.startswith("gate->muse"):
            print("pickle1 gate -> 총괄팀(muse)에게 넘김:", _why, flush=True)
        now = time.time()
        cd = PICKLE1_COOLDOWN if is_pickle1(who) else COOLDOWN
        if now - last.get(who, 0) < cd:
            record_wake_fail(who, "cooldown_skip")  # 261220-WAKE2
            _enqueue_retry(who, payload, "cooldown_skip")
            continue
        # 이미 티켓 들고 있으면 깨우지 않음
        try:
            held = r.scard("q:inprogress:%s" % who)
        except Exception:
            held = 0
        # 261225: 양방향 통신(team_bus wake)은 MemAvailable>=512MB면 부하 게이트 우회 (ENV=0 롤백)
        try:
            import load_gate as _lg
            _g = _lg.check(persist=False)
            _bypass = os.environ.get("TEAM_BUS_WAKE_BYPASS_LOAD", "1") == "1"
            _mem_ok = float(_g.get("mem_available_mb") or 9999) >= 512.0
            if not _g.get("allowed", True) and not (_bypass and _mem_ok):
                _lgr = "load_gate_skip:" + str(_g.get("reason") or "")
                record_wake_fail(who, _lgr)  # 261220-WAKE2
                _enqueue_retry(who, payload, _lgr)
                continue
        except Exception:
            pass
        # 261220-WAKE2: flock 잠금 중이면 기동해도 무반응인데 woken 으로 오기록하던 구멍 차단
        if _lock_held(who):
            record_wake_fail(who, "lock_held")
            _enqueue_retry(who, payload, "lock_held")
            continue
        try:
            _cause = _wk_cause(payload)
            _urg = _is_urgent(payload)
            _wk_roll(now)
            if WAKE_HOURLY_CAP > 0 and (not _urg) and int(_wk.get("count") or 0) >= WAKE_HOURLY_CAP:
                _n = _wk_defer(who, payload)
                print("wake_deferred", who, _cause, "queued", _n, flush=True)
                continue
            _wk_record("urgent" if _urg else _cause)
        except Exception as e:  # noqa: BLE001
            print("wk gate error", e, flush=True)
        last[who] = now
        print("wake", who, "held", held, flush=True)
        _h7_write_open_asks(who)
        try:
            subprocess.Popen(
                ["/usr/bin/flock", "-n", "-E", "0", "/tmp/agent-wake-%s.lock" % who,
                 "/usr/bin/python3", "/home/fred9303/.hermes/scripts/agent_wake_run.py", who],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            r.hset("q:team:woken", who, now)
            try:
                r.hdel("q:team:wake_fail", who)
            except Exception:
                pass
            _auto_ack_delivered(who, _eid)  # 261225-87탄: 배달 성공 = 자동 ack
        except Exception as e:
            record_wake_fail(who, "spawn_error:" + str(e)[:80])
            _enqueue_retry(who, payload, "spawn_error:" + str(e)[:80])

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--stats":
        _wk_load(); _wk_roll()
        print(json.dumps({"cap": WAKE_HOURLY_CAP, "count": _wk.get("count"), "by_cause": _wk.get("by_cause"),
                          "deferred": {k: len(v) for k, v in (_wk.get("deferred") or {}).items()},
                          "window_start": _wk.get("window_start")}, ensure_ascii=False))
        raise SystemExit(0)
    main()
