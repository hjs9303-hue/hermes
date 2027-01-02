#!/usr/bin/env python3
"""queue_board_notify.py — queue_board 알림 보조 (2026-12-16, 261216-168 1단계 분리).

queue_board.py 가 5,000줄을 넘어, 알림(화면 출력·/events 게시·상태 이벤트 자동 발행) 보조 함수군을
먼저 떼어 냈다. queue_board.py 는 이 파일의 이름들을 from queue_board_notify import ... 로 그대로 쓴다.
이 파일은 queue_board 를 import 하지 않는다(순환 import 금지).
"""
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.request
import os
import uuid

# --- 261217-48 state_wake 훅 ---
# 270102 D34 ④-1: 완료·차단·반납 신호 → state_wake 연결 실측(감사 1줄 기록) + 영문 단계 별칭 정규화.
#   롤백(1초): STATE_WAKE_LINK_AUDIT_V1=0 → 감사 기록 없이 기존과 동일하게 emit 만 한다.
_STATE_WAKE_STAGE_ALIASES = {"blocked": "차단", "block": "차단", "failed": "실패", "fail": "실패",
                            "returned": "반납", "done": "완료", "hold": "보류", "canceled": "취소"}


def _state_wake_link_audit(stage, ticket, who, targets, error=""):
    try:
        if os.environ.get("STATE_WAKE_LINK_AUDIT_V1", "1").strip() == "0":
            return
        p = os.environ.get("STATE_WAKE_LINK_AUDIT_PATH") or os.path.join(
            os.path.expanduser("~/.hermes/state"), "state_wake_link_audit.json")
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
        rows = data.get("rows") if isinstance(data, dict) and isinstance(data.get("rows"), list) else []
        rows.append({"ts": time.strftime("%F %T"), "stage": str(stage or "")[:20], "ticket": str(ticket or "")[:60],
                     "who": str(who or "")[:40], "targets": len(targets or []),
                     "target_names": [str(x) for x in (targets or [])][:8], "error": str(error or "")[:80]})
        rows = rows[-200:]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"updated": time.strftime("%F %T"), "rows": rows}, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass


def _state_wake_emit(stage, ticket="", who=""):
    """상태 변화 1건을 state_wake 로 넘긴다. 실패해도 알림 본선은 계속 간다."""
    raw_stage = str(stage or "")
    norm_stage = _STATE_WAKE_STAGE_ALIASES.get(raw_stage.strip().lower(), raw_stage)
    try:
        import sys as _s
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _s.path:
            _s.path.insert(0, _d)
        import state_wake as _sw
        targets = _sw.emit(norm_stage, ticket=ticket or "", who=who or "")
        _state_wake_link_audit(norm_stage, ticket or "", who or "", targets or [],
                               "" if targets else "unmapped_stage")
        return targets
    except Exception as _exc:
        _state_wake_link_audit(norm_stage, ticket or "", who or "", [], type(_exc).__name__)
        return None

from hermes_secrets import read as _hs_read  # 비밀 단일 입구 (queue_board 와 같은 방식)

EVENTS_URL = "http://127.0.0.1:8090/events"
TOKEN = _hs_read("factory_supervisor")


def say(msg):
    print(msg)


def _state_wake_emit_from_event(ev):
    """새 티켓 생성(assigned) 이벤트만 'add' 로 넘긴다(알림 폭주 방지)."""
    try:
        if (ev or {}).get("status") != "assigned":
            return
        task = str((ev or {}).get("task") or "")
        if "새 티켓" not in task:
            return
        import re as _re
        m = _re.match(r"\[(\d{6}-\d+)\]", task)
        _state_wake_emit("add", m.group(1) if m else "", (ev or {}).get("source", ""))
    except Exception:
        pass

