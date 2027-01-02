from __future__ import annotations
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import os, sys, re, json, time, shutil, subprocess
from datetime import datetime, timedelta
from pathlib import Path

# 2026-12-17 keyring_3 (사용자 지시): 회수 구조 개선.
#  - 선점·진행 기록 때 티켓에 '임대 만료(lease_until)'를 박아 둔다(touch 마다 연장).
#  - 만료가 지나면 바로 뺏지 않고 "아직 하고 있어요?"를 한 번 묻는다.
#  - 묻고 _ASK_GRACE 안에 진행 기록이 없을 때만 회수한다.
_ASK_GRACE = int(os.environ.get("QUEUE_RECLAIM_ASK_GRACE_SEC", "600"))
# 2026-12-26 RECLAIM_TIMEOUT_1800_V1: 조기 회수 15~20분(900/1200s) → 정본 30분(1800s). =0 이면 이전 값 롤백.
_RECLAIM_TIMEOUT_1800_V1 = os.environ.get("RECLAIM_TIMEOUT_1800_V1", "1").strip() != "0"
_RECLAIM_MIN_QUIET_FLOOR = 1800 if _RECLAIM_TIMEOUT_1800_V1 else 1200
# 270102-185: 312·721행이 참조하던 MIN_QUIET_RECLAIM_SEC 미정의(NameError) 수정 —
#   zr_modules/qb_split_base.py 와 같은 규칙(같은 env·같은 기본값)으로 정의한다.
MIN_QUIET_RECLAIM_SEC = int(os.environ.get("QUEUE_MIN_QUIET_RECLAIM_SEC", str(_RECLAIM_MIN_QUIET_FLOOR)))
_RECLAIM_LEGACY_FLOOR = 1800 if _RECLAIM_TIMEOUT_1800_V1 else 900


DEAD_WORKER_MIN = int(os.environ.get("QUEUE_DEAD_WORKER_MIN", "15"))  # 2026-12-23: 일꾼 프로세스/하트비트 15분 죽음 선제 복구
LONG_TASK_TTL_SEC = int(os.environ.get("QUEUE_LONG_TASK_TTL_SEC", "86400"))  # 261213-46: 긴 일(하루+)은 24시간 동안 안 튕김
REAP_TTL_SEC = int(os.environ.get("QUEUE_REAP_TTL_SEC", "1800"))  # 2026-12-12 지우님 결정: 30분 진행 없으면 반납(#165)
RESUME_FMT = "%Y-%m-%d %H:%M"  # 예: "2026-12-12 04:00" (서버 현지 시간)
QUEUE_ADAPT_ABS_DAILY_PER_SOURCE = int(os.environ.get("QUEUE_ADAPT_ABS_DAILY_PER_SOURCE", "50"))
QUEUE_ADAPT_ABS_WAIT = int(os.environ.get("QUEUE_ADAPT_ABS_WAIT", "200"))
QUEUE_ADAPT_BURST_PER_HOUR = int(os.environ.get("QUEUE_ADAPT_BURST_PER_HOUR", "10"))
QUEUE_ADAPT_TARGET_WAIT_H = float(os.environ.get("QUEUE_ADAPT_TARGET_WAIT_H", "24"))
# FLOW_CAP_RELAX_V1=0 롤백: 흐름상한 45건. 기본은 120건(_flow_wait_cap() 이 실행 시점에 읽는다).
QUEUE_FLOW_WAIT_CAP = (120 if os.environ.get("FLOW_CAP_RELAX_V1", "1").strip() != "0" else 45)
if os.environ.get("QUEUE_FLOW_WAIT_CAP") not in (None, ""):
    try:
        QUEUE_FLOW_WAIT_CAP = int(os.environ["QUEUE_FLOW_WAIT_CAP"])
    except ValueError:
        pass

def _adapt_ts(raw):
    try:
        dt = datetime.fromisoformat(str(raw).strip().strip('"'))
        return dt if dt.tzinfo else dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    except Exception:
        return None





def _iso_ts(v):
    """ISO 시각 문자열 → epoch. 못 읽으면 0.0."""
    try:
        s = str(v or "").strip()
        if not s:
            return 0.0
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return dt.timestamp()
    except Exception:
        return 0.0


def _qls_record_counter(ticket_id, counter_name):
    """261227-ABSORB-QUEUE-LOCK-SAFETY: 4종 실패 카운터 분리 기록(실패는 삼킴 · QUEUE_LOCK_SAFETY_V1=0 롤백)."""
    try:
        if str(os.environ.get("QUEUE_LOCK_SAFETY_V1", "1")).strip().lower() in ("0", "false", "off", "no", ""):
            return None
        from zr_modules import queue_lock_safety as _qls
        return _qls.record_failure_counter(ticket_id, counter_name)
    except Exception:
        return None


def _lease_until_ts(meta):
    return _iso_ts(meta.get("lease_until"))


def _mget(meta, key):
    """meta(dict) 또는 티켓 본문(str)에서 머리말 값 하나."""
    if isinstance(meta, dict):
        return meta.get(key) or ""
    m = re.search(r'(?m)^%s:\s*"?([^"\n]*)"?\s*$' % re.escape(key), meta or "")
    return m.group(1).strip() if m else ""


# 2026-12-27 RECLAIM_REQUIRE_IDLE_SIGNAL_V1: 임대(lease_until) 만료만으로 진행 중인
# 정상 장기 작업을 뺏지 않는다. 진행 신호가 TTL 창 안에 살아 있으면 alive 로 본다.
# 2026-12-27 RECLAIM_OWN_SIGNAL_V1: 그 신호는 점유 정본(queue_ssot_view.lease_is_active)과
# 같은 본인 신호만 센다 — 본인 진행 기록·본인 댓글·본인 심박·선점 시각.
# 파일 mtime·남의 댓글(last_comment_at/comment_at 작성자 불명 포함)·산출물/이벤트
# 시각(last_act)은 회수를 늦추지 못한다. 사람대기(wait_human)는 회수 제외.
# 롤백 RECLAIM_OWN_SIGNAL_V1=0 이면 옛 last_act 포함 판정으로 복귀(사람대기 제외는 유지).
_SIGNAL_META_KEYS = ("last_progress_at", "progress_at", "heartbeat_at",
                     "last_heartbeat_at", "last_comment_at", "comment_at")
_OWN_SIGNAL_KEYS = ("last_progress_at", "progress_at", "heartbeat_at",
                    "last_heartbeat_at", "claimed_at")
_OWN_LINE_RE = re.compile(
    r"(?m)^[-*]\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:?\d{2})?)"
    r"\s+(?:\[[^\]]*\]\s+)?([A-Za-z0-9_.-]+)\s*[:：]")
_OWN_LINE_RE2 = re.compile(
    r"(?m)^[-*]\s*\[(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?)\]\s*"
    r"\*\*([A-Za-z0-9_.-]+)\*\*\s*[:：]")


def _own_signal_enabled():
    return os.environ.get("RECLAIM_OWN_SIGNAL_V1", "1").strip() != "0"


def _holder_names(meta):
    names = [str(_mget(meta, k) or "").strip()
             for k in ("leased_by", "claimed_by")]
    names = [x for x in names if x and x.lower() != "any"]
    if not names:
        owner = str(_mget(meta, "owner") or "").strip()
        if owner and owner.lower() != "any":
            names = [owner]
    return names


_QGH_STATE_JSON_CACHE = {"key": None, "val": None}  # 261228 HOT_REPARSE_678 ⑦: (path, mtime_ns, size, ino) → json.loads 결과


def _qgh_load_state_json(path):
    """agent_state.json 같은 큰 상태 json 을 (path, mtime_ns, size, ino) 가 같으면 다시 파싱하지 않는다.
    QGH_STATE_CACHE_V1=0 이면 옛 동작(매번 read_text + json.loads)."""
    p = Path(path)
    if os.environ.get("QGH_STATE_CACHE_V1", "1").strip() == "0":
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        st = p.stat()
    except OSError:
        return json.loads(p.read_text(encoding="utf-8"))
    key = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    if _QGH_STATE_JSON_CACHE.get("key") == key:
        return _QGH_STATE_JSON_CACHE.get("val")
    val = json.loads(p.read_text(encoding="utf-8"))
    _QGH_STATE_JSON_CACHE["key"] = key
    _QGH_STATE_JSON_CACHE["val"] = val
    return val


def _bound_heartbeat(meta, record, now):
    """Only a heartbeat from this ticket's current assignment can extend it."""
    ticket = str(_mget(meta, "id") or "").strip()
    if not ticket or ticket != str(record.get("ticket") or "").strip():
        return 0.0
    start = max(_iso_ts(_mget(meta, key)) for key in ("claimed_at", "assigned_at"))
    seen = _iso_ts(record.get("last_seen") or record.get("updated_at"))
    return seen if start and start <= seen <= now else 0.0


def _bind_heartbeat():
    return queue_lease_guard_enabled() or os.getenv("QUEUE_RECLAIM_BOUND_HEARTBEAT_V1", "1") != "0"


def own_signal_ts(meta, body=""):
    """담당 본인 신호의 최신 시각만(점유 정본과 같은 기준).

    본인 진행/심박/선점 머리말(*_by 가 남이면 제외), 작성자가 본인인 댓글
    머리말, 본문 본인 이름 진행·댓글 줄, 이 티켓을 가리키는 본인 심박 파일.
    파일 mtime·남의 댓글·산출물/이벤트 시각은 세지 않는다.
    """
    names_list = _holder_names(meta)
    if not names_list:
        return 0.0
    names = {x.lower() for x in names_list}
    ts = 0.0
    for k in _OWN_SIGNAL_KEYS:
        by = str(_mget(meta, k[:-3] + "_by") or "").strip().lower()
        if by and by not in names:
            continue
        ts = max(ts, _iso_ts(_mget(meta, k)))
    for k in ("last_comment_at", "comment_at"):
        by = str(_mget(meta, k[:-3] + "_by") or "").strip().lower()
        if by and by in names:
            ts = max(ts, _iso_ts(_mget(meta, k)))
    text = body or (meta if isinstance(meta, str) else "")
    if not text and isinstance(meta, dict) and isinstance(meta.get("_body"), str):
        text = meta["_body"]
    if text:
        for rx in (_OWN_LINE_RE, _OWN_LINE_RE2):
            for m in rx.finditer(text):
                if m.group(2).strip().lower() in names:
                    ts = max(ts, _iso_ts(m.group(1).replace(" ", "T", 1)))
    who = names_list[0]
    if "/" not in who and "\\" not in who and ".." not in who:
        tid = str(_mget(meta, "id") or "").strip()
        home = os.path.expanduser("~/.hermes")
        try:
            d = json.loads(Path(home, "worker_status", who + ".json").read_text(encoding="utf-8"))
            rec_tid = str(d.get("ticket") or "").strip()
            if (str(d.get("status") or "").strip().lower() in ("working", "busy")
                    and not (tid and rec_tid and rec_tid != tid)):
                if _bind_heartbeat():
                    ts = max(ts, _bound_heartbeat(meta, d, time.time()))
                else:
                    ts = max(ts, _iso_ts(d.get("updated_at")), _iso_ts(d.get("last_seen")))
        except Exception:
            pass
        try:
            d = _qgh_load_state_json(Path(home, "state", "agent_state.json"))
            rec = (d.get("agents") or {}).get(who) or {}
            rec_tid = str(rec.get("ticket") or "").strip()
            if (str(rec.get("state") or "").strip().lower() == "working"
                    and not (tid and rec_tid and rec_tid != tid)):
                if _bind_heartbeat():
                    ts = max(ts, _bound_heartbeat(meta, rec, time.time()))
                else:
                    ts = max(ts, _iso_ts(rec.get("last_seen")), _iso_ts(rec.get("updated_at")))
        except Exception:
            pass
    return ts


def _progress_signal_ts(meta, last_act):
    """옛 신호(롤백 전용): 호출자 last_act(티켓 mtime/comment·산출물·이벤트) + 심박."""
    ts = float(last_act or 0.0)
    for k in _SIGNAL_META_KEYS:
        ts = max(ts, _iso_ts(_mget(meta, k)))
    who = str(_mget(meta, "claimed_by") or _mget(meta, "owner") or "").strip()
    if who and who.lower() != "any" and "/" not in who and "\\" not in who and ".." not in who:
        home = os.path.expanduser("~/.hermes")
        try:
            d = json.loads(Path(home, "worker_status", who + ".json").read_text(encoding="utf-8"))
            if str(d.get("status") or "").strip().lower() in ("working", "busy"):
                if _bind_heartbeat():
                    ts = max(ts, _bound_heartbeat(meta, d, time.time()))
                else:
                    ts = max(ts, _iso_ts(d.get("updated_at")), _iso_ts(d.get("last_seen")))
        except Exception:
            pass
        try:
            d = _qgh_load_state_json(Path(home, "state", "agent_state.json"))
            rec = (d.get("agents") or {}).get(who) or {}
            if str(rec.get("state") or "").strip().lower() == "working":
                if _bind_heartbeat():
                    ts = max(ts, _bound_heartbeat(meta, rec, time.time()))
                else:
                    ts = max(ts, _iso_ts(rec.get("last_seen")), _iso_ts(rec.get("updated_at")))
        except Exception:
            pass
    return ts

