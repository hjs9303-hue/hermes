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
# 270102: 0토큰 깨우기 쿨다운 가드 연결 (wake_cooldown_guard_0tok.py)
# 롤백: WAKE_GUARD_0TOK=0 → 가드 내부 pass-through. import/호출 실패해도 깨우기 루프는 그대로 돈다.
try:
    from wake_cooldown_guard_0tok import (
        before_wake as _wg_before_wake,
        record_failure as _wg_record_failure,
        record_success as _wg_record_success,
    )
except Exception as _wg_imp_exc:
    _wg_before_wake = _wg_record_failure = _wg_record_success = None
    print("wake_guard_import_fallback", str(_wg_imp_exc)[:80], flush=True)


def _wake_guard_before(who):
    if _wg_before_wake is None:
        return {"allow": True, "action": "import_fallback"}
    try:
        return _wg_before_wake(who)
    except Exception as _wg_exc:
        print("wake_guard_before_error", str(_wg_exc)[:80], flush=True)
        return {"allow": True, "action": "guard_error_fallback"}


def _wake_guard_failure(who, reason):
    if _wg_record_failure is None:
        return
    try:
        _wg_record_failure(who, reason)
    except Exception as _wg_exc:
        print("wake_guard_failure_record_error", str(_wg_exc)[:80], flush=True)


def _wake_guard_success(who):
    if _wg_record_success is None:
        return
    try:
        _wg_record_success(who)
    except Exception as _wg_exc:
        print("wake_guard_success_record_error", str(_wg_exc)[:80], flush=True)
# 261220-1051: 인자가 있으면 상시 대기에 들어가지 않는다(도움말 확인하다 중복 기동 방지)
if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: wake_subscriber.py  (인자 없이 상시 실행) / --stats (시간당 깨우기 통계)")
        raise SystemExit(0)
    if sys.argv[1] not in ("--stats", "--selftest"):
        print("사용법: wake_subscriber.py  (인자 없이 상시 실행) / --stats / --selftest", file=sys.stderr)
        raise SystemExit(2)
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=None)
COOLDOWN = 300
PICKLE1_COOLDOWN = 1800  # 261217-59: 피클1 협업 감시 30분 주기
SKIP_WHO = {"nvidia_team", "openrouter_team", "any", "all", "전체", "모두",
            "총괄팀", "실행팀", "지원팀", "미정", "unknown"}