# 261221-BETTER1D audit
_AUDIT_LOG=os.path.expanduser('~/.hermes/instruction_ticket_audit.jsonl')
_TICKET_RE=re.compile(r'(?:2612\d{2}|AA\d+|auto_\d{6})[-_][A-Za-z0-9]+|\[\d{6}-[A-Za-z0-9]+\]')
def _audit_instruction(ev):
    try:
        ev=ev or {}
        text=' '.join(str(ev.get(k) or '') for k in ('task','summary','ticket_id'))
        if not any(k in text for k in ('지시','요청','가져가','처리해','진행해','막힘','ask')): return None
        has=bool(ev.get('ticket_id') or _TICKET_RE.search(text))
        urgent=any(k in text for k in ('긴급','막힘','ask','BLOCKED'))
        rec={'ts':__import__('datetime').datetime.now().isoformat(timespec='seconds'),'source':ev.get('source',''),'has_ticket':has,'urgent':urgent,'task':str(ev.get('task') or '')[:120]}
        with open(_AUDIT_LOG,'a',encoding='utf-8') as f: f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        return has
    except Exception:
        return None
# ---------- 261227 제안승인-6: /events POST 유실(502·401 등) → 내부 Redis 직행 폴백 ----------
# 공개 터널 502 / 루프백 401 로 /events 가 비는 일을 막는다.
# 토큰은 그대로 쓰고(토큰 없는 길을 열지 않음), POST 가 끝내 실패할 때만
# event_redis_glue 가 하던 일(XADD q:team:events·seen·ack_wait·wake)을 직접 한다.
# EVENTS_REDIS_FALLBACK_V1=0 이면 예전과 똑같이 POST 한 번만 시도하고 끝난다(즉시 롤백).
_EVENTS_JSONL_PATH = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
_EVENTS_STREAM_KEY = "q:team:events"
_EVENTS_SEEN_KEY = "q:team:seen"
_EVENTS_ACK_WAIT_KEY = "q:team:ack_wait"
_EVENTS_ACKED_KEY = "q:team:acked"
_EVENTS_ACK_SKIP_TO = ("미정", "총괄팀", "실행팀", "지원팀", "조율팀", "cue", "keyring_1", "pickle", "keyring", "gemini", "queing", "fake1")
_EVENTS_RETRY_HTTP = (429, 502, 503, 504)