def queue_lease_guard_enabled():
    return os.getenv("ENV") != "0" and os.getenv("QDB_LEASE_GUARD_V1", "1") != "0"


def queue_lease_window(ttl_sec, quiet_sec):
    # Reuse the established 30-minute window and existing quiet floor.
    return min(1800, max(ttl_sec, quiet_sec))


def queue_lease_nonactionable(meta):
    if str(meta.get("already_live") or "").strip().lower() in ("1", "true", "yes", "y"):
        return True
    own_id = str(meta.get("id") or "").strip().upper()
    return any(re.fullmatch(r"\d{6}-[A-Z0-9][A-Z0-9-]*", ref) and ref != own_id
               for ref in (str(meta.get(k) or "").strip().upper()
                           for k in ("duplicate_of", "merged_into", "representative_ticket")))


def _bounded_reclaim_lease(meta, lease, ttl_sec, now):
    if not queue_lease_guard_enabled():
        return lease
    claimed = _iso_ts(_mget(meta, "claimed_at"))
    if not 0 < claimed <= now:
        return lease
    signal = own_signal_ts(meta)
    if not claimed <= signal <= now:
        signal = claimed
    cap = signal + ttl_sec
    return min(lease, cap) if lease else cap


def reclaim_decision(meta, last_act, ttl_sec, now=None, dead=False):
    """회수 판정 한 곳 (261217-65).

    반환 (state, expires, asked):
      alive   — 아직 회수 때가 아니다
      ask     — 만료됐고 아직 묻지 않았다 → '아직 하고 있어요?' 한 번 묻고 끝
      wait    — 물었고 유예(_ASK_GRACE) 안이다
      reclaim — 물었고 유예도 지났다 → 회수
    임대 만료(lease_until)를 먼저 보고, 없을 때만 본인 신호 + TTL 로 본다.
    RECLAIM_OWN_SIGNAL_V1=1(기본)이면 last_act(파일 mtime·남의 댓글·산출물)는
    판정에 쓰지 않고 본인 신호(own_signal_ts)만 쓴다(=0 롤백).
    사람대기(wait_human)는 어느 경우에도 회수하지 않는다.
    """
    if now is None:
        now = time.time()
    lease = _iso_ts(_mget(meta, "lease_until"))
    asked = _iso_ts(_mget(meta, "reclaim_asked_at"))
    if str(_mget(meta, "wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return "alive", lease, asked
    if queue_lease_guard_enabled():
        ttl_sec = queue_lease_window(ttl_sec, MIN_QUIET_RECLAIM_SEC)
        lease = _bounded_reclaim_lease(meta, lease, ttl_sec, now)
    if not _own_signal_enabled():
        expires = lease if lease else (last_act + ttl_sec)
        if asked and last_act > asked:
            asked = 0.0
        if dead is not True and os.environ.get("RECLAIM_REQUIRE_IDLE_SIGNAL_V1", "1").strip() != "0":
            try:
                _sig = _progress_signal_ts(meta, last_act)
            except Exception:
                _sig = float(last_act or 0.0)
            if (now - _sig) < ttl_sec:
                return "alive", max(expires, _sig + ttl_sec), asked
        stale = (now > expires) or (dead is True)
        if not stale:
            if asked == 0.0 and expires - now <= 900 and now - last_act >= 900:
                return "ask", expires, 0.0
            return "alive", expires, asked
        if asked == 0.0:
            return "ask", expires, 0.0
        if now - asked < _ASK_GRACE:
            return "wait", expires, asked
        return "reclaim", expires, asked
    try:
        sig = own_signal_ts(meta)
    except Exception:
        sig = 0.0
    # 임대 없을 때 만료 기준은 본인 신호(배정 직후 유예용 assigned_at 포함)뿐.
    if queue_lease_guard_enabled() and sig > now:
        sig = 0.0
    base = max(sig, _iso_ts(_mget(meta, "assigned_at")))
    expires = lease if lease else (base + ttl_sec if base else 0.0)
    if asked and sig > asked:
        asked = 0.0   # 물은 뒤 본인이 다시 움직였다 → 새로 센다(남의 댓글은 아님)
    if dead is not True and os.environ.get("RECLAIM_REQUIRE_IDLE_SIGNAL_V1", "1").strip() != "0":
        if sig and (now - sig) < ttl_sec:
            return "alive", max(expires, sig + ttl_sec), asked
    stale = (now > expires) or (dead is True)
    if not stale:
        if asked == 0.0 and expires - now <= 900 and now - sig >= 900:
            return "ask", expires, 0.0
        return "alive", expires, asked
    if asked == 0.0:
        return "ask", expires, 0.0
    if now - asked < _ASK_GRACE:
        return "wait", expires, asked
    return "reclaim", expires, asked

def _reclaim_evidence_v1(meta, last_act, ttl_sec, now, state_verdict, state_record, min_quiet):
    """Only a current-ticket execution PID is early-death evidence.
    Claim CLI PID is not worker liveness. Old/unbound state falls back to lease+ask.
    Return (decision, expiry, asked, proven_dead, matching_state).
    """
    m = dict(meta or {})
    rec = state_record if isinstance(state_record, dict) else {}
    tid = str(m.get("id") or "").strip()
    claimed = _iso_ts(m.get("claimed_at"))
    seen = _iso_ts(rec.get("last_seen") or rec.get("updated_at"))
    if _own_signal_enabled():
        # 남의 댓글로 바뀐 mtime(last_act)은 죽음 판정·유예를 늦추지 못한다.
        signal = own_signal_ts(m)
        if queue_lease_guard_enabled() and signal > now:
            signal = 0.0
        last_act = max(signal, claimed)
    else:
        last_act = max(float(last_act or 0), claimed)
    matching = bool(tid and str(rec.get("ticket") or "").strip() == tid and
                    claimed and claimed <= seen <= now + 5)
    if _bind_heartbeat():
        matching = bool(_bound_heartbeat(m, rec, now))
    # pid_kind must be emitted by the execution wrapper, never the short claim CLI.
    trusted = matching and rec.get("pid_kind") == "execution" and bool(rec.get("pid"))
    if trusted:
        last_act = max(last_act, seen)
    if last_act > now + 5:
        return "alive", _iso_ts(m.get("lease_until")), 0.0, False, matching
    # 2026-12-29 keyring_2: 일꾼 상태파일이 '이 티켓을 working' 이라 말하고 최신이면 살아 있는 것으로 본다.
    #   (진행 기록을 안 남긴 채 도구 호출로 오래 일하는 일꾼이 '무기록'으로 회수되던 것)
    #   롤백: RECLAIM_WORKER_STATUS_ALIVE_V1=0
    if os.environ.get("RECLAIM_WORKER_STATUS_ALIVE_V1", "1").strip() != "0":
        try:
            _wsw = str(m.get("claimed_by") or m.get("owner") or "").strip()
            _wsr = _worker_status(_wsw) if _wsw else None
            if isinstance(_wsr, dict):
                _wst = str(_wsr.get("status") or "").strip().lower()
                _wtk = str(_wsr.get("ticket") or "").strip()
                _wseen = _iso_ts(_wsr.get("last_seen") or _wsr.get("updated_at"))
                if _bind_heartbeat():
                    _wseen = _bound_heartbeat(m, _wsr, now)
                _ticket_matches = (_wtk == tid and bool(tid)) if queue_lease_guard_enabled() else (not _wtk or _wtk == tid)
                if (_wst in ("working", "busy") and _ticket_matches
                        and _wseen and now - _wseen < max(min_quiet, 600)):
                    return "alive", _iso_ts(m.get("lease_until")), 0.0, False, matching
        except Exception:
            pass
    if trusted and state_verdict == "alive" and now - seen < min_quiet:
        return "alive", _iso_ts(m.get("lease_until")), 0.0, False, matching
    dead = bool(trusted and state_verdict == "dead" and now - last_act >= min_quiet)
    lease = _iso_ts(m.get("lease_until"))
    # A lease from a previous attempt is not authority to reclaim a new attempt.
    if claimed and lease and lease <= claimed:
        m["lease_until"] = ""
    if claimed and now - claimed < min_quiet and not dead:
        return "alive", _iso_ts(m.get("lease_until")), 0.0, False, matching
    state, expires, asked = reclaim_decision(m, last_act, ttl_sec, now, dead)
    return state, expires, asked, dead, matching


def reclaim_working_files(limit=5, hours=6):
    """Compatibility only: global backup mtimes are not proof of a particular worker's work."""
    return []


def _agent_state_check(who):
    """261217-9903: agent_state.json 의 상태 한 줄(+PID 생존)로 일꾼이 살아 있는지 본다.
    반환 ('alive'|'dead'|'not_working'|'unknown', rec)."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_state as _as
        return _as.is_working(who)
    except Exception:
        return "unknown", {}


def _agent_state_idle(who, note="reaped"):
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_state as _as
        _as.set_state(who, "idle", note=note)
    except Exception:
        pass

def _prework_dst(root, meta, name):
    """261217-9910: 선작업 티켓은 대기/ 가 아니라 보조/ 로 돌려보낸다(대기 숫자 착시 방지)."""
    m = meta or {}
    _pre = (str(m.get("prework") or "").strip().lower() in ("1", "true", "yes")
            or str(m.get("lane") or "").strip().lower() in ("prework", "보조")
            or str(m.get("title") or "").strip().startswith("[선작업]"))
    d = (root / "보조") if _pre else (root / "대기")
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def _elapsed_min(meta, ttl_sec=0):
    """261222-108 N4: claimed_at(없으면 마지막 기록) 경과분. 실패하면 ttl_sec//60."""
    try:
        _ca = _adapt_ts((meta or {}).get("claimed_at"))
        if _ca:
            return max(0, int((time.time() - _ca.timestamp()) // 60))
    except Exception:
        pass
    return max(0, int((ttl_sec or 0) // 60))


def _ev_reclaimed(prev, meta, p, nth, ttl_sec, min_quiet, dead=False):
    """회수 사실을 원 담당자에게 /events 로 알린다(261218-개선1 요구 3).

    예전에는 물어보는 안내만 가고 실제 회수는 알림 없이 지나갔다. 담당자는 자기 티켓이
    사라진 것을 나중에야 알았다. 회수 즉시 한 건 보낸다.
    """
    pe = globals().get("post_event")
    if not pe or not prev:
        return
    tid = meta.get("id") or p.stem
    try:
        pe({"source": "queue_board", "to": prev,
            "task": "[%s] 회수 알림 — 대기로 돌아갔습니다" % tid,
            "status": "notice",
            "summary": ("%s 티켓을 대기로 회수했습니다(무기록 최소 창 %d분 · 반납 %d회). "
                        "이어서 하려면 대기에서 다시 잡으세요: queue_board.py claim --id %s --who %s"
                        % ("죽은 것으로 판단해" if dead is True else "진행 기록이 %d분 없어" % _elapsed_min(meta, ttl_sec),
                           int(min_quiet // 60), nth, tid, prev))})
    except Exception:
        pass


def _ev_held(prev, meta, p, nth, ttl_sec, min_quiet):
    """3회 반납으로 대기 차단(ready=false) 격리될 때 원 담당자에게도 알린다(261218-개선1 요구 3)."""
    pe = globals().get("post_event")
    if not pe or not prev:
        return
    tid = meta.get("id") or p.stem
    try:
        pe({"source": "queue_board", "to": prev,
            "task": "[%s] 회수 알림 — 대기 차단(ready=false)으로 격리됐습니다" % tid,
            "status": "notice",
            "summary": ("%d회 반납되어 대기에서 ready=false+blocked_reason으로 격리했습니다(무기록 최소 창 %d분). "
                        "이어서 하려면 총괄팀 결정 뒤에 다시 잡으세요." % (nth, int(min_quiet // 60)))})
    except Exception:
        pass


def _is_manual_only(who):
    w = str(who or "").strip().lower()
    if not w:
        return False
    for base in (os.path.expanduser("~/.hermes/worker_status"), "/home/fred9303/.hermes/worker_status"):
        p = os.path.join(base, f"{w}.json")
        if os.path.isfile(p):
            try:
                d = json.loads(Path(p).read_text(encoding="utf-8"))
                mo = d.get("manual_only")
                return mo is True or str(mo or "").strip().lower() in ("true", "1", "yes")
            except Exception:
                return False
    return False


def _trigger_ticket_wake_no_block():
    if os.environ.get("QUEUE_SKIP_WAKE_ON_REAP") == "1":
        return
    try:
        wake_py = "/home/fred9303/.hermes/scripts/ticket_wake.py"
        if os.path.isfile(wake_py):
            subprocess.Popen(
                [sys.executable, wake_py, "--no-block"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    except Exception:
        pass


def _invalidate_caches():
    """reap/주기 해제 직후 파일 목록·파일락 캐시(_ACTIVE_TARGET_MEMO)를 즉시 비운다."""
    fn = globals().get("_invalidate_file_cache")
    if callable(fn):
        try:
            fn()
        except Exception:
            pass
    try:
        from zr_modules import qb_split_store as _qbs
        _qbs._invalidate_file_cache()
    except Exception:
        pass


def _wait_display_refresh(root, dst):
    """261228-QB-RELEASE-CLOSE(슬롯2): 회수 직후 대기 티켓 표시 즉시 갱신(실패는 삼킴)."""
    try:
        if str(os.environ.get("QB_RELEASE_REFRESH_V1", "1")).strip().lower() in ("0", "false", "off", "no"):
            return
        fn = globals().get("refresh_wait_display")
        if not callable(fn):
            import queue_board as _qb_rd
            fn = getattr(_qb_rd, "refresh_wait_display", None)
        if callable(fn):
            fn(root, dst)
    except Exception:
        pass


# ── 270101-REPEAT-CLAIM-FIX: repeat_claim(reclaim_extra_24h 498·double_within_60s 2) 근본 수리 ──
#  (A) QUOTA_RESET_WAIT·반복 lease_expired_unanswered·owner_mismatch 회수 직후 즉시 재선점(스래시) 차단:
#      · 한도 초기화 대기 티켓: 실패 일꾼에 제한적 한도 쿨다운(limit_locks.json) + owner=any + 티켓 resume_after 백오프
#      · 그 외 반복 회수: 티켓에 짧은 resume_after 백오프(2·4·8·15분 상한)
#      · owner_mismatch: leased_by/lease_token 비움 + owner가 어긋난 당사자면 any로 풀어 재충돌 방지
#  (C) reap_stale 직렬화: /tmp flock(비차단)으로 같은 티켓 이중 회수 방지.
#  롤백(1초): QUEUE_REAP_BACKOFF_V1=0 → 쿨다운·백오프 없음(종전과 동일) · QUEUE_REAP_LOCK_V1=0 → 직렬화 없음.
_REAP_ANON_WHO = ("", "any", "unknown", "none", "null", "-", "?", "대기", "진행중")
_REAP_QUOTA_RE = re.compile(r"한도\s*초기화|quota[_\s-]?reset|quota\s*(?:wait|exceeded|exhausted)", re.I)


def _reap_backoff_cfg():
    def _i(name, default):
        try:
            return int(str(os.environ.get(name, "") or default) or default)
        except Exception:
            return default
    return {
        "on": str(os.environ.get("QUEUE_REAP_BACKOFF_V1", "1")).strip().lower() not in ("0", "false", "off", "no"),
        "quota_min": max(1, min(60, _i("QUEUE_REAP_QUOTA_COOLDOWN_MIN", 10))),
        "ticket_min": max(1, min(10, _i("QUEUE_REAP_TICKET_BACKOFF_MIN", 2))),
        "mismatch_min": max(1, min(10, _i("QUEUE_REAP_MISMATCH_BACKOFF_MIN", 1))),
    }


def _reap_quota_evidence(meta, body):
    """QUOTA_RESET_WAIT(한도 초기화 대기) 흔적: 머리말 cause 또는 본문 로그."""
    m = meta or {}
    for k in ("retry_cause", "cause_code", "return_reason", "reclaim_reason", "reclaim_evidence_kind"):
        v = str(m.get(k) or "").strip()
        if v and _REAP_QUOTA_RE.search(v):
            return True
    return bool(_REAP_QUOTA_RE.search(body or ""))


def _reap_limit_lock_cooldown(worker, minutes, why):
    """state/limit_locks.json(일꾼 한도 잠금표)에 쿨다운 1건 기록.
    기존 스키마({until_ts,since,strikes,why}) 보존 · flock + tmp fsync + os.replace · 실패는 삼킴.
    이미 더 긴 잠금(다른 감시자의 한도 잠금 등)이 있으면 그대로 둔다."""
    w = str(worker or "").strip().lower()
    if w in _REAP_ANON_WHO:
        return None
    try:
        add_s = max(60, int(minutes) * 60)
    except Exception:
        return None
    try:
        import fcntl
        p = Path(os.environ.get("QUEUE_LIMIT_LOCKS_PATH")
                 or os.path.join(os.path.expanduser("~"), ".hermes", "state", "limit_locks.json"))
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p) + ".flock", os.O_CREAT | os.O_RDWR, 0o664)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            d = {}
            try:
                if p.is_file():
                    _ld = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(_ld, dict):
                        d = _ld
            except Exception:
                d = {}
            now_i = int(time.time())
            prev = d.get(w) if isinstance(d.get(w), dict) else {}
            try:
                prev_until = float(prev.get("until_ts") or 0)
            except Exception:
                prev_until = 0.0
            until_i = now_i + add_s
            if prev_until >= until_i:
                return dict(prev)
            now_iso_v = datetime.now().astimezone().replace(microsecond=0).isoformat()
            active_prev = prev_until > now_i
            try:
                strikes = (int(prev.get("strikes") or 0) + 1) if active_prev else 1
            except Exception:
                strikes = 1
            rec = {"until_ts": until_i,
                   "since": (prev.get("since") or now_iso_v) if active_prev else now_iso_v,
                   "strikes": strikes,
                   "why": str(why or ("한도 초기화 대기 회수 — 재선점 쿨다운 %d분" % int(minutes)))[:160]}
            d[w] = rec
            tmp = p.with_name(p.name + ".tmp.%d" % os.getpid())
            with open(tmp, "w", encoding="utf-8") as _f:
                _f.write(json.dumps(d, ensure_ascii=False, indent=1))
                _f.flush()
                os.fsync(_f.fileno())
            os.replace(tmp, p)
            return rec
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)
    except Exception:
        return None


def reap_stale(root, ttl_sec=None):
    """270101 (C) 직렬화 래퍼: 같은 큐에 대한 reap_stale 동시 실행을 /tmp flock(비차단)으로 막는다.
    이미 다른 프로세스가 회수 중이면 빈 목록으로 즉시 반환(이중 회수·중복 전이 방지).
    롤백(1초): QUEUE_REAP_LOCK_V1=0 → 래퍼 없이 종전처럼 바로 실행."""
    _lf = None
    if str(os.environ.get("QUEUE_REAP_LOCK_V1", "1")).strip() != "0":
        try:
            import fcntl as _fc_r
            import hashlib as _hl_r
            _key = _hl_r.sha1(str(Path(root).resolve()).encode("utf-8")).hexdigest()[:16]
            _lf = open("/tmp/queue_reap_%s.lock" % _key, "w")
            try:
                _fc_r.flock(_lf.fileno(), _fc_r.LOCK_EX | _fc_r.LOCK_NB)
            except OSError:
                _lf.close()
                return []
        except Exception:
            _lf = None
    try:
        return _reap_stale_locked(Path(root), ttl_sec)
    finally:
        if _lf is not None:
            try:
                _lf.close()
            except Exception:
                pass


def _reap_stale_locked(root, ttl_sec=None):
    if ttl_sec is None: ttl_sec = REAP_TTL_SEC
    now = time.time()
    reaped = []
    for p in active_files(root):
        try:
            meta, body = parse(p)
            # 사람대기는 회수 제외(점유 정본과 같은 기준, 죽음 판정보다 먼저).
            if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
                continue
            # 261217-136 (제안 108): 작업 완료 표시(work_done_at)가 이미 적힌 티켓은 회수하지 않는다.
            if str(meta.get("work_done_at") or "").strip():
                continue
            # 261223-CORE-050 (ENTRY4_FINALIZE_V1): finalizing 600초 보호락 구간이면 감독관/자동 재배정 차단.
            try:
                from zr_modules import zr_queue as _zrq46
                _tid46 = str(meta.get("id") or p.stem).strip()
                _prot46, _ = _zrq46.is_finalizing_protected(_tid46)
                if _prot46:
                    continue
            except Exception:
                pass
            # 30분(REAP_TTL_SEC) 동안 진행 기록(파일 수정 시각)이 없으면 선점 해제.
            # 일하는 담당자는 30분마다 진행 기록을 적는다(touch 로 시간만 갱신해도 된다).
            if queue_lease_guard_enabled():
                eff_ttl = queue_lease_window(ttl_sec, MIN_QUIET_RECLAIM_SEC)
            else:
                eff_ttl = max(ttl_sec, LONG_TASK_TTL_SEC) if is_long_task(meta, body) else ttl_sec
            last_act = effective_last_progress(p, meta, body)
            if _own_signal_enabled():
                _own = max(own_signal_ts(meta, body), _iso_ts(meta.get("claimed_at")))
                if _own:
                    last_act = _own
            _owner = meta.get("claimed_by") or p.parent.name
            # 261223-AUTO-HEAL-PACK: manual_only(pickle_3 등) 일꾼 진행중에 들어가면 즉시 대기/ 방류
            if _is_manual_only(_owner) or _is_manual_only(p.parent.name):
                _mo_who = _owner if _is_manual_only(_owner) else p.parent.name
                dst = _prework_dst(root, meta, p.name)
                upd = {"status": "대기", "ready": "true", "claimed_by": "",
                       "reclaim_asked_at": "", "lease_until": "",
                       "reaped_from": _mo_who}
                if str(meta.get("owner") or "").strip().lower() == str(_mo_who).strip().lower():
                    upd["owner"] = "any"
                write_fm(p, meta, body, upd)
                os.rename(p, dst)
                _wait_display_refresh(root, dst)
                try:
                    append_log(dst, f"queue_board: manual_only({_mo_who}) 오배정 즉시 대기/ 방류")
                except Exception:
                    pass
                reaped.append(meta.get("id") or p.stem)
                continue
            # 261214-106: 방금 넘긴 일은 담당이 팀 기록에서 조용해도 바로 거두지 않는다.
            # 배정 안내 뒤 몇 초 만에 대기로 돌아가 안내와 실제 자리가 어긋나던 재발 방지.
            _recent_claim = False
            for _k in ("claimed_at", "assigned_at"):
                _v = str(meta.get(_k) or "").strip()
                if not _v:
                    continue
                try:
                    _dt = datetime.fromisoformat(_v.replace("Z", "+00:00"))
                    if _dt.tzinfo is None:
                        _dt = _dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
                    if time.time() - _dt.timestamp() < 30 * 60:
                        _recent_claim = True
                except Exception:
                    pass
            _st_v, _st_rec = _agent_state_check(_owner)
            _evidence_v1 = os.environ.get("QUEUE_RECLAIM_EVIDENCE_V1", "1").strip() != "0"
            _matching_state = False
            if _evidence_v1:
                # Claim subprocess PID exits immediately; do not infer worker death from it.
                _min_quiet = max(_RECLAIM_MIN_QUIET_FLOOR, int(globals().get("MIN_QUIET_RECLAIM_SEC") or _RECLAIM_MIN_QUIET_FLOOR))
                _state, _expires, _asked_pre, _dead, _matching_state = _reclaim_evidence_v1(
                    dict(meta, _body=body), last_act, eff_ttl, now, _st_v, _st_rec, _min_quiet)
            else:
                if _st_v == "alive":
                    continue
                _dead = _worker_is_dead(_owner)
                if _st_v == "dead":
                    _dead = True
                if _RECLAIM_TIMEOUT_1800_V1:
                    # 261226: 900 상한 캡 제거 — 정본 30분(1800s)을 15분으로 깎지 않는다.
                    _min_quiet = int(globals().get("MIN_QUIET_RECLAIM_SEC") or 1800)
                else:
                    _min_quiet = min(int(globals().get("MIN_QUIET_RECLAIM_SEC") or 900), 900)
                if _dead is True and (now - last_act) < _min_quiet:
                    _dead = False
                if _recent_claim and not (_dead is True and (now - last_act) >= _RECLAIM_LEGACY_FLOOR):
                    continue
                _state, _expires, _asked_pre = reclaim_decision(dict(meta, _body=body), last_act, eff_ttl, now, _dead is True)
            # 261228-81: claimed_by 와 leased_by 가 어긋난 채 임대가 실제로 만료된 티켓은
            # 점유자 심박이 다른 티켓의 working 이어도 alive 로 남기지 않는다(만료 임대 교착 해소).
            _mismatch_expired = False
            if os.environ.get("QUEUE_MISMATCH_LEASE_RECLAIM_V1", "1").strip() != "0":
                _leaser_m = str(meta.get("leased_by") or "").strip()
                _claimer_m = str(meta.get("claimed_by") or "").strip()
                _lease_ts_m = _iso_ts(meta.get("lease_until"))
                _mismatch_expired = bool(_leaser_m and _claimer_m
                                         and _leaser_m.lower() != _claimer_m.lower()
                                         and _lease_ts_m and now > _lease_ts_m)
            if _mismatch_expired and _state == "alive":
                _state = "ask"
                _asked_pre = _iso_ts(meta.get("reclaim_asked_at"))
            _stale = _state in ("ask", "wait", "reclaim")
            # 261222-108 N4: 고정값 대신 claimed_at 경과분을 실제로 센다(없으면 마지막 기록 기준).
            if os.environ.get("QUEUE_ROLLBACK_108", "") == "1":
                _mins = max(0, int(ttl_sec // 60))
            else:
              try:
                _ca = _adapt_ts(meta.get("claimed_at"))
                _mins = max(0, int((now - _ca.timestamp()) // 60)) if _ca else max(0, int((now - last_act) // 60))
              except Exception:
                _mins = max(0, int(ttl_sec // 60))
            if _dead is True:
                _stale = True
            if _stale:
                # 2026-12-17 (사용자 지시): 뺏기 전에 먼저 묻는다 — "아직 하고 있어요?"
                # 묻고 _ASK_GRACE 안에 진행 기록(touch)이 없을 때만 회수한다.
                _asked = _asked_pre   # reclaim_decision 이 계산(물은 뒤 진행 기록 있으면 0)
                if _dead is True:
                    _asked = 0.0  # 죽은 PID: 묻지 않고 바로 회수(261217-9903)
                if _asked == 0.0 and _dead is not True:
                    try:
                        # 2026-12-17 08:55 제안 132: 확인을 적으면서 티켓 mtime 을 바꾸면
                        # 다음 회차에 last_act > asked 로 리셋되어 10분 유예가 무력화된다.
                        # 물음 표시를 쓰기 전 mtime 을 저장해 두고 쓰기 뒤에 되돌린다.
                        _ask_st = p.stat()
                        if not _reclaim_ask_dedupe_allow(str(meta.get('id') or p.stem), now, _ASK_GRACE):
                            continue
                        write_fm(p, meta, body, {"reclaim_asked_at": now_iso()})
                        append_log(p, f"queue_board: {_owner or '?'} 에게 '아직 하고 있어요?' 확인 발송 — {int(_ASK_GRACE // 60)}분 안에 진행 기록이 없으면 대기로 돌린다")
                        os.utime(p, (_ask_st.st_atime, _ask_st.st_mtime))
                    except Exception:
                        pass
                    try:
                        post_event({"source": "queue_board", "to": _owner or meta.get("owner") or "any",
                                    "task": f"[{meta.get('id') or p.stem}] 아직 하고 있어요?",
                                    "status": "notice",
                                    "summary": (f"진행 기록이 {max(0,int((now-last_act)//60))}분 없어 확인을 보냅니다. "
                                                if _evidence_v1 else f"진행 기록이 {int(eff_ttl // 60)}분 넘게 없어 확인을 보냅니다. ")
                                               + f"{int(_ASK_GRACE // 60)}분 안에 touch 로 진행 기록을 남기면 그대로 이어서 하세요. "
                                               f"답이 없으면 대기로 돌려 다른 사람이 가져갈 수 있게 합니다."})
                    except Exception:
                        pass
                    continue
                if now - _asked < _ASK_GRACE:
                    continue
                prev = meta.get("claimed_by", "")
                # 261213-43 후속: 선행 일이 막혀 있어 아무것도 못 하는 티켓(blocked_reason 있음)은
                # 일꾼의 무응답이 아니다. 반납 횟수를 올리지 않아 3회 격리로 흘러가지 않게 한다.
                _blocked = str(meta.get("blocked_reason") or "").strip()
                nth = int(meta.get("return_count") or 0) + (0 if (_blocked or _mismatch_expired) else 1)
                _quiet_min = max(0, int((now - last_act) // 60))
                _return_evidence = {}
                if _evidence_v1:
                    try:
                        _reclaim_n = max(0, int(meta.get("reclaim_count_v1") or 0))
                    except (TypeError, ValueError):
                        _reclaim_n = 0
                    _return_evidence = {
                        "reclaim_count_v1": str(_reclaim_n + (0 if _blocked else 1)),
                        "reclaim_evidence_kind": "blocked_dependency" if _blocked else
                            ("execution_pid_dead" if _dead is True else "lease_expired_unanswered"),
                        "reclaim_elapsed_min": str(_mins),
                        "reclaim_quiet_min": str(_quiet_min),
                    }

                # 2026-12-22 보류 폐지(구 261213-35 격리 유지): 보류/가 아니라
                # 대기/에서 ready=false+blocked_reason으로 격리한다.
                _iso_n = int(os.environ.get("QUEUE_REAP_ISOLATE_N", "2") or 2)
                if nth >= _iso_n:
                    dst = _prework_dst(root, meta, p.name)
                    _hv = _hold.values("", decision_owner=meta.get("decision_owner") or "총괄팀",
                                       resume_after=meta.get("resume_after") or _hold.default_resume()) if _hold else {}
                    # 261225-STAGE3: 자동 격리에서 decision_owner="총괄팀"(독약 딱지)을 다시 붙이지 않는다 → escalated_to
                    _do_keep = str(meta.get("decision_owner") or "").strip().strip('"').strip("'")
                    upd = {"status": "대기", "ready": "false", "claimed_by": "", "reaped_from": prev,
                           "reclaim_asked_at": "",
                           "blocked_reason": _blocked or ("2회 반복 회수 — 분해 필요(261224-P0-STRUCT-NAS-QUEUE)" if nth < 3 else "3회 반납 초과 — 선행 일 확인 필요"),
                           "decision_owner": _do_keep if _do_keep != "총괄팀" else "",
                           "escalated_to": "총괄팀",
                           "resume_after": _hv.get("resume_after") or "", 
                           "return_count": str(nth), "returned_at": now_iso(),
                           "escalated_at": now_iso(),
                           "escalated_reason": f"{nth}회 반납 초과 — 대기열 자동 복귀 중단(261213-35)"}
                    if _evidence_v1:
                        upd.update(_return_evidence)
                        upd["lease_until"] = ""
                    write_fm(p, meta, body, upd)
                    os.rename(p, dst)
                    _wait_display_refresh(root, dst)
                    if not _evidence_v1 or _matching_state:
                        _agent_state_idle(prev, "held")
                    try:
                        if _evidence_v1:
                            append_log(dst, f"queue_board: {prev or '?'} 경과 {_mins}분/무진행 {_quiet_min}분; "
                                            f"{_return_evidence.get('reclaim_evidence_kind')} / 총반납 {nth}회 → 대기 차단(ready=false) 격리")
                        else:
                            append_log(dst, f"queue_board: {prev or '?'} {int(ttl_sec // 60)}분 무응답 {nth}회 누적 → 대기 차단(ready=false) 격리(보류 폐지)")
                    except Exception:
                        pass
                    reaped.append(meta.get("id") or p.stem)
                    if not _blocked:
                        _qls_record_counter(meta.get("id") or p.stem, "system_reclaim" if _dead is True else "timeout_no_heartbeat")
                    _ev_held(prev, meta, p, nth, ttl_sec, _min_quiet)
                    post_event({"source": "queue_board", "to": "pickle",
                                "task": f"[{meta.get('id') or p.stem}] {nth}회 반납 초과 — 대기 차단 격리",
                                "status": "blocked",
                                "summary": (f"경과 {_mins}분/무진행 {_quiet_min}분, 총반납 {nth}회; "
                                            f"대기에서 ready=false로 격리. 총괄 확인 후 재개 결정."
                                            if _evidence_v1 else
                                            f"{nth}회 이상 30분 무응답 반납되어 대기에서 ready=false+blocked_reason으로 격리했습니다(보류 폐지). 피클 확인 후 재개·취소를 결정해 주세요.")})
                else:
                    dst = _prework_dst(root, meta, p.name)     # 261217-9910
                    upd = {"status": "대기", "claimed_by": "", "reaped_from": prev,
                           "reclaim_asked_at": "", "lease_until": "",
                           "return_count": str(nth), "returned_at": now_iso()}
                    if _blocked:
                        upd["blocked_reason"] = _blocked
                    if nth >= 2 or _dead is True:
                        upd["owner"] = "any"   # 2회 반납 또는 죽은 PID: 같은 사람에게 다시 주지 않는다
                    if _evidence_v1:
                        upd.update(_return_evidence)
                    if _mismatch_expired:
                        upd["leased_by"] = ""
                        upd["lease_token"] = ""
                        upd["reclaim_evidence_kind"] = "lease_expired_owner_mismatch"
                    # 270101-REPEAT-CLAIM-FIX (A/C): 반복 재선점·스래시 차단 —
                    #  한도 초기화 대기(QUOTA_RESET_WAIT) 티켓이면 실패 일꾼에 한도 쿨다운·owner=any,
                    #  반복 lease_expired_unanswered·owner_mismatch 면 짧은 resume_after 백오프를 건다.
                    #  롤백(1초): QUEUE_REAP_BACKOFF_V1=0.
                    if not _blocked:
                        try:
                            _bk_cfg = _reap_backoff_cfg()
                            if _bk_cfg["on"]:
                                _bk_min = 0
                                _bk_kind = str((_return_evidence or {}).get("reclaim_evidence_kind") or "")
                                if _reap_quota_evidence(meta, body):
                                    _q_cd = _bk_cfg["quota_min"]
                                    _q_rec = _reap_limit_lock_cooldown(
                                        prev, _q_cd,
                                        "QUOTA_RESET_WAIT 회수 — 재선점 쿨다운 %d분" % _q_cd)
                                    if _q_rec:
                                        upd["quota_cooldown_until"] = datetime.fromtimestamp(
                                            float(_q_rec.get("until_ts") or 0)).astimezone().isoformat(timespec="seconds")
                                    upd["owner"] = "any"   # 한도 소진 일꾼에게 다시 묶지 않고 다른 일꾼이 가져가게
                                    _bk_min = max(_bk_min, _bk_cfg["ticket_min"])
                                elif _mismatch_expired:
                                    _bk_min = max(_bk_min, _bk_cfg["mismatch_min"])
                                    _own_l = str(meta.get("owner") or "").strip().lower()
                                    if _own_l and _own_l in (str(meta.get("leased_by") or "").strip().lower(),
                                                             str(prev or "").strip().lower()):
                                        upd["owner"] = "any"
                                elif _bk_kind == "lease_expired_unanswered":
                                    try:
                                        _rc_n = max(1, int(str((_return_evidence or {}).get("reclaim_count_v1") or "1")))
                                    except Exception:
                                        _rc_n = 1
                                    _bk_min = max(_bk_min, min(15, 2 ** min(_rc_n, 4)))
                                if _bk_min > 0:
                                    _bk_until = datetime.now().astimezone() + timedelta(minutes=_bk_min)
                                    _cur_ra = _adapt_ts(meta.get("resume_after"))
                                    if _cur_ra is None or _cur_ra < _bk_until:
                                        upd["resume_after"] = _bk_until.strftime(RESUME_FMT)
                                        upd["reap_backoff_min"] = str(_bk_min)
                        except Exception:
                            pass
                    write_fm(p, meta, body, upd)
                    os.rename(p, dst)
                    _wait_display_refresh(root, dst)
                    if not _evidence_v1 or _matching_state:
                        _agent_state_idle(prev, "reaped")
                    if _mismatch_expired:
                        try:
                            append_log(dst, f"queue_board: 임대 만료 정리 — leased_by={meta.get('leased_by') or '?'} != claimed_by={prev or '?'} (lease_until {meta.get('lease_until') or '?'} 만료) -> 대기 복귀, 임대토큰 비움")
                        except Exception:
                            pass
                    try:
                        append_log(dst, ((f"queue_board: {prev or '?'} 일꾼이 {_mins}분 조용(죽은 것으로 판단) → 즉시 회수({nth}회)" if _dead is True else f"queue_board: {prev or '?'} 진행 기록 {_mins}분 없음 → 대기로 반납({nth}회)")
                                        if not _blocked else
                                        f"queue_board: 선행 일이 막힌 티켓(blocked_reason) — 대기로 돌려보냄, 반납 횟수는 올리지 않음")
                                        + (" · 다른 사람이 가져가도록 owner를 any로 풀었음" if nth >= 2 else ""))
                    except Exception:
                        pass
                    reaped.append(meta.get("id") or p.stem)
                    if not _blocked:
                        _qls_record_counter(meta.get("id") or p.stem, "system_reclaim" if _dead is True else "timeout_no_heartbeat")
                    _ev_reclaimed(prev, meta, p, nth, ttl_sec, _min_quiet, _dead)
                    if nth >= 2:
                        post_event({"source": "queue_board", "to": "pickle",
                                    "task": f"[{meta.get('id') or p.stem}] {nth}번째 대기 반납 — 담당 풀기",
                                    "status": "failed",
                                    "summary": f"{prev or '?'} 담당이 {int(ttl_sec // 60)}분 넘게 진행 기록을 남기지 않아 대기로 돌아왔습니다({nth}회). "
                                               f"규칙(#165): 같은 사람에게 다시 주지 않고 owner를 any로 풀었습니다."})
        except Exception:
            pass

    if reaped:
        _invalidate_caches()

    # 261213-1000: 대기 만료(기본 7일)도 같은 청소 주기에 함께 돈다.
    try:
        expire_old_waiting(root)
    except Exception:
        pass

    for p in pending_files(root):
        try:
            meta, body = parse(p)
            if (meta.get("status") or "").strip() == "보류":
                rc = int(meta.get("retry_count") or 0)
                if rc >= 3:
                    # 2026-12-22 보류 폐지: 보류/로 옮기지 않고 대기 제자리에서
                    # status 대기+ready=false+blocked_reason으로 격리한다.
                    dst = p
                    _hv = _hold.values("", decision_owner=meta.get("decision_owner") or "총괄팀",
                                       resume_after=meta.get("resume_after") or _hold.default_resume()) if _hold else {}
                    # 261225-STAGE3: 자동 격리에서 decision_owner="총괄팀"(독약 딱지)을 다시 붙이지 않는다 → escalated_to
                    _do_keep = str(meta.get("decision_owner") or "").strip().strip('"').strip("'")
                    write_fm(p, meta, body, {"status": "대기", "ready": "false", "escalated_at": now_iso(),
                                             "blocked_reason": str(meta.get("blocked_reason") or f"보류 재시도 {rc}회 초과 — 선행 일 확인 필요"),
                                             "decision_owner": _do_keep if _do_keep != "총괄팀" else "",
                                             "escalated_to": "총괄팀",
                                             "resume_after": _hv.get("resume_after") or "",
                                             "escalated_reason": f"보류 재시도 {rc}회 초과 — 대기 차단 격리(보류 폐지)"})
                    try:
                        append_log(dst, f"queue_board: 보류 재시도 {rc}회 초과 → 대기 차단(ready=false) 격리(보류 폐지)")
                    except Exception:
                        pass
                    reaped.append(meta.get("id") or p.stem)
                elif now - p.stat().st_mtime > ttl_sec:
                    write_fm(p, meta, body, {"status": "대기", "retry_count": str(rc + 1)})
                    reaped.append(meta.get("id") or p.stem)
        except Exception:
            pass
    if reaped:
        _trigger_ticket_wake_no_block()
    return reaped


def _idle_workers(root=None):
    # 노는 일꾼: worker_status가 idle/quiet이고 · 최근 1시간 안에 갱신됐고 · 진행중 티켓이 없는 일꾼 (261218-30 · #37673-4)
    out = []
    try:
        wdir = Path(os.path.expanduser("~/.hermes/worker_status"))
        now = time.time()
        for f in sorted(wdir.glob("*.json")):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if str(j.get("status") or "").strip().lower() not in ("idle", "quiet"):
                continue
            last = str(j.get("last_seen") or j.get("updated_at") or "")
            try:
                ts = datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp() if last else 0.0
            except Exception:
                ts = 0.0
            if not ts or (now - ts) > 3600:
                continue
            w = str(j.get("worker") or f.stem)
            if root is not None:
                try:
                    ad = Path(root) / "진행중" / w
                    if ad.exists() and any(ad.glob("*.md")):
                        continue
                except Exception:
                    pass
            out.append(w)
    except Exception:
        pass
    return out


def _adaptive_gate(root, source, now=None):
    """적응형 문 판정 (261214-33). 반환 dict의 open이 거짓이면 만들지 않는다.

    보는 값: 대기 건수, 평균 대기 시간(생성→가져감, 최근 하루 표본),
    최근 하루 완료 수(처리 속도), 최근 하루 생성 수.
    예상 대기(대기 ÷ 시간당 처리 속도)가 목표를 넘으면 문을 닫아 제안함으로
    보내고, 대기가 짧아지면 저절로 다시 열린다. 절대 상한과 한 시간 폭주는
    업무 판단이 아니라 사고 차단기라 kind를 따로 표시한다.
    """
    now = now or datetime.now().astimezone()
    day_ago = now - timedelta(hours=24)
    hour_ago = now - timedelta(hours=1)
    root = Path(root)
    wait_files = qdb_query.list_paths(root, "대기") if (root / "대기").is_dir() else []
    created_24h = done_24h = source_today = source_1h = 0
    wait_hours = []
    today = now.date().isoformat()
    scan = list(wait_files)
    for sub in ("보류",):
        d = root / sub
        if d.is_dir():
            scan += [f for f in d.glob("*.md") if ".bak" not in f.name]
    act = root / "진행중"
    if act.is_dir():
        scan += [f for f in act.rglob("*.md") if ".bak" not in f.name]
    done_dir = root / "완료"
    done_files = []
    if done_dir.is_dir():
        for f in done_dir.glob("*.md"):
            if ".bak" in f.name:
                continue
            try:
                if datetime.fromtimestamp(f.stat().st_mtime).astimezone() >= day_ago - timedelta(hours=24):
                    done_files.append(f)
            except OSError:
                pass
    for f in scan + done_files:
        try:
            meta, _ = parse(f)
        except Exception:
            continue
        created = _adapt_ts(meta.get("created"))
        if created and created >= day_ago:
            created_24h += 1
            if (meta.get("source") or "").strip() == source:
                if created.date().isoformat() == today:
                    source_today += 1
                if created >= hour_ago:
                    source_1h += 1
        claimed = _adapt_ts(meta.get("claimed_at"))
        if created and claimed and claimed >= day_ago and claimed >= created:
            wait_hours.append((claimed - created).total_seconds() / 3600)
        if f in done_files:
            completed = _adapt_ts(meta.get("completed_at"))
            if completed is None:
                try:
                    completed = datetime.fromtimestamp(f.stat().st_mtime).astimezone()
                except OSError:
                    completed = None
            if completed and completed >= day_ago:
                done_24h += 1
    wait = len(wait_files)
    per_hour = done_24h / 24.0
    expected = (wait / per_hour) if per_hour > 0 else (float("inf") if wait else 0.0)
    result = {
        "open": True, "kind": "열림", "wait": wait,
        "avg_wait_h": round(sum(wait_hours) / len(wait_hours), 2) if wait_hours else None,
        "done_24h": done_24h, "created_24h": created_24h,
        "expected_wait_h": None if expected == float("inf") else round(expected, 2),
        "target_wait_h": QUEUE_ADAPT_TARGET_WAIT_H,
        "source_today": source_today, "source_1h": source_1h,
        "throughput": round(done_24h / created_24h, 3) if created_24h else None,
        "reason": "",
    }
    _idle = _idle_workers(root)
    result["idle_workers"] = len(_idle)
    _flow_cap = _flow_wait_cap()
    if wait >= _flow_cap:
        result.update(open=False, kind="흐름상한",
                      reason=f"대기 {wait}건이 흐름상한 {_flow_cap}건 이상이라 새 발행은 제안함으로 보냅니다 (긴급·승인 건 제외)")
    elif wait >= QUEUE_ADAPT_ABS_WAIT:
        result.update(open=False, kind="사고차단기",
                      reason=f"대기 {wait}건이 절대 상한 {QUEUE_ADAPT_ABS_WAIT}건에 닿았습니다")
    elif source_today >= QUEUE_ADAPT_ABS_DAILY_PER_SOURCE:
        result.update(open=False, kind="사고차단기",
                      reason=f"출처 '{source}'가 오늘 {source_today}건을 만들어 절대 상한 {QUEUE_ADAPT_ABS_DAILY_PER_SOURCE}건에 닿았습니다")
    elif source_1h >= QUEUE_ADAPT_BURST_PER_HOUR and not (os.environ.get("QUEUE_BURST_IDLE_BYPASS_V1", "1") != "0" and _idle):
        result.update(open=False, kind="폭주차단기",
                      reason=f"출처 '{source}'가 한 시간에 {source_1h}건을 만들어 폭주 기준 {QUEUE_ADAPT_BURST_PER_HOUR}건에 닿았습니다 (유휴 일꾼 0명)")
    elif expected > QUEUE_ADAPT_TARGET_WAIT_H and not _idle:
        exp = "처리 기록이 없어 잴 수 없음" if expected == float("inf") else f"약 {expected:.1f}시간"
        result.update(open=False, kind="적응형문",
                      reason=f"예상 대기 {exp}이 목표 {QUEUE_ADAPT_TARGET_WAIT_H:g}시간을 넘습니다 (대기 {wait}건, 최근 하루 완료 {done_24h}건)")
    elif expected > QUEUE_ADAPT_TARGET_WAIT_H and _idle:
        # 261218-30 (#37673-4): 대기시간 숫자만으로 잠그지 않고, 노는 일꾼이 있으면 연다.
        exp = "처리 기록이 없어 잴 수 없음" if expected == float("inf") else f"약 {expected:.1f}시간"
        result.update(open=True, kind="열림(유휴 일꾼)",
                      reason=f"예상 대기 {exp}이 목표 {QUEUE_ADAPT_TARGET_WAIT_H:g}시간을 넘지만 유휴 일꾼 {len(_idle)}명({', '.join(_idle[:6])})이 있어 엽니다")
    return result


_GQ_BUSY_MEMO = {"at": 0.0, "key": "", "busy": set()}


_GRAIN_LINE_RE = re.compile(r"^(?P<base>.+?)(?:#L?|:(?=L?\d))L?(?P<s>\d+)(?:\s*[-~]\s*L?(?P<e>\d+))?$")
_GRAIN_SYM_RE = re.compile(r"^(?P<base>.+?)(?:::\s*|#)(?P<sym>[A-Za-z_가-힣][A-Za-z0-9_.\-가-힣]*)$")


def _lock_grain_patch_enabled():
    """261231-805: 함수·구간(patch) 단위 잠금 활성화 여부 (LOCK_GRAIN_PATCH_V1=0 이면 파일 전체 잠금)."""
    return os.environ.get("LOCK_GRAIN_PATCH_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _split_file_grain(spec):
    """파일+구간 표기를 (기본파일, 종류, 값)으로 나눈다. 종류: 'lines' | 'symbol' | 'whole'."""
    s = str(spec or "").strip()
    if not s:
        return s, "whole", None
    m = _GRAIN_LINE_RE.match(s)
    if m:
        s_i = int(m.group("s"))
        e_i = int(m.group("e") or s_i)
        if s_i > e_i:
            s_i, e_i = e_i, s_i
        return m.group("base").strip(), "lines", (s_i, e_i)
    m = _GRAIN_SYM_RE.match(s)
    if m:
        return m.group("base").strip(), "symbol", m.group("sym").strip().lower()
    return s, "whole", None


def _grain_overlaps(ga_kind, ga_val, gb_kind, gb_val):
    """같은 파일의 두 구간이 겹치는지 판정한다. 다른 줄 범위·다른 함수면 False."""
    if not _lock_grain_patch_enabled():
        return True
    if ga_kind == "whole" or gb_kind == "whole":
        return True
    if ga_kind == "lines" and gb_kind == "lines":
        return ga_val[0] <= gb_val[1] and gb_val[0] <= ga_val[1]
    if ga_kind == "symbol" and gb_kind == "symbol":
        return ga_val == gb_val
    return True


def _ticket_grain_files(meta, body=None):
    """티켓의 대상 파일에 머리말 구간(patch_range/lines/func/section)을 결합한다."""
    files = list(_ticket_files(meta) if body is None else _ticket_files(meta, body))
    if not files or not _lock_grain_patch_enabled() or not isinstance(meta, dict):
        return files
    suffix = ""
    for k in ("patch_range", "line_range", "lines"):
        v = str(meta.get(k) or "").strip()
        if v and re.match(r"^L?\d+(?:\s*[-~]\s*L?\d+)?$", v):
            suffix = ":" + v.replace("L", "").replace(" ", "")
            break
    if not suffix:
        for k in ("func", "function", "symbol", "section", "patch"):
            v = str(meta.get(k) or "").strip()
            if not v:
                continue
            if re.match(r"^L?\d+(?:\s*[-~]\s*L?\d+)?$", v):
                suffix = ":" + v.replace("L", "").replace(" ", "")
            else:
                suffix = "::" + v
            break
    if not suffix:
        return files
    out = []
    for f in files:
        _, gk, _ = _split_file_grain(f)
        out.append(f"{f}{suffix}" if gk == "whole" else f)
    return out


def _gq_busy_files(root):
    """지금 진행중 티켓이 잡고 있는 파일/구간 집합 (10초 캐시)."""
    now = time.time()
    key = str(root)
    if _GQ_BUSY_MEMO["key"] == key and (now - _GQ_BUSY_MEMO["at"]) < 10.0:
        return _GQ_BUSY_MEMO["busy"]
    busy = set()
    try:
        for active in (Path(root) / "진행중").rglob("*.md"):
            try:
                am, _ = parse(active)
            except Exception:
                continue
            if str(am.get("blocked_reason") or "").strip():
                continue
            if str(am.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
                continue
            if (time.time() - active.stat().st_mtime) > 3 * 3600:
                continue
            busy.update(_ticket_grain_files(am))
    except Exception:
        pass
    _GQ_BUSY_MEMO.update(at=now, key=key, busy=busy)
    return busy


def _norm_file(f):
    """파일 표기 정규화(261215-103): '~' 확장 + 구분자 통일. 경로형과 맨이름을 같은 것으로 비교하기 위한 basename 도 준다."""
    s = (f or "").strip().replace("\\", "/")
    if s.startswith("~/"):
        s = "/home/fred9303/" + s[2:]
    return s



def _is_music_mod(f):
    base, _, _ = _split_file_grain(f)
    s = (base or "").replace("\\", "/")
    return "music_src/" in s or s.endswith("manifest.json") or s.endswith("template.html")



def _same_file(a, b):
    """두 표기가 같은 파일을 가리키는가. 완전경로 일치 또는 basename 일치(경로형↔맨이름 혼용 대응, 261215-103)."""
    ba_raw, _, _ = _split_file_grain(a)
    bb_raw, _, _ = _split_file_grain(b)
    na, nb = _norm_file(ba_raw), _norm_file(bb_raw)
    if na == nb:
        return True
    if "/" in na and "/" in nb:
        return False  # 둘 다 완전경로인데 다르면 다른 파일
    ba = na.rsplit("/", 1)[-1]
    bb = nb.rsplit("/", 1)[-1]
    return bool(ba) and ba == bb



_LIVE_MUSIC = "dashboard/music.html"

def _clash_files(mine, busy):
    """261217-9908 + 261231-805: 같은 파일이라도 다른 함수·구간(patch)이면 허용, 같은 구간만 충돌로 본다."""
    hit = []
    for f in mine:
        base_f, gk_f, gv_f = _split_file_grain(f)
        nf = (base_f or "").replace("\\", "/")
        live = (nf == _LIVE_MUSIC or nf.endswith("/" + _LIVE_MUSIC))
        if live:
            if any(
                (_same_file(x, _LIVE_MUSIC) and _grain_overlaps(gk_f, gv_f, *_split_file_grain(x)[1:]))
                or _is_music_mod(x)
                for x in busy
            ):
                hit.append(f)
            continue
        if _is_music_mod(nf):
            if any(
                (_same_file(nf, x) and _grain_overlaps(gk_f, gv_f, *_split_file_grain(x)[1:]))
                or _same_file(_LIVE_MUSIC, x)
                for x in busy
            ):
                hit.append(f)
            continue
        for x in busy:
            base_x, gk_x, gv_x = _split_file_grain(x)
            if _same_file(nf, base_x) and _grain_overlaps(gk_f, gv_f, gk_x, gv_x):
                hit.append(f)
                break
    return hit


def lock_grain_selftest():
    """261231-805 자체 점검: 같은 파일 다른 구간 2건 동시 통과, 같은 구간 2건 순서 차단."""
    import tempfile
    assert _files_clash(["queue_board.py:1-40"], ["queue_board.py:41-80"]) is False
    assert _files_clash(["queue_board.py:1-50"], ["queue_board.py:40-80"]) is True
    assert _files_clash(["queue_board.py::claim"], ["queue_board.py::release"]) is False
    assert _files_clash(["queue_board.py::claim"], ["queue_board.py::claim"]) is True
    assert _files_clash(["queue_board.py"], ["queue_board.py:10-20"]) is True
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "진행중").mkdir(parents=True)
        (root / "진행중" / "t1.md").write_text("---\nid: t1\nfiles: queue_board.py:1-40\n---\n", encoding="utf-8")
        _GQ_BUSY_MEMO.update(at=0.0, key="", busy=set())
        orig_parse = globals().get("parse")
        orig_tf = globals().get("_ticket_files")
        orig_rbu = globals().get("resume_blocked_until")
        def _mock_parse(p):
            meta = {}
            for line in Path(p).read_text(encoding="utf-8").splitlines():
                if ":" in line and not line.startswith("---"):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            return meta, ""
        globals()["parse"] = _mock_parse
        globals()["_ticket_files"] = lambda m, b=None: [x.strip() for x in str((m or {}).get("files") or "").split(",") if x.strip()]
        if orig_rbu is None:
            globals()["resume_blocked_until"] = lambda _m: None
        try:
            gate = {"open": True, "kind": "정상", "expected_wait_h": 0.0, "idle_workers": 1}
            ok_diff, msg_diff = _status_based_approval({"id": "t2", "files": "queue_board.py:41-80"}, root, gate=gate)
            ok_same, msg_same = _status_based_approval({"id": "t3", "files": "queue_board.py:20-60"}, root, gate=gate)
            assert ok_diff is True, f"다른 구간 통과 실패: {msg_diff}"
            assert ok_same is False and "파일 잠금 중" in msg_same, f"같은 구간 차단 실패: {msg_same}"
        finally:
            if orig_parse is not None:
                globals()["parse"] = orig_parse
            elif "parse" in globals():
                del globals()["parse"]
            if orig_tf is not None:
                globals()["_ticket_files"] = orig_tf
            elif "_ticket_files" in globals():
                del globals()["_ticket_files"]
            if orig_rbu is None and "resume_blocked_until" in globals():
                del globals()["resume_blocked_until"]
            _GQ_BUSY_MEMO.update(at=0.0, key="", busy=set())
    return True



def _files_clash(mine, busy):
    return bool(_clash_files(mine, busy))

def file_gate_is_stale(v, root):
    """gate_reason 이 '파일 잠금 중: X' 인데 지금 X 를 잡은 진행중 티켓이 없으면 True.

    261219-111: 잠금이 풀린 뒤에도 gate_reason 이 남아 티켓이 영영 안 열리던 교착을 막는다.
    파일 이름을 못 읽거나 판정에 실패하면 False(안전하게 막는다).
    """
    s = str(v or "").strip()
    if not s.startswith("파일 잠금 중"):
        return False
    tail = s.split(":", 1)[-1] if ":" in s else ""
    names = [x.strip() for x in tail.replace("·", ",").split(",") if x.strip()]
    if not names:
        return False
    try:
        busy = _gq_busy_files(root)
        if not busy:
            return True
        return not _files_clash(names, busy)
    except Exception:
        return False


def conflict_block_is_stale(v, root):
    """blocked_reason 이 '동일 파일 충돌: X — <tid> 진행중' 인데 지금 X 를 잡은 진행중 티켓이 없으면 True.

    261219-127: 충돌 상대가 완료된 뒤에도 blocked_reason 이 남아 티켓이 안 열리던 교착을 막는다.
    파일 이름을 못 읽거나 판정 실패면 False(막음).
    """
    s = str(v or "").strip()
    if not s.startswith("동일 파일 충돌"):
        return False
    body = s.split(":", 1)[-1] if ":" in s else ""
    names_part = body.split("—")[0].split("--")[0]
    names = [x.strip() for x in names_part.replace("·", ",").split(",") if x.strip()]
    if not names:
        return False
    try:
        busy = _gq_busy_files(root)
        if not busy:
            return True
        return not _files_clash(names, busy)
    except Exception:
        return False


def _flow_cap_relax_on():
    """FLOW_CAP_RELAX_V1=0 이면 흐름상한 완화(45→120)·P0/P1 면제를 즉시 끈다."""
    return os.environ.get("FLOW_CAP_RELAX_V1", "1").strip() != "0"


def _flow_wait_cap():
    """흐름상한 기준값: FLOW_CAP_RELAX_V1(기본 켜짐) 120건, =0 이면 옛 45건.

    QUEUE_FLOW_WAIT_CAP 환경값이 있으면 그 값을 우선한다(기존 동작 보존).
    """
    env_v = os.environ.get("QUEUE_FLOW_WAIT_CAP")
    if env_v not in (None, ""):
        try:
            return int(env_v)
        except ValueError:
            pass
    return 120 if _flow_cap_relax_on() else 45


def _flow_cap_exempt(meta):
    """P0/P1 티켓은 흐름상한 승인 대기에서 면제한다(FLOW_CAP_RELAX_V1=0 이면 면제 없음)."""
    if not _flow_cap_relax_on():
        return False
    raw = str((meta or {}).get("priority") or "").strip().strip('"').strip("'").lower()
    if raw in ("0", "p0", "1", "p1", "urgent", "critical", "highest", "high", "상", "긴급", "최우선"):
        return True
    try:
        return int(float(raw)) <= 1
    except Exception:
        return False


def _status_based_approval(meta, root, who=None, gate=None):
    """상태 기반 승인 판정 (2026-12-16 병목 개선, 실측 기준).

    다섯 조건을 모두 만족하면 즉시 승인, 아니면 사유 반환.
      1) 준비 완료(ready=false 아님, 게이트/보류/차단 없음)
      2) 파일 잠금 없음(진행중 티켓이 같은 파일을 쥐고 있지 않음)
      3) 담당 가능(owner가 특정 사람이면 그 사람이 유휴/공용)
      4) 결정 대기 아님(decision_owner/hq_hold/waiting_for/재개 시각)
      5) 부하 정상(적응형 문이 열려 있고 예상 대기가 목표 이하)
    반환: (approved: bool, reason: str)
    """
    if gate is None:
        try:
            gate = _adaptive_gate(root, "approval")
        except Exception:
            gate = {"open": True, "kind": "확인 불가"}

    # 5. 부하 정상 — 숫자가 아니라 큐 전체의 소화율로 본다.
    # FLOW_CAP_RELAX_V1: 흐름상한(kind=흐름상한)으로 닫힌 경우만 P0/P1 승인 대기를 면제한다(=0 이면 면제 없음).
    _flow_exempt = bool(gate.get("kind") == "흐름상한" and _flow_cap_exempt(meta))
    if not gate.get("open") and not _flow_exempt:
        return False, f"부하 비정상(적응형 문 닫힘: {gate.get('reason', '사유 미기록')})"
    try:
        if (not _flow_exempt) and (float(gate.get("expected_wait_h") or 0) > float(QUEUE_ADAPT_TARGET_WAIT_H)
                and not gate.get("idle_workers")):
            return False, (f"부하 비정상(예상 대기 {float(gate.get('expected_wait_h') or 0):.1f}h > "
                           f"목표 {float(QUEUE_ADAPT_TARGET_WAIT_H):.0f}h)")
    except (TypeError, ValueError):
        pass

    # 1. 준비 완료 — ready=false/0/no/n만 막고, 표시가 없는 옛 티켓은 준비된 것으로 본다.
    # 2026-12-26 APPROVE_READY_LOOP_V1: ready=false 자체를 거절 사유로 쓰면
    # "승인돼야 ready=true가 서는데 승인은 ready=false라서 거절"하는 순환 자물쇠가 된다.
    # 플래그 켜짐(기본)이면 ready=false만으로 거절하지 않고 아래의 진짜 차단 사유
    # (not_ready_reason·게이트·보류·결정대기·재개시각·파일잠금·담당·부하)로 판정한다.
    # 단 not_ready_reason 이 있는 티켓은 보고서만·가짜 완료 반송 티켓이므로 반드시 거절한다.
    # APPROVE_READY_LOOP_V1=0 이면 옛 동작(ready=false 즉시 거절)으로 되돌린다.
    ready = str(meta.get("ready") or "").strip().lower()
    _approve_ready_loop = os.environ.get("APPROVE_READY_LOOP_V1", "1").strip() != "0"
    if not _approve_ready_loop and ready in ("false", "0", "no", "n"):
        return False, "준비 미달 (ready=false)"
    if _approve_ready_loop:
        _nrr = str(meta.get("not_ready_reason") or "").strip().strip('"').strip("'").strip()
        if _nrr and not _nrr.startswith("사유 미기록"):
            return False, f"준비 미달 사유(not_ready_reason): {_nrr[:160]}"
    for key, label in (("gate_reason", "게이트 미해제"), ("blocked_reason", "파일 잠금/차단"),
                      ("hold_reason", "보류"), ("hq_hold", "보류(hq_hold)")):
        v = str(meta.get(key) or "").strip()
        _v_clean = v.strip('"').strip("'").strip()
        if not _v_clean or _v_clean.startswith("사유 미기록"):
            continue
        # 261218-? 교착 수리: 만들 때 적힌 '부하 비정상' gate_reason 은 그 시점 부하의
        # 스냅샷이다. 부하는 위 gate 로 지금 다시 재므로, 옛 스냅샷 때문에 영영
        # 승인·선점이 막히는 자물쇠가 된다(18건). 부하 사유는 무시하고 지금 gate 로 판정한다.
        if key == "gate_reason" and v.startswith("부하 비정상"):
            continue
        # 261230 SLOT1_UNLOCKFIX: '담당 불가: ...' gate_reason 은 만들 때의 스냅샷 — 담당 가능 여부는
        # 아래 3단계(_worker_available)에서 지금 다시 잰다. 롤백: DEP_STALE_OWNER_V1=0 → 다시 차단 사유로 본다.
        if (key == "gate_reason" and v.startswith("담당 불가")
                and os.environ.get("DEP_STALE_OWNER_V1", "1").strip() != "0"):
            continue
        # 261219-111: '파일 잠금 중: X' 가 지금은 거짓이면 무시하고 지금 gate 로 판정한다.
        if key == "gate_reason" and (str(v).strip().lower().startswith("approved") or file_gate_is_stale(v, root)):
            continue
        # 261219-127: '동일 파일 충돌: X — …' 가 지금은 거짓이면(아무도 X 안 잡음) 무시한다.
        if key == "blocked_reason" and conflict_block_is_stale(v, root):
            continue
        return False, f"{label}: {v[:160]}"

    # 4. 결정 대기 아님 — 결정권자가 지정됐거나 선행/재개 대기가 남아 있으면 풀지 않는다.
    if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return False, "사람 답 대기(wait_human)"
    _st = str(meta.get("status") or "").strip()
    if _st in ("보류", "취소"):
        return False, f"보류 표시(status: {_st})"
    if str(meta.get("decision_owner") or "").strip():
        return False, f"결정 대기(decision_owner: {meta.get('decision_owner')})"
    if str(meta.get("blocked_by") or "").strip():
        return False, f"차단됨(blocked_by): {meta.get('blocked_by')}"
    waiting_for = str(meta.get("waiting_for") or "").strip()
    if waiting_for and not _dependency_done(waiting_for, root):
        return False, f"선행 티켓 대기: {waiting_for}"
    until = resume_blocked_until(meta)
    if until is not None:
        return False, f"재시작 시각 전({until.strftime(RESUME_FMT)})"

    # 2. 파일 잠금 없음 — 표기 차이(경로/맨이름)와 함수·구간(patch) 단위 잠금을 함께 판정한다.
    my_files = _ticket_grain_files(meta)
    if my_files:
        # 261228 CODEPACK5YR1_BUSY_CACHE_V1: 승인 판정마다 진행중 전체를 다시 파싱하지 않고
        # file_gate_is_stale와 같은 _gq_busy_files 10초 캐시를 재사용한다(같은 판정 규칙).
        # 롤백: CODEPACK5YR1_BUSY_CACHE_V1=0 -> 아래 옛 전수 스캔 그대로.
        if os.environ.get("CODEPACK5YR1_BUSY_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            busy = _gq_busy_files(root)
            if busy and _files_clash(my_files, busy):
                return False, f"파일 잠금 중: {', '.join(my_files[:3])}"
            my_files = []  # 아래 옛 스캔 건너뜀 표시
    if my_files:
        busy = set()
        for active in (root / "진행중").rglob("*.md"):
            try:
                am, _ = parse(active)
            except Exception:
                continue
            if str(am.get("blocked_reason") or "").strip():
                continue
            if str(am.get("wait_human") or "").strip() in ("1", "true", "yes"):
                continue
            if (time.time() - active.stat().st_mtime) > 3 * 3600:
                continue  # 3시간 넘게 손 안 댄 잠금은 스테일로 보고 푼다
            busy.update(_ticket_grain_files(am))
        if busy and _files_clash(my_files, busy):
            return False, f"파일 잠금 중: {', '.join(my_files[:3])}"

    # 3. 담당 가능 — 특정 담당이면 그 사람이 유휴/공용인 경우만.
    owner = str(meta.get("owner") or "any").strip()
    if owner and owner.lower() != "any":
        ok, why = _worker_available(owner)
        if not ok:
            return False, f"담당 불가: {why}"

    return True, "승인"


def _periodic_lock_resume_release(root, max_age_hours=24, do_release=False, do_wake=False):
    """주기적 잠금/재개시각 해제 및 일꾼 깨우기 (2026-12-16 병목 개선).

    - resume_after가 지난 대기 티켓: 해제 실행(또는 대상 기록)
    - 3시간 넘게 진행 없는 진행중 티켓: 담당이 작업 중이 아니거나 긴 일이면 대기로 반납(잠금 해제)
    - idle/quiet 일꾼: 다음 티켓을 찾아 이벤트로 깨움(--wake-idle)
    반환: released/woken/idle_workers 목록과 시각.
    """
    now = time.time()
    released = []
    woken = []
    idle_workers = []

    # 1. resume_after가 지난 대기 티켓 해제
    for p in pending_files(root):
        meta, _ = parse(p)
        until = parse_resume(meta.get("resume_after"))
        if until and until.timestamp() < now:
            if do_release:
                try:
                    write_fm(p, meta, "", {"resume_after": ""})
                    append_log(p, f"queue_board: 재시작 시각({until.strftime(RESUME_FMT)}) 지남 — 잠금/재개시각 해제")
                    post_event({"source": "queue_board", "to": meta.get("owner") or "any",
                                "task": f"[{meta.get('id') or p.stem}] 재시작 시각 지남 — 대기 해제",
                                "status": "released",
                                "summary": "resume_after가 지나 다시 시작할 수 있게 잠금/재개시각을 해제했습니다."})
                except Exception as exc:
                    released.append(f"{meta.get('id') or p.stem}: 해제 실패({exc})")
                    continue
            released.append(f"{meta.get('id') or p.stem}: resume_after 자동 해제({until.strftime(RESUME_FMT)})")

    # 2. 3시간 넘게 진행 없는 진행중 티켓 — 담당이 작업 중이 아니면 대기로 반납(잠금 해제)
    for p in active_files(root):
        if (now - p.stat().st_mtime) <= 3 * 3600:
            continue
        meta, _ = parse(p)
        tid = meta.get("id") or p.stem
        owner = meta.get("claimed_by") or p.parent.name
        ws = _worker_status(owner)
        st = str((ws or {}).get("status") or "").lower()
        last = (ws or {}).get("last_seen") or (ws or {}).get("updated_at") or ""
        try:
            last_ts = datetime.fromisoformat(str(last).replace("Z", "+00:00")).timestamp() if last else 0
        except Exception:
            last_ts = 0
        owner_busy = st == "working" and last_ts and (now - last_ts) < 15 * 60
        long_task = is_long_task(meta)
        if do_release and not owner_busy and not long_task:
            prev = meta.get("claimed_by", "")
            nth = int(meta.get("return_count") or 0) + 1
            dst = _prework_dst(root, meta, p.name)         # 261217-9910
            upd = {"status": "대기", "claimed_by": "", "reaped_from": prev,
                   "reclaim_asked_at": "", "lease_until": "",
                   "return_count": str(nth), "returned_at": now_iso(),
                   "blocked_reason": "3시간 무진행 — 주기적 잠금 해제(261216-196)"}
            if nth >= 2:
                upd["owner"] = "any"
            try:
                write_fm(p, meta, "", upd)
                os.rename(p, dst)
                _wait_display_refresh(root, dst)
                append_log(dst, f"queue_board: {prev or '?'} 3시간 무진행 → 주기적 잠금 해제로 대기 반납({nth}회)")
                post_event({"source": "queue_board", "to": "pickle",
                            "task": f"[{tid}] 3시간 무진행 — 잠금 해제/대기 반납",
                            "status": "released",
                            "summary": f"{prev or '?'} 담당이 3시간 넘게 진행을 남기지 않아 잠금을 풀고 대기로 되돌렸습니다({nth}회)."})
                released.append(f"{tid}: 3시간 무진행 — {prev or '?'} 잠금 해제/대기 반납({nth}회)")
                _invalidate_caches()
            except Exception as exc:
                released.append(f"{tid}: 해제 실패({exc})")
        else:
            released.append(f"{tid}: 3시간 무진행이지만 담당 작업 중/긴 일 — 유지")

    # 3. idle/quiet 일꾼 깨우기 (마지막 활동 5분 넘게 지난 경우)
    status_dir = Path(os.path.expanduser("~/.hermes/worker_status"))
    if status_dir.exists():
        for ws in status_dir.glob("*.json"):
            try:
                wd = json.load(open(ws, encoding="utf-8"))
            except Exception:
                continue
            w = ws.stem
            st = str(wd.get("status") or "").lower()
            if st not in ("idle", "quiet"):
                continue
            last = str(wd.get("last_seen") or wd.get("updated_at") or "")
            try:
                last_ts = datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp()
            except Exception:
                last_ts = 0
            if last_ts and (now - last_ts) < 5 * 60:
                continue
            idle_workers.append(w)
            if not do_wake:
                continue
            p, meta = pick_next(root, w)
            if not p:
                continue
            mmeta, _ = parse(p)
            post_event({"source": "queue_board", "to": w,
                        "task": f"[{mmeta.get('id') or p.stem}] 새 티켓 제안 — {mmeta.get('title') or p.name}",
                        "status": "wake",
                        "summary": f"놀고 있는 {w} 님에게 다음 티켓을 제안합니다: [{mmeta.get('id') or p.stem}] "
                                   f"{mmeta.get('title') or p.name} (대기/에 있음)"})
            woken.append(f"{w} → {mmeta.get('id') or p.stem}")

    if do_release:
        try:
            _dl = relink_children_from_duplicate(root)
            for _item in _dl.get("relinked") or []:
                released.append(f"dup_relink:{_item}")
        except Exception:
            pass

    return {"released": released, "woken": woken, "idle_workers": idle_workers,
            "timestamp": now_iso()}



def _reclaim_ask_dedupe_allow(ticket_key, now_ts=None, grace_sec=None, state_path=None):
    """Allow at most 1 reclaim confirmation alert per ticket within grace_sec."""
    import json as _dj, time as _dt
    now_ts = _dt.time() if now_ts is None else float(now_ts)
    grace_sec = _ASK_GRACE if grace_sec is None else float(grace_sec)
    sp = state_path or os.path.expanduser("~/.hermes/state/reclaim_ask_dedupe.json")
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    data = {}
    try:
        if os.path.exists(sp):
            data = _dj.load(open(sp, encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except Exception:
        data = {}
    last = float(data.get(str(ticket_key), 0) or 0)
    if now_ts - last < grace_sec:
        return False
    data = {k: v for k, v in data.items() if now_ts - float(v or 0) < 86400}
    data[str(ticket_key)] = now_ts
    tmp = sp + ".tmp"
    _atomic_write_text(tmp, _dj.dumps(data, ensure_ascii=False))
    os.replace(tmp, sp)
    return True


# ---------- 261217-SL06: 중복정리 대표 기록·죽은 선행 자동 재연결·분류 숫자 자동 갱신 ----------
_SL06_TID_RE = re.compile(r"(2612\d{2}-[A-Za-z0-9-]+?)(?:_|\.md|$)")


def _sl06_fname_id(name):
    m = _SL06_TID_RE.search(str(name))
    return m.group(1) if m else ""


def _sl06_set_fm(txt, key, val_str):
    m = re.match(r"^(---\n)(.*?)(\n---)", txt or "", re.S)
    if not m:
        return f"---\n{key}: {val_str}\n---\n" + (txt or "")
    head, fm, tail = m.group(1), m.group(2), m.group(3)
    rest = txt[m.end():]
    if re.search(rf"(?m)^{re.escape(key)}:", fm):
        fm = re.sub(rf"(?m)^{re.escape(key)}:.*$", f"{key}: {val_str}", fm, count=1)
    else:
        fm = fm.rstrip() + f"\n{key}: {val_str}"
    return head + fm + tail + rest


def _sl06_extract_rep(txt, self_id=""):
    """보류_중복정리 파일에서 대표 티켓 번호를 추출한다. 없으면 빈 문자열."""
    if not txt:
        return ""
    for key in ("representative_ticket", "대표_티켓", "merged_into", "duplicate_of"):
        m = re.search(rf'(?m)^{key}:\s*"?([^"\n]+)"?\s*$', txt)
        if m:
            v = m.group(1).strip()
            if v and v not in ("없음", "none", "None", "-") and v != self_id:
                tm = _SL06_TID_RE.search(v)
                return tm.group(1) if tm else v
    m = re.search(r"대표\s*티켓[:\s]*(2612\d{2}-[A-Za-z0-9-]+)", txt)
    if m and m.group(1) != self_id:
        return m.group(1)
    return ""


def isolate_duplicate_ticket(src_path, dup_dir, rep_id="", reason="", root=None):
    """중복 티켓을 보류_중복정리/로 옮길 때 대표 티켓 번호를 반드시 남기고 자식 depends_on을 교체한다."""
    import shutil as _sh
    src = Path(src_path)
    dup = Path(dup_dir)
    dup.mkdir(parents=True, exist_ok=True)
    dst = dup / src.name
    if dst.exists():
        return {"moved": False, "dst": str(dst), "relinked": []}
    txt = src.read_text(encoding="utf-8", errors="replace")
    src_id = _sl06_fname_id(src.name)
    m_id = re.search(r'(?m)^id:\s*"?([^"\n]+)"?\s*$', txt)
    if m_id and m_id.group(1).strip():
        src_id = m_id.group(1).strip()
    rep_clean = (rep_id or "").strip() or "없음"
    txt = _sl06_set_fm(txt, "status", '"보류_중복정리"')
    txt = _sl06_set_fm(txt, "ready", "false")
    txt = _sl06_set_fm(txt, "representative_ticket", f'"{rep_clean}"')
    note = f"\n- {datetime.now().strftime('%Y-%m-%d %H:%M')} 중복정리 이동: 대표 티켓={rep_clean}"
    if reason:
        note += f" ({reason})"
    txt = txt.rstrip() + note + "\n"
    _atomic_write_text(dst, txt)
    src.unlink()
    relinked = []
    if root is not None and src_id and rep_clean not in ("", "없음") and rep_clean != src_id:
        res = relink_children_from_duplicate(root, target_dup_id=src_id, override_rep=rep_clean)
        relinked = res.get("relinked") or []
    return {"moved": True, "dst": str(dst), "dup_id": src_id, "rep_id": rep_clean, "relinked": relinked}


def relink_children_from_duplicate(root, target_dup_id=None, override_rep=None):
    """보류_중복정리 티켓을 depends_on으로 기다리는 자식이 있으면 대표 티켓으로 교체한다.
    대표가 없으면 연결을 임의로 끊거나 ready를 켜지 않고 경고 목록(no_rep)만 반환한다."""
    q = Path(root)
    dup_dir = q / "보류_중복정리"
    if not dup_dir.exists():
        return {"relinked": [], "no_rep": []}

    # 살아 있는 티켓 ID 집합(파일명 기준, 완료/는 내용 읽지 않아 빠름)
    live_ids = set()
    for sub, rec in (("대기", False), ("진행중", True), ("보류", False), ("완료", True)):
        d = q / sub
        if not d.exists():
            continue
        it = d.rglob("*.md") if rec else d.glob("*.md")
        for p in it:
            tid = _sl06_fname_id(p.name)
            if tid:
                live_ids.add(tid)

    # 죽은(보류_중복정리에만 있는) 티켓 -> 대표 티켓 매핑
    dead_rep = {}
    if target_dup_id:
        if target_dup_id not in live_ids:
            dead_rep[target_dup_id] = (override_rep or "").strip()
    else:
        for p in dup_dir.glob("*.md"):
            tid = _sl06_fname_id(p.name)
            if not tid or tid in live_ids:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            rep = _sl06_extract_rep(txt, self_id=tid)
            if rep and rep not in live_ids:
                rep = ""
            dead_rep[tid] = rep

    if not dead_rep:
        return {"relinked": [], "no_rep": []}

    relinked, no_rep = [], []
    scan_files = []
    for sub, rec in (("대기", False), ("보류", False), ("제안함", True)):
        d = q / sub
        if d.exists():
            scan_files.extend(sorted(d.rglob("*.md") if rec else d.glob("*.md")))

    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    for p in scan_files:
        txt = p.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'(?m)^depends_on:\s*"?([^"\n]*)"?\s*$', txt)
        if not m:
            continue
        raw = m.group(1).strip()
        if not raw:
            continue
        deps = [x.strip() for x in re.split(r"[,]+", raw) if x.strip()]
        changed = False
        new_deps = []
        notes = []
        for d_id in deps:
            if d_id in dead_rep:
                rep = dead_rep[d_id]
                if rep and rep in live_ids:
                    if rep not in new_deps:
                        new_deps.append(rep)
                    changed = True
                    notes.append(f"{d_id}->{rep}")
                else:
                    new_deps.append(d_id)
                    no_rep.append(f"{p.name}:{d_id}")
            else:
                if d_id not in new_deps:
                    new_deps.append(d_id)
        if changed:
            new_val = ",".join(new_deps)
            new_txt = _sl06_set_fm(txt, "depends_on", f'"{new_val}"')
            new_txt = new_txt.rstrip() + f"\n- {ts} (SL06 재발방지): 중복정리 선행 자동 교체 ({', '.join(notes)})\n"
            _atomic_write_text(p, new_txt)
            relinked.append(f"{p.name}({','.join(notes)})")

    return {"relinked": relinked, "no_rep": no_rep}


def refresh_app_project_counts(root=None, app_root=None):
    """공유/앱별_프로젝트/*/00_분류.md 와 00_입구.md 숫자를 큐 실측으로 자동 갱신한다."""
    q = Path(root or "/home/fred9303/.hermes/local_queue/백로그_큐")
    ar = Path(app_root or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/앱별_프로젝트")
    if not ar.exists():
        return {"updated": []}

    proj_to_app = {
        "공부방": "공부방", "공부": "공부방",
        "교번앱": "교번앱", "교번": "교번앱",
        "뉴스": "뉴스",
        "생활앱": "생활앱", "생활": "생활앱",
        "앱테크": "앱테크",
        "업무앱": "업무앱", "업무": "업무앱",
        "음악앱": "음악앱", "뮤직": "음악앱",
        "투자": "투자앱", "투자앱": "투자앱",
        "협업관제_큐구조": "협업관제", "협업관제·큐구조": "협업관제",
        "협업관제": "협업관제", "모듈화": "협업관제",
        "조사지도활용": "협업관제", "선작업": "협업관제",
        "백업_보안": "협업관제", "서비스연동": "협업관제",
        "앱공통_디자인": "협업관제", "작업속도": "협업관제",
    }

    buckets = {d.name: {"대기": [], "진행중": [], "보류": []}
               for d in ar.iterdir() if d.is_dir() and (d / "00_분류.md").exists()}

    def _classify(p, txt):
        m = re.search(r'(?m)^project:\s*"?([^"\n]+)"?\s*$', txt)
        if m:
            pr = m.group(1).strip()
            if pr in proj_to_app and proj_to_app[pr] in buckets:
                return proj_to_app[pr]
        nm = p.name
        for kw, app in (("공부", "공부방"), ("교번", "교번앱"), ("뉴스", "뉴스"),
                        ("생활앱", "생활앱"), ("앱테크", "앱테크"), ("업무", "업무앱"),
                        ("뮤직", "음악앱"), ("음악", "음악앱"), ("투자", "투자앱")):
            if kw in nm and app in buckets:
                return app
        return "협업관제" if "협업관제" in buckets else None

    for zone, it in (
        ("대기", qdb_query.list_paths(q, "대기") if (q / "대기").exists() else []),
        ("진행중", sorted((q / "진행중").rglob("*.md")) if (q / "진행중").exists() else []),
        ("보류", sorted((q / "보류").rglob("*.md")) if (q / "보류").exists() else []),
    ):
        for p in it:
            if ".bak" in p.name:
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            app = _classify(p, txt)
            if app and app in buckets:
                buckets[app][zone].append(p.name)

    updated = []
    totals = {}
    for app, data in sorted(buckets.items()):
        w, d, h = len(data["대기"]), len(data["진행중"]), len(data["보류"])
        tot = w + d + h
        totals[app] = tot
        fp = ar / app / "00_분류.md"
        orig = fp.read_text(encoding="utf-8", errors="replace")
        new_line = f"- 큐 티켓: {tot}건 (대기 {w} · 진행중 {d} · 보류 {h})"
        if re.search(r"(?m)^- 큐 티켓:.*$", orig):
            nxt = re.sub(r"(?m)^- 큐 티켓:.*$", new_line, orig, count=1)
        elif re.search(r"(?m)^- 관련 프로젝트:.*$", orig):
            nxt = re.sub(r"(?m)^(- 관련 프로젝트:.*)$", r"\1\n" + new_line, orig, count=1)
        else:
            nxt = orig

        # 표준 '## 티켓 목록' 섹션만 자동 갱신(생활앱처럼 커스텀 제목은 보존)
        if re.search(r"(?m)^## 티켓 목록\s*$", nxt):
            lines = ["## 티켓 목록"]
            for fn in data["진행중"]:
                lines.append(f"- [진행중] {fn}")
            for fn in data["대기"]:
                lines.append(f"- [대기] {fn}")
            for fn in data["보류"]:
                lines.append(f"- [보류] {fn}")
            block = "\n".join(lines) + "\n"
            nxt = re.sub(r"(?ms)^## 티켓 목록\s*\n.*", block, nxt, count=1)

        if nxt != orig:
            _atomic_write_text(fp, nxt)
            updated.append(f"{app}:{tot}")

    # 00_입구.md 의 티켓 숫자도 함께 동기화
    entry = ar / "00_입구.md"
    if entry.exists():
        e_orig = entry.read_text(encoding="utf-8", errors="replace")
        e_nxt = e_orig
        for app, tot in totals.items():
            e_nxt = re.sub(
                rf"(?m)^(- {re.escape(app)}/00_분류\.md\s+—.*?·\s*티켓\s*)\d+건",
                rf"\g<1>{tot}건",
                e_nxt,
            )
        if e_nxt != e_orig:
            _atomic_write_text(entry, e_nxt)
            updated.append("00_입구.md")

    return {"updated": updated, "totals": totals}


# --- 261224 배정게이트-1 (제안 846 승인): 선행 산출물(대상 파일)이 아직 없을 때만 배정을 미룬다 ---
# 규칙: target_file 이 있고 그 파일이 실재하지 않으면 배정 보류(사유 반환).
#   예외 1) 새 파일을 만드는 티켓(creates_file/new_file = true/1/yes) → 미루지 않는다.
#   예외 2) 파일이 생기면 다음 스캔에서 저절로 통과(자동 해제 — 티켓을 고치지 않는다).
#   target_file 이 비어 있으면 이 검사는 아무것도 하지 않는다(과한 가드 금지).
_ART_BASES = (
    os.path.expanduser("~/.hermes"),
    os.path.expanduser("~/.hermes/scripts"),
    os.path.expanduser("~/.hermes/services/runtime/dashboard"),
)

def _art_head(txt):
    t = txt or ""
    m = re.match(r"(?s)^---\n(.*?)\n---", t)
    return m.group(1) if m else t[:3000]

def _art_exists(tf):
    """경로 하나가 실재하는지 — 절대/상대 경로 후보 + 대시보드·스크립트에서 파일명 탐색(깊이 2)."""
    tf = str(tf or "").strip().strip('"\'').strip('`')
    if not tf:
        return True
    cands = [tf] if os.path.isabs(tf) else [os.path.join(b, tf) for b in _ART_BASES]
    for c in cands:
        try:
            if os.path.exists(os.path.expanduser(c)):
                return True
        except OSError:
            continue
    base = os.path.basename(tf.rstrip("/"))
    if not base or "/" in tf.rstrip("/"):
        return False
    roots = (os.path.expanduser("~/.hermes/services/runtime/dashboard"),
             os.path.expanduser("~/.hermes/scripts"))
    for r in roots:
        try:
            for dp, dn, fn in os.walk(r):
                dn[:] = [x for x in dn if x not in (".git", "__pycache__", "node_modules", "backups", "_archive", "legacy_unused")]
                if dp.count(os.sep) - r.count(os.sep) > 2:
                    dn[:] = []
                    continue
                if base in fn:
                    return True
        except OSError:
            continue
    return False

def target_artifact_missing(txt):
    """target_file 미실재 → 미룸 사유 문자열. 배정 가능하면 "".
    target_file 이 쉼표 목록이면 하나라도 실재하면 통과. 파일명만 적힌 경우 이름으로 찾는다."""
    head = _art_head(txt)
    mt = re.search(r'(?m)^target_file:[ \t]*"?([^"\n]*)"?[ \t]*$', head)
    if not mt:
        return ""
    raw = mt.group(1).strip().strip('"\'')
    if not raw or raw.lower() in ("none", "null", "-", "auto", "미정", "없음"):
        return ""
    mc = re.search(r'(?m)^(creates_file|new_file):[ \t]*"?(true|1|yes|y)"?[ \t]*$', head, re.I)
    if mc:
        return ""
    toks = [x.strip().strip('"\'').strip('`') for x in raw.split(",") if x.strip()]
    toks = [x for x in toks if x and x.lower() not in ("none", "null", "-", "auto", "미정", "없음")]
    if not toks:
        return ""
    for tk in toks:
        if _art_exists(tk):
            return ""
    return "대상 파일 미생성 " + os.path.basename(toks[0].rstrip("/"))[:60]