# 270101 P0-A: codex_auto 1~3은 전용 타이머로만 기동(wake_subscriber 경유 빈손 선점 차단). 롤백: WAKE_SKIP_CODEX_AUTO_V1=0
if os.environ.get("WAKE_SKIP_CODEX_AUTO_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
    SKIP_WHO = SKIP_WHO | {"codex_auto", "codex_auto_2", "codex_auto_3"}
last = {}

# ---------- 261226-141: workers_registry 정본 보장 + 별칭→정본 ID + 2단 필터 (WAKE_REGISTRY_V1=0 / HIVE_FILTER_V1=0 즉시 롤백) ----------
import re as _re
_REGISTRY_CANON = os.path.expanduser("~/.hermes/registry/workers_registry.json")
HIVE_FILTER_LOG = os.path.expanduser("~/.hermes/state/hive_filter.jsonl")
WAKE_EVENT_LOG = os.path.expanduser("~/.hermes/state/wake_subscriber.log")


def _wlog(msg):
    """journald --user 가 꿠져 있어도 남는 파일 로그(state/wake_subscriber.log, 2MB 롤오버)."""
    try:
        line = "%s %s\n" % (time.strftime("%F %T"), msg)
        try:
            if os.path.getsize(WAKE_EVENT_LOG) > 2 * 1024 * 1024:
                os.replace(WAKE_EVENT_LOG, WAKE_EVENT_LOG + ".1")
        except OSError:
            pass
        with open(WAKE_EVENT_LOG, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
_HIVE_SIMPLE_RE = _re.compile(
    r"선행\s*티켓|선행\s*미완료|선행\s*대기|선행\s*완료\s*대기|depends_on|blocked_by|의존\s*티켓|"
    r"임대\s*만료|임대\s*회수|lease\s*expired|자동\s*반납|반납\s*#|반납\s*\d+\s*회|무응답\s*\d+\s*회|"
    r"유령\s*선점|회수\s*됨|reaped|단순\s*잠금|flock|락\s*점유|lock\s*held|파일\s*락|파일\s*잠금|FILE_HELD|"
    r"타임\s*아웃|timeout|샌드박스\s*예외|부하\s*게이트|load_gate|쿨다운|대기\s*복귀|QUEUE_ORDER_BLOCK|BOARD_BUSY|중복|이미\s*완료|이미\s*처리", _re.I)
_HIVE_JUDGMENT_RE = _re.compile(
    r"코드\s*충돌|충돌|설계|판단|결정|합의|방향|우선순위|어떻게|선택|문법|SyntaxError|Traceback|승인\s*사안|결재", _re.I)


def get_workers_registry():
    """정본 일꾼 레지스트리(registry/workers_registry.json, 444)를 읽어 dict 로 돌려준다."""
    try:
        with open(_REGISTRY_CANON, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("workers") else {}
    except Exception:
        return {}


def _ensure_registry(force=False):
    """registry/workers_registry.json(정본·444)이 비었거나 깨졌으면 zr_modules.workers_registry 로 재생성해 채운다.
    WORKERS_REGISTRY_ENSURE=0 이면 아무것도 하지 않는다(1초 롤백)."""
    if os.environ.get("WORKERS_REGISTRY_ENSURE", "1") == "0":
        return {"ok": True, "skipped": True}
    try:
        cur = get_workers_registry()
        if cur and not force:
            return {"ok": True, "rebuilt": False, "workers": len(cur.get("workers") or {})}
        sd = os.path.dirname(os.path.abspath(__file__))
        if sd not in sys.path:
            sys.path.insert(0, sd)
        from zr_modules import workers_registry as _wr
        reg = _wr.build_registry(write=True)   # state/workers_registry.json (모듈 정본 경로)
        os.makedirs(os.path.dirname(_REGISTRY_CANON), exist_ok=True)
        try:
            os.chmod(_REGISTRY_CANON, 0o644)
        except OSError:
            pass
        tmp = _REGISTRY_CANON + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(reg, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _REGISTRY_CANON)
        os.chmod(_REGISTRY_CANON, 0o444)
        return {"ok": True, "rebuilt": True, "workers": len(reg.get("workers") or {})}
    except Exception as e:  # noqa: BLE001 - 레지스트리 보장 실패가 깨우기를 막지 않는다
        print("registry_ensure_error", str(e)[:120], flush=True)
        return {"ok": False, "error": str(e)[:120]}


def _resolve_who(who):
    """별칭·표시명(피클3·뮤즈4·keyring_21)을 정본 ID(pickle_3·muse_4·keyring_2_1)로 번역. WORKERS_REGISTRY_V1=0 이면 원문 그대로."""
    if os.environ.get("WORKERS_REGISTRY_V1", "1") == "0" or not who:
        return who
    try:
        sd = os.path.dirname(os.path.abspath(__file__))
        if sd not in sys.path:
            sys.path.insert(0, sd)
        from zr_modules import workers_registry as _wr
        return _wr.resolve_worker_id(who) or who
    except Exception:
        return who


def _is_block_signal(payload):
    """2단 필터 대상: 막힘보고/ask/handoff 신호만. 일반 공지 wake 는 건드리지 않는다."""
    p = payload or {}
    if p.get("ask") or p.get("handoff_request") or p.get("block"):
        return True
    return "[막힘보고]" in str(p.get("summary") or "")


def hive_stage2(payload):
    """2단 필터 2단(0토큰): 1단 info 표시와 단순 막힘은 'info' 로 내려 LLM 깨우기를 막는다.
    반환: ('wake'|'info', 이유). HIVE_FILTER_V1=0 이면 항상 wake."""
    if os.environ.get("HIVE_FILTER_V1", "1") == "0":
        return "wake", "filter_off"
    p = payload or {}
    if str(p.get("stage") or "") == "info":
        return "info", "stage_info"
    if not _is_block_signal(p):
        return "wake", "not_block"
    txt = " ".join(str(p.get(k) or "") for k in ("summary", "topic"))
    if _HIVE_JUDGMENT_RE.search(txt):
        return "wake", "judgment"
    if _HIVE_SIMPLE_RE.search(txt):
        return "info", "simple_block"
    return "wake", "judgment"


def _hive_filter_record(who, payload, why):
    try:
        os.makedirs(os.path.dirname(HIVE_FILTER_LOG), exist_ok=True)
        rec = {"ts": time.strftime("%F %T"), "stage": "info", "why": why, "who": who,
               "id": str((payload or {}).get("id") or ""),
               "ticket": str((payload or {}).get("ticket") or ""),
               "summary": str((payload or {}).get("summary") or "")[:200]}
        with open(HIVE_FILTER_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    print("hive_filter_info", who, why, flush=True)
    _wlog("hive_filter_info %s %s %s" % (who, why, str((payload or {}).get("id") or "")))

# 261220-WAKE2: 깨우지 못한 쪽지는 조용히 버리지 않고 실패 기록을 남긴다.
# (쿨다운/부하게이트 스킵, flock 잠금으로 실제 기동 못 한 경우 포함)
WAKE_FAIL_LOG = os.path.expanduser("~/.hermes/state/wake_fail.log")
def record_wake_fail(who, reason):
    try:
        os.makedirs(os.path.dirname(WAKE_FAIL_LOG), exist_ok=True)
        with open(WAKE_FAIL_LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), who, reason))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        r.hset("q:team:wake_fail", who, json.dumps(
            {"ts": time.time(), "reason": reason}, ensure_ascii=False))
        r.expire("q:team:wake_fail", 3 * 24 * 3600)
    except Exception:
        pass
    print("wake_fail", who, reason, flush=True)

# ---------- 261225-87탄: 자동 ack + 지연 재시도 DLQ (TEAM_BUS_AUTO_ACK=0 즉시 롤백) ----------
# ---------- 261226-224: 가짜 ACK 중단 + 상태 분리 (WAKE_REAL_ACK_V1=0 즉시 롤백) ----------
def _real_ack_v1():
    return os.environ.get("WAKE_REAL_ACK_V1", "1") != "0"


def _set_msg_state(who, eid, state, **extra):
    """발송/수신/실행/답장/해결 5단계를 q:team:msg_state 에 분리 기록한다(가짜 ACK 대체)."""
    if not who or not eid:
        return
    try:
        rec = {"state": state, "ts": time.time(), "who": who, "eid": str(eid)}
        if extra:
            rec.update(extra)
        r.hset("q:team:msg_state", "%s|%s" % (who, eid), json.dumps(rec, ensure_ascii=False))
        r.expire("q:team:msg_state", 3 * 24 * 3600)
    except Exception:
        pass


def _nb_observe(event_type, target="", ticket="", payload=None):
    """nerve_bus가 켜져 있으면(observe_only/shadow 포함) 이벤트를 적재한다."""
    try:
        from zr_modules import nerve_bus as nb
        if nb.enabled():
            nb.emit(event_type, source="wake_subscriber", target=target,
                    ticket=str(ticket or ""), worker=target,
                    payload=payload or {}, dedupe=False)
    except Exception:
        pass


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
    who = _resolve_who(who)   # 261226-141: 별칭·표시명 → 정본 ID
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
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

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
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

def _wk_save():
    try:
        os.makedirs(os.path.dirname(WAKE_HOURLY_STATE), exist_ok=True)
        tmp = WAKE_HOURLY_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_wk, f, ensure_ascii=False)
        os.replace(tmp, WAKE_HOURLY_STATE)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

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
            _gd = _wake_guard_before(target)
            if not _gd.get("allow", True):
                record_wake_fail(target, "wake_guard_block:" + str(_gd.get("action") or "blocked"))
                _wlog("wake_guard_block %s nerve:%s %s" % (target, etype, _gd.get("action")))
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                continue
            if _lock_held(target):
                record_wake_fail(target, "nerve_lock_held")
                _wake_guard_failure(target, "nerve_lock_held")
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
                _wake_guard_success(target)
                _wk_record("nerve:" + etype.lower())
                nb.ack(ev.get("event_id"), "wake_subscriber", stream_id=ev.get("stream_id"))
                print("nerve_wake", etype, target, ev.get("ticket") or "", flush=True)
            except Exception as exc:  # noqa: BLE001
                record_wake_fail(target, "nerve_spawn_error:%s" % str(exc)[:80])
                _wake_guard_failure(target, "nerve_spawn_error:%s" % str(exc)[:80])
    except Exception as exc:  # noqa: BLE001
        print("nerve_tick_error", str(exc)[:120], flush=True)


# ---------- 261229 DAY4B: hermes:bus:rev 변경 신호 구독(관측 전용 — 깨우기 0, 이중 기상 방지) ----------
#   team_bus send 가 저장 성공 직후 {id,topic,rev,targets} 1줄을 hermes:bus:rev 로 publish 한다.
#   깨우기 신호(q:team:wake:<who>)는 이미 따로 오므로 여기서는 wake 를 절대 하지 않고 수신 영수증만 남긴다.
#   롤백: WAKE_BUS_REV_SUB_V1=0 → 구독 안 함(NUMSUB 0). 서비스 재시작 후 적용.
_WAKE_BUS_REV_ENV = "WAKE_BUS_REV_SUB_V1"
_WAKE_BUS_REV_CHANNEL = "hermes:bus:rev"
_WAKE_BUS_REV_SEEN_KEY = "hermes:bus:rev:seen"


def _bus_rev_sub_on():
    return os.environ.get(_WAKE_BUS_REV_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _subscribe_channels(ps):
    """깨우기 패턴 + (기본 ON) hermes:bus:rev 변경 신호 채널을 구독한다. 반환: bus_rev 구독 여부."""
    ps.psubscribe("q:team:wake:*")
    if not _bus_rev_sub_on():
        return False
    ps.subscribe(_WAKE_BUS_REV_CHANNEL)
    return True


def _bus_rev_seen(raw):
    """hermes:bus:rev 수신 영수증(관측 전용) — 깨우기·스폰 없음. Redis 영수증 키 TTL 3일."""
    try:
        p = json.loads(raw or "{}")
        if not isinstance(p, dict):
            p = {}
    except Exception:
        p = {}
    try:
        now = time.time()
        rec = {"rev": p.get("rev"), "id": str(p.get("id") or ""), "topic": str(p.get("topic") or ""),
               "targets": len(p.get("targets") or []), "ts": now, "at": time.strftime("%F %T")}
        r.set(_WAKE_BUS_REV_SEEN_KEY, json.dumps(rec, ensure_ascii=False), ex=3 * 24 * 3600)
        r.hincrby("q:team:bus_rev_seen", "count", 1)
        r.expire("q:team:bus_rev_seen", 3 * 24 * 3600)
        return rec
    except Exception:
        return None


def main():
    ps = r.pubsub()
    _bus_rev_sub = _subscribe_channels(ps)
    _wk_load()
    _wk_roll(); _wk_save()
    _reg = _ensure_registry()
    _start_msg = "wake subscriber start registry=%s bus_rev=%s" % (
        json.dumps(_reg, ensure_ascii=False), _bus_rev_sub)
    print(_start_msg, flush=True)
    _wlog(_start_msg)
    _last_retry_tick = 0.0
    while True:
        msg = ps.get_message(timeout=1.0)
        _last_retry_tick = _tick_retry(_last_retry_tick)
        _nerve_tick()
        if not msg:
            continue
        if msg.get("type") == "message" and (msg.get("channel") or "") == _WAKE_BUS_REV_CHANNEL:
            _bus_rev_seen(msg.get("data") or "")
            continue
        if msg.get("type") != "pmessage":
            continue
        channel = msg.get("channel") or ""
        who = channel.rsplit(":", 1)[-1]
        if who in SKIP_WHO:
            continue
        try:
            payload = json.loads(msg.get("data") or "{}")
        except Exception:
            payload = {}
        # 261226-224: WAKE_REAL_ACK_V1=1 이면 pubsub 수신 시 가짜 auto_ack 대신 '수신' 상태만 기록한다.
        _eid = str((payload or {}).get("id") or "")
        if _eid:
            if _real_ack_v1():
                _set_msg_state(who, _eid, "수신", topic=str((payload or {}).get("topic") or ""))
                _nb_observe("WAKE_RECEIVED", target=who,
                            ticket=(payload or {}).get("ticket") or "",
                            payload={"eid": _eid, "topic": (payload or {}).get("topic") or ""})
            else:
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
            if _real_ack_v1():
                _set_msg_state(who, _eid, "수신", test=True)
            else:
                _auto_ack_delivered(who, _eid)
            print("auto_ack test", who, _eid, flush=True)
            _wlog("auto_ack test %s %s" % (who, _eid))
            continue
        # 261226-141: 2단 필터 — 단순 막힘/1단 info 표시는 LLM을 깨우지 않고 0토큰 기록만 남긴다
        _stage2, _fwhy = hive_stage2(payload)
        if _stage2 == "info":
            _hive_filter_record(who, payload, _fwhy)
            if _real_ack_v1():
                _set_msg_state(who, _eid, "해결", detail="info_filtered", reason=_fwhy)
            else:
                _auto_ack_delivered(who, _eid)   # 깨우지 않고 info 로 선처리 완료
            continue
        who, _why = route(who, payload)
        if not who:
            print("skip:", _why, flush=True)
            _wlog("skip %s" % _why)
            continue
        if _why.startswith("gate->muse"):
            print("pickle1 gate -> 총괄팀(muse)에게 넘김:", _why, flush=True)
        # 270102: 0토큰 깨우기 쿨다운 가드 — 실패 반복 대상의 중복 재시도 차단(스킵, 재큐잉 없음)
        _gd = _wake_guard_before(who)
        if not _gd.get("allow", True):
            record_wake_fail(who, "wake_guard_block:" + str(_gd.get("action") or "blocked"))
            _wlog("wake_guard_block %s %s" % (who, _gd.get("action")))
            continue
        now = time.time()
        cd = PICKLE1_COOLDOWN if is_pickle1(who) else COOLDOWN
        if now - last.get(who, 0) < cd:
            record_wake_fail(who, "cooldown_skip")  # 261220-WAKE2
            _wake_guard_failure(who, "cooldown_skip")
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
                _wake_guard_failure(who, _lgr)
                _enqueue_retry(who, payload, _lgr)
                continue
        except Exception:
            pass
        # 261220-WAKE2: flock 잠금 중이면 기동해도 무반응인데 woken 으로 오기록하던 구멍 차단
        if _lock_held(who):
            record_wake_fail(who, "lock_held")
            _wake_guard_failure(who, "lock_held")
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
        _wlog("wake %s held %s id=%s" % (who, held, _eid))
        _h7_write_open_asks(who)
        try:
            _spawn_env = dict(os.environ, HERMES_WAKE_EID=_eid, HERMES_WAKE_WHO=who)
            _proc = subprocess.Popen(
                ["/usr/bin/flock", "-n", "-E", "0", "/tmp/agent-wake-%s.lock" % who,
                 "/usr/bin/python3", "/home/fred9303/.hermes/scripts/agent_wake_run.py", who],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_spawn_env)
            r.hset("q:team:woken", who, now)
            try:
                r.hdel("q:team:wake_fail", who)
            except Exception:
                pass
            _wake_guard_success(who)  # 270102: 깨우기 성공 → 가드 상태 초기화
            if _real_ack_v1():
                # 261226-224: Popen 직후 가짜 ACK 중단 — '실행' 상태만 남기고 실제 입력/실행 증거는 agent_wake_run.py가 갱신
                _set_msg_state(who, _eid, "실행", pid=_proc.pid)
                _nb_observe("WAKE_SPAWNED", target=who,
                            ticket=(payload or {}).get("ticket") or "",
                            payload={"eid": _eid, "pid": _proc.pid})
            else:
                _auto_ack_delivered(who, _eid)  # 261225-87탄: 배달 성공 = 자동 ack
        except Exception as e:
            record_wake_fail(who, "spawn_error:" + str(e)[:80])
            _wake_guard_failure(who, "spawn_error:" + str(e)[:80])
            _enqueue_retry(who, payload, "spawn_error:" + str(e)[:80])

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _st = []
        _st.append(("judgment", hive_stage2({"kind": "wake", "ask": True, "summary": "[막힘보고] 코드 충돌 — 판단 필요"})[0]))
        _st.append(("simple", hive_stage2({"kind": "wake", "ask": True, "summary": "[막힘보고] 선행 티켓 대기"})[0]))
        _st.append(("stage_info", hive_stage2({"kind": "info", "stage": "info", "summary": "단순"})[0]))
        _st.append(("plain_wake", hive_stage2({"kind": "wake", "summary": "📢 배포 공지"})[0]))
        _st.append(("resolve", _resolve_who("피클3")))
        _st.append(("registry_workers", len(get_workers_registry().get("workers") or {})))
        _ok = _st[0][1] == "wake" and _st[1][1] == "info" and _st[2][1] == "info" and _st[3][1] == "wake" and _st[4][1] == "pickle_3" and _st[5][1] > 0
        print(json.dumps({"ok": _ok, "checks": _st}, ensure_ascii=False))
        raise SystemExit(0 if _ok else 1)
    if len(sys.argv) > 1 and sys.argv[1] == "--stats":
        _wk_load(); _wk_roll()
        print(json.dumps({"cap": WAKE_HOURLY_CAP, "count": _wk.get("count"), "by_cause": _wk.get("by_cause"),
                          "deferred": {k: len(v) for k, v in (_wk.get("deferred") or {}).items()},
                          "window_start": _wk.get("window_start")}, ensure_ascii=False))
        raise SystemExit(0)
    main()