def _events_ssot_consolidate_v1():
    """261227-156 통신정본-1 롤백 플래그. 기본 ON.
    EVENTS_SSOT_CONSOLIDATE_V1=0 이면 정본 post_event 가 재시도·Redis 폴백 없이
    예전처럼 직접 POST 1회만 시도한다(통일 이전 동작으로 즉시 롤백)."""
    return str(os.environ.get("EVENTS_SSOT_CONSOLIDATE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _events_redis_fallback_v1():
    """기본 ON. EVENTS_REDIS_FALLBACK_V1=0 이면 폴백과 재시도를 끈다(롤백)."""
    return str(os.environ.get("EVENTS_REDIS_FALLBACK_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _events_kst_now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")


def _events_fallback_record(ev):
    """브리지 append_events 와 같은 규칙으로 id·ts·thread_id 를 채운다."""
    rec = dict(ev or {})
    if "ts" in rec and "ts_client" not in rec:
        rec["ts_client"] = rec["ts"]
    rec["ts"] = _events_kst_now()
    if not rec.get("source"):
        rec["source"] = "unknown"
    if not rec.get("id"):
        rec["id"] = "ev_" + uuid.uuid4().hex[:12]
    rto = str(rec.get("reply_to") or "").strip()
    if rto:
        rec["reply_to"] = rto
        if not rec.get("thread_id"):
            rec["thread_id"] = rto
        if not rec.get("status"):
            rec["status"] = "reply"
    if not rec.get("thread_id"):
        rec["thread_id"] = rec["id"]
    try:  # 브리지 events_mod 와 같은 팀 주소 확장(있으면). 없어도 저장에는 지장 없다.
        if "/home/fred9303" not in sys.path:
            sys.path.insert(0, "/home/fred9303")
        from bridge_modules import team_roster as _tr
        _tt, _mem = _tr.expand(rec.get("to"))
        if _tt:
            rec.setdefault("to_team", _tt)
        if _mem:
            rec.setdefault("to_members", _mem)
    except Exception:
        pass
    return rec


def _events_payload_of(rec):
    """event_redis_glue._payload_of 와 같은 모양(스트림 소비자가 보는 필드)."""
    return {
        "id": str(rec.get("id") or ""), "source": str(rec.get("source") or ""),
        "to": str(rec.get("to") or ""), "task": str(rec.get("task") or "")[:200],
        "status": str(rec.get("status") or ""),
        "summary": str(rec.get("summary") or "")[:500],
        "ts": str(rec.get("ts") or ""),
        "level": str(rec.get("level") or ""),
        "urgent": ("1" if rec.get("urgent") else ""),
    }


def _events_redis_client():
    import redis as _redis
    db = int(os.environ.get("EVENTS_FALLBACK_REDIS_DB", "0") or 0)
    return _redis.Redis(db=db, decode_responses=True, socket_connect_timeout=1, socket_timeout=2)


def _events_redis_direct(rec):
    """event_redis_glue 가 하는 일을 그대로: 스트림 XADD + seen + ack_wait + 깨우기 publish."""
    r = _events_redis_client()
    payload = _events_payload_of(rec)
    eid = payload["id"]
    r.xadd(_EVENTS_STREAM_KEY, payload, maxlen=5000, approximate=True)
    if eid:
        r.sadd(_EVENTS_SEEN_KEY, eid)
        r.expire(_EVENTS_SEEN_KEY, 7 * 24 * 3600)
    to = payload["to"]
    if to and to not in ("any", "all"):
        if to not in _EVENTS_ACK_SKIP_TO and "," not in to:
            r.hset(_EVENTS_ACK_WAIT_KEY, "%s|%s" % (to, eid), time.time())
        r.publish("q:team:wake:%s" % to, json.dumps(payload, ensure_ascii=False))
    src = payload["source"]
    if src:
        try:
            for k in list(r.hkeys(_EVENTS_ACK_WAIT_KEY)):
                if k.startswith(src + "|"):
                    r.hdel(_EVENTS_ACK_WAIT_KEY, k)
                    r.hset(_EVENTS_ACKED_KEY, k, time.time())
            for k in list(r.hkeys("q:ack_wait")):
                if k.startswith(src + "|"):
                    r.hdel("q:ack_wait", k)
                    r.hset("q:acked", k, time.time())
        except Exception:
            pass
    return eid


def _events_append_jsonl(rec):
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with open(_EVENTS_JSONL_PATH, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def _events_inbox_deliver(rec):
    try:
        if "/home/fred9303" not in sys.path:
            sys.path.insert(0, "/home/fred9303")
        from bridge_modules import inbox_mod as _inbox
        _inbox.deliver([rec])
    except Exception:
        pass


def _events_fallback_emit(ev):
    """POST 실패 이벤트 1건을 잃지 않게 내부 Redis(직행)→events.jsonl 순서로 남긴다.
    반환 {"ok": bool, "via": str, "id": str}. 예외를 밖으로 던지지 않는다."""
    if not _events_redis_fallback_v1():
        return {"ok": False, "via": "disabled"}
    try:
        rec = _events_fallback_record(ev)
        eid = rec.get("id") or ""
        try:
            _events_redis_direct(rec)
            redis_ok = True
        except Exception:
            redis_ok = False
        try:
            _events_append_jsonl(rec)
            file_ok = True
        except Exception:
            file_ok = False
        _events_inbox_deliver(rec)
        via = "+".join(x for x, ok in (("redis", redis_ok), ("jsonl", file_ok)) if ok) or "none"
        return {"ok": (redis_ok or file_ok), "via": via, "id": eid}
    except Exception:
        return {"ok": False, "via": "error"}


def _qb_lock_defer_add(fn) -> bool:
    """261230 COMM_2GAPS_FIX: board.lock 안이면 잠금 밖 실행으로 미룬다(기존 _lock_defer_add 재사용).
    queue_board 가 주입한 전역이 없어도 이미 적재된 zr_modules.qb_split_repair 에서 찾는다
    (queue_board.py 를 건드리지 않기 위함 — 다른 슬롯이 점유 중). 롤백: LOCK_OUTSIDE_READ_V1=0."""
    _lda = globals().get("_lock_defer_add")
    if not callable(_lda):
        for _k in ("zr_modules.qb_split_repair", "qb_split_repair"):
            _m = sys.modules.get(_k)
            _f = getattr(_m, "_lock_defer_add", None) if _m is not None else None
            if callable(_f):
                _lda = _f
                break
    if callable(_lda):
        try:
            return bool(_lda(fn))
        except Exception:
            return False
    return False


def post_event(ev, quiet=False):
    # 261230 COMM_2GAPS_FIX: board.lock 안이면 POST /events(→브리지 NAS fsync)를 잠금 밖으로 미룬다.
    #   롤백: LOCK_OUTSIDE_READ_V1=0 → _lock_defer_add 가 False → 잠금 안에서 바로 게시.
    if _qb_lock_defer_add(lambda: post_event(ev, quiet=quiet)):
        return None
    _audit_instruction(ev)
    _state_wake_emit_from_event(ev)
    body = json.dumps(ev, ensure_ascii=False).encode()
    fallback_on = _events_redis_fallback_v1() and _events_ssot_consolidate_v1()
    attempts = 2 if fallback_on else 1
    last_exc = None
    for attempt in range(attempts):
        req = urllib.request.Request(
            EVENTS_URL, data=body,
            headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read(200).decode()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if not (fallback_on and exc.code in _EVENTS_RETRY_HTTP and attempt + 1 < attempts):
                break
        except Exception as exc:
            last_exc = exc
            if not (fallback_on and attempt + 1 < attempts):
                break
        time.sleep(0.4)
    if fallback_on:
        fb = _events_fallback_emit(ev)
        if fb.get("ok"):
            if not quiet:
                print(f"[warn] /events 게시 실패({last_exc}) → 내부 Redis 직행 폴백({fb.get('via')})", file=sys.stderr)
            return json.dumps({"ok": True, "via": "redis_fallback", "how": fb.get("via"), "id": fb.get("id", "")}, ensure_ascii=False)
    if not quiet:
        print(f"[warn] /events 게시 실패: {last_exc}", file=sys.stderr)
    return None

# ---------- 상태 이벤트 자동 발행 (261214-47) ----------
# 가져가기·진행 기록·완료·반납·넘기기가 사람 손을 거치지 않고 이벤트를 쏜다.
# 이벤트 한 건만 읽어도 티켓 번호·사람·단계·다음 할 일 3줄이 보이게 한다.
_STAGE_NEXT = {
    "가져감": ["티켓 본문과 대상 파일을 확인한다",
               "고치기 전 백업을 만들고 겹치는 파일이 없는지 본다",
               "진행 기록을 남기며 작업한다"],
    "진행": ["남은 단계를 이어서 한다",
             "막히면 이유와 결정할 사람을 적는다",
             "끝나면 다섯 가지를 적고 완료한다"],
    "완료": ["다음 대기 일을 가져간다",
             "결과가 이상하면 티켓 증거 자리부터 본다",
             "같은 실수가 반복되면 규칙으로 남긴다"],
    "반납": ["다시 시작할 시간 뒤에 가져갈 사람을 정한다",
             "받는 사람은 체크리스트부터 보고 이어받는다",
             "겹치는 파일이 없는지 확인하고 시작한다"],
    "넘김": ["받는 사람은 체크리스트 첫 단계부터 확인한다",
             "확인 방법으로 지금 상태를 검증한다",
             "되돌리기 방법을 숙지하고 시작한다"],
    "보류": ["결정할 사람이 판단한다",
             "다시 시작할 날짜에 재개한다",
             "판단이 끝나면 체크리스트를 붙여 넘긴다"],
    "취소": ["같은 일을 다시 만들지 않는다",
             "취소 이유가 바뀌면 새 티켓으로 만든다",
             "관련 티켓이 있으면 그쪽에 이어 적는다"],
}


def _split_steps(raw):
    """--next/--checklist 인자(줄바꿈·;·| 구분)를 단계 목록으로."""
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        items = re.split(r"[\n;|]+", str(raw))
    out = []
    for it in items:
        s = re.sub(r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?", "", it).strip()
        if s:
            out.append(s[:160])
    return out


def _checklist_section(body):
    """본문의 인수인계/체크리스트/다음 할 일 절 텍스트를 돌려준다(없으면 '')."""
    if not body:
        return ""
    lines = body.splitlines()
    for i, ln in enumerate(lines):
        if re.match(r"^#{1,4}\s", ln) and any(
                k in ln for k in ("인수인계", "체크리스트", "다음 할 일", "넘길 때")):
            buf = []
            for ln2 in lines[i + 1:]:
                if re.match(r"^#{1,4}\s", ln2):
                    break
                buf.append(ln2)
            return "\n".join(buf).strip()
    return ""


def _extract_next_steps(body, limit=3):
    """본문에서 다음 할 일을 뽑는다: 체크리스트 절 → 안 끝난 체크박스 순."""
    sec = _checklist_section(body)
    if sec:
        steps = []
        for ln in sec.splitlines():
            s = ln.strip()
            if re.match(r"^(?:[-*]|\d+[.)])\s", s) and not re.match(
                    r"^[-*]\s*\[[xX]\]", s):
                steps.append(re.sub(
                    r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?",
                    "", s).strip())
        steps = [s[:160] for s in steps if s]
        if steps:
            return steps[:limit]
    _pat = re.compile(r"^\s*[-*]\s*\[ \]\s*(.+)$|^\s*[-*]\s*\d[.)]\s*(.+)$", re.M)
    steps = [((m.group(1) or m.group(2)) or "").strip()[:160]
             for m in _pat.finditer(body or "")]
    return steps[:limit]


def _validate_handoff_checklist(text):
    """넘길 때 체크리스트 필수 규칙: 할 일 3~5단계·확인 방법·되돌리기.
    빠진 것을 목록으로 돌려준다(다 있으면 빈 목록)."""
    missing = []
    steps = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if re.match(r"^(?:[-*]|\d+[.)])\s", s):
            body_s = re.sub(r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?",
                            "", s).strip()
            # 확인 방법·되돌리기 줄은 단계 수에서 뺀다
            if body_s and not body_s.startswith(("확인 방법", "확인방법", "되돌리기")):
                steps.append(body_s)
    if not (3 <= len(steps) <= 5):
        missing.append(f"할 일 3~5단계 (지금 {len(steps)}단계)")
    if "확인 방법" not in (text or "") and "확인방법" not in (text or ""):
        missing.append("확인 방법 한 줄")
    if "되돌리기" not in (text or ""):
        missing.append("되돌리기 한 줄")
    return missing


def _status_event(stage, status, who, meta, stem, body="", summary="",
                  next_steps=None, to="all", files=None, no_event=False):
    """상태 변화 한 건을 팀 전체(all) 이벤트로 자동 발행한다.
    요약 첫 줄에 [티켓] 단계·사람, 이어서 다음 할 일 3줄을 반드시 넣는다."""
    if no_event:
        return None
    tid = (meta or {}).get("id") or "?"
    # 261222-ASSIGN-LOOP1: 넘김 알림 묶음. 같은 티켓 넘김 이벤트는 10분에 1건만
    # 내보내 깨우기가 반복되지 않게 한다(입구 가드와 이중 방어).
    if stage == "넘김":
        try:
            import json as _json, os as _os, time as _time
            _sp = _os.path.expanduser("~/.hermes/state/handoff_event_dedup.json")
            _os.makedirs(_os.path.dirname(_sp), exist_ok=True)
            try:
                _st = _json.loads(open(_sp, encoding="utf-8").read() or "{}")
            except Exception:
                _st = {}
            _key = f"{tid}:{to}"
            _last = float(_st.get(_key) or 0)
            if _time.time() - _last < 600:
                return None
            _st[_key] = _time.time()
            _st = {k: v for k, v in _st.items() if _time.time() - float(v or 0) < 86400}
            open(_sp, "w", encoding="utf-8").write(_json.dumps(_st))
        except Exception:
            pass
    title = (meta or {}).get("title") or stem
    # 270102 D34 ④-5: 차단(장애) 사건 ↔ 복구(완료) 알림을 같은 사건번호로 연결한다.
    #   롤백(1초): COMM_INCIDENT_LINK_V1=0 → 사건 기록·복구 연결 없이 기존과 동일.
    _inc = None
    try:
        if stage in ("차단", "blocked", "block", "실패", "failed", "fail"):
            _inc = _incident_link_block(tid, stage, who, title, summary)
        elif stage in ("완료", "done"):
            _inc = _incident_link_recover(tid, stage, who)
    except Exception:
        _inc = None
    steps = _split_steps(next_steps) or _extract_next_steps(body)
    for d in _STAGE_NEXT.get(stage, _STAGE_NEXT["진행"]):
        if len(steps) >= 3:
            break
        if d not in steps:
            steps.append(d)
    steps = steps[:3]
    lines = [f"[{tid}] {stage} · 사람: {who} · {title}"]
    if _inc and stage in ("차단", "blocked", "block", "실패", "failed", "fail"):
        lines.append(f"사건번호: {_inc.get('incident_id')} (원인: {str(summary or '')[:120]})")
    elif _inc and stage in ("완료", "done"):
        lines.append(f"복구 연결: 앞선 차단 사건 {_inc.get('incident_id')} 해소 ({_inc.get('blocked_at') or _inc.get('ts') or ''})")
    if summary:
        lines.append(str(summary)[:500])
    lines.append("다음 할 일:")
    lines.extend(f"{i}. {s}" for i, s in enumerate(steps, 1))
    ev = {"source": who or "queue_board", "to": to or "all",
          "task": f"[{tid}] {stage}: {title}"[:200], "status": status,
          "summary": "\n".join(lines),
          "ticket_id": tid, "actor": who, "stage": stage,
          "next_steps": steps}
    if _inc:
        ev["incident_id"] = _inc.get("incident_id")
        if stage in ("완료", "done"):
            ev["recovered_from"] = _inc.get("incident_id")
            ev["incident_resolved_at"] = _inc.get("resolved_at")
    if files:
        ev["files"] = files
    _r = post_event(ev)
    _state_wake_emit(stage, tid, who)
    return _r


def _incident_state_path():
    return os.environ.get("COMM_INCIDENT_LINKS_PATH") or os.path.join(
        os.path.expanduser("~/.hermes/state"), "comm_incident_links.json")


def _incident_on():
    return os.environ.get("COMM_INCIDENT_LINK_V1", "1").strip() != "0"


def _incident_load():
    try:
        with open(_incident_state_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _incident_save(d):
    try:
        p = _incident_state_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        rows = d.get("incidents") if isinstance(d.get("incidents"), dict) else {}
        if len(rows) > 200:
            keep = sorted(rows.items(), key=lambda kv: str((kv[1] or {}).get("ts") or ""))[-200:]
            d["incidents"] = dict(keep)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except Exception:
        pass


def _incident_link_block(tid, stage, who, title, summary):
    """차단·실패 사건을 사건번호로 기록한다(같은 티켓이 이미 열려 있으면 그 사건번호를 유지)."""
    if not _incident_on():
        return None
    d = _incident_load()
    rows = d.get("incidents") if isinstance(d.get("incidents"), dict) else {}
    rec = rows.get(str(tid))
    now_s = time.strftime("%F %T")
    if isinstance(rec, dict) and rec.get("status") == "open":
        rec["last_blocked_at"] = now_s
        rec["blocks"] = int(rec.get("blocks") or 1) + 1
    else:
        rec = {"incident_id": "INC-%s-%d" % (tid, int(time.time())), "ticket": str(tid),
               "stage": stage, "who": who, "title": str(title or "")[:120],
               "summary": str(summary or "")[:200], "ts": now_s, "blocked_at": now_s,
               "status": "open", "blocks": 1}
    rows[str(tid)] = rec
    d["incidents"] = rows
    d["updated"] = now_s
    _incident_save(d)
    return rec


def _incident_link_recover(tid, stage, who):
    """같은 티켓의 열린 차단 사건이 있으면 복구로 닫고 그 사건을 돌려준다."""
    if not _incident_on():
        return None
    d = _incident_load()
    rows = d.get("incidents") if isinstance(d.get("incidents"), dict) else {}
    rec = rows.get(str(tid))
    if not isinstance(rec, dict) or rec.get("status") != "open":
        return None
    now_s = time.strftime("%F %T")
    rec["status"] = "resolved"
    rec["resolved_at"] = now_s
    rec["resolved_by"] = who
    rec["resolved_stage"] = stage
    rows[str(tid)] = rec
    d["incidents"] = rows
    d["updated"] = now_s
    _incident_save(d)
    return rec
