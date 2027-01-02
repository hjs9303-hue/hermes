#!/usr/bin/env python3
"""worker_verdict.py — 일꾼 상태 판정 (261217-119, 지우님 지시 2026-12-17 12:46).

상태 파일 글자만 믿지 않고, 마지막 활동 · 지우님 지시(휴먼처리·복귀) · 충전 시간 ·
들고 있는 티켓을 조건으로 판정한다. 감독관·협업관제가 같은 판정을 쓴다.

판정 순서 (위에서 먼저 맞는 것)
  0) 마지막 활동이 30분 안 → 티켓을 들고 있으면 working, 없으면 idle(빈손, 배정 후보).
     지우님 휴먼 지시가 있어도 최근 활동이 우선한다.
  1) 지우님 휴먼 지시가 있고 충전 시간이 아직 안 지났으면 human.
     충전 시간이 지났으면 human 이 아니라 idle(빈손)로 자동 전환.
  2) 티켓을 들고 있는데 마지막 활동이 30분을 넘으면 suspect_no_record (회수 후보).
  3) 티켓이 없고 마지막 활동이 30분을 넘고 충전 시간이 안 지났으면 resting(쉬는 중).
  4) 티켓이 없고 마지막 활동이 1시간을 넘고 충전 시간도 지났으면 suspect_quiet
     (조용함 의심 — 연결 문제인지 확인 대상).

지시 입력: ~/.hermes/state/worker_directives.json
  {"<who>": {"kind": "human"|"return", "at": "...", "reset_at": "YYYY-MM-DD HH:MM"|null, "note": ""}}
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
STATUS_DIR = HERMES / "worker_status"
STATE_DIR = HERMES / "state"
DIRECTIVES = STATE_DIR / "worker_directives.json"
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS_PATH = Path("/home/fred9303/.hermes/state/events.jsonl")


def _ssot_events_path():
    """events 정본 경로(system_ssot.json events_file, 없으면 NAS 기본)."""
    try:
        import json as _j
        _cand = HERMES / "config/system_ssot.json"
        if not _cand.exists():
            _cand = Path("/home/fred9303/.hermes/config/system_ssot.json")
        _p = _j.loads(_cand.read_text(encoding="utf-8")).get("events_file")
        if _p and Path(_p).exists():
            return Path(_p)
    except Exception:
        pass
    return Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")


def _resolve_events_path():
    """261224 AI협업 점검: 10:50 로컬 경로 전환 뒤 state/events.jsonl 이 0바이트라
    '알림 기록' 활동 근거가 사라졌다. 로컬에 내용이 있으면 로컬, 없으면 SSOT(NAS)로 돌린다.
    270101 pickle_4: 로컬 파일은 gemini_worker_2 만 쓰는 부분 사본이라(10:51에 멈춤)
    그것만 읽으면 다른 일꾼의 알림 기록이 사라진다 → 실제 읽기는 _wv_events_paths 가 둘을 합친다."""
    loc = Path("/home/fred9303/.hermes/state/events.jsonl")
    try:
        if loc.exists() and loc.stat().st_size > 0:
            return loc
    except OSError:
        pass
    return _ssot_events_path()

EVENTS_PATH = _resolve_events_path()
KST = timezone(timedelta(hours=9))

# 261225-P1-SERVER-CPU-SLIM: 일꾼 상태 판정이 일꾼마다 같은 JSON(agent_state·events 꼬리·wake_fail)을
#   다시 읽고 파싱하던 것을 (mtime_ns,size) 서명 캐시로 줄인다. SERVER_CPU_SLIM_V1=0 이면 예전 그대로.
_WV_SLIM_ON = os.getenv("SERVER_CPU_SLIM_V1", "1").strip().lower() not in ("0", "false", "off", "no")
_WV_JSON_CACHE = {}
_WV_EVENTS_CACHE = {"sig": None, "map": None}
_WV_WAKE_CACHE = {}

# 261228 VERDICT-BATCH-CACHE: judge() 를 일꾼 수만큼 도는 한 실행(auto_assign hard gate·all_verdicts·
#   감독관 순찰)에서 일꾼마다 같은 worker_status/*.json·limit_locks.json·wake_fail.log·queue.db 를
#   되읽던 것을 한 실행 스냅샷으로 묶는다. 판정 정확도는 서명(mtime_ns,size) 검사로 지킨다 —
#   창(기본 2초) 안이라도 파일 서명이 바뀌면 바로 다시 읽는다(다른 프로세스가 썼어도 놓치지 않는다).
#   이 파일이 스스로 상태를 쓰면(지시 저장·한도 잠금/해제) 그 경로를 즉시 버린다(_wv_batch_forget).
#   롤백(1초): WORKER_VERDICT_BATCH_CACHE_V1=0 → 연결 재사용·창 캐시 없이 예전처럼 매번 읽고 연다.
#   창 조정: WORKER_VERDICT_BATCH_WINDOW(초, 기본 2.0, 0 이면 서명 검사만).
_WV_BATCH_ON = os.getenv("WORKER_VERDICT_BATCH_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
try:
    _WV_BATCH_WINDOW = float(os.getenv("WORKER_VERDICT_BATCH_WINDOW", "2.0") or 2.0)
except ValueError:
    _WV_BATCH_WINDOW = 2.0
_WV_BATCH = {}          # str(path) -> (monotonic 시각, 서명 또는 None, 객체 또는 None)
_WV_WAKE_LOG = {"ts": None, "lines": None}


def _wv_batch_forget(path):
    """이 경로를 방금 이 프로세스가 썼다 — 창 캐시·서명 캐시에서 버려 다음 읽기가 새 값을 본다."""
    try:
        ck = str(path)
        _WV_BATCH.pop(ck, None)
        _WV_JSON_CACHE.pop(ck, None)
    except Exception:
        pass


def _wv_json_file(path):
    """(mtime_ns,size)가 같으면 파싱 결과를 재사용. 없으면 None.
    VERDICT-BATCH-CACHE ON: 창 안에서는 stat 1번으로 재사용 여부를 정해 열기·파싱을 건너뛰고,
    서명이 달라졌으면(내부든 다른 프로세스든) 즉시 다시 읽는다 — 판정 값은 예전과 동일하게 신선하다."""
    ck = str(path)
    if _WV_BATCH_ON:
        hit = _WV_BATCH.get(ck)
        if hit is not None and (time.monotonic() - hit[0]) < _WV_BATCH_WINDOW:
            if hit[1] is None:
                # 지난번엔 파일이 없었다 — 아직 없는지 stat 으로만 확인(열기 없음)
                try:
                    path.stat()
                except OSError:
                    return None
            else:
                try:
                    st = path.stat()
                    if (st.st_mtime_ns, st.st_size) == hit[1]:
                        return hit[2]
                except OSError:
                    pass
        elif hit is not None:
            _WV_BATCH.pop(ck, None)
    try:
        st = path.stat()
        sig = (st.st_mtime_ns, st.st_size)
        hit = _WV_JSON_CACHE.get(ck)
        if hit is not None and hit[0] == sig:
            if _WV_BATCH_ON:
                _WV_BATCH[ck] = (time.monotonic(), sig, hit[1])
            return hit[1]
        obj = json.loads(path.read_text(encoding="utf-8"))
        if len(_WV_JSON_CACHE) > 64:
            _WV_JSON_CACHE.clear()
        _WV_JSON_CACHE[ck] = (sig, obj)
        if _WV_BATCH_ON:
            _WV_BATCH[ck] = (time.monotonic(), sig, obj)
        return obj
    except Exception:
        if _WV_BATCH_ON:
            _WV_BATCH[ck] = (time.monotonic(), None, None)
        return None


_LOCAL_EVENTS_DEFAULT = Path("/home/fred9303/.hermes/state/events.jsonl")


def _wv_events_paths():
    """270101 pickle_4 WV_EVENTS_BOTH_V1: 기본 로컬 경로일 때만 SSOT(NAS)를 함께 읽는다.
    실측: ~/.hermes/state/events.jsonl(487KB)은 gemini_auto* 만 쓴 사본이고 10:51에 멈춰
    NAS SSOT(763KB, 11:30)의 다른 일꾼 알림을 못 봤다 → last_activity null·circuit_skip.
    selftest 는 EVENTS_PATH 를 임시 파일로 바꾸므로 합치지 않는다. 롤백: WV_EVENTS_BOTH_V1=0"""
    out = [Path(EVENTS_PATH)]
    if os.environ.get("WV_EVENTS_BOTH_V1", "1").strip() == "0":
        return out
    try:
        if Path(EVENTS_PATH).resolve() != _LOCAL_EVENTS_DEFAULT.resolve():
            return out
        s = _ssot_events_path()
        if s.exists() and str(s.resolve()) != str(Path(EVENTS_PATH).resolve()):
            out.append(s)
    except Exception:
        pass
    return out


def _wv_events_last_map():
    """events.jsonl 끝 600KB에서 일꾼별 마지막 유효 알림 시각 맵을 한 번만 만든다.
    270101: 로컬 사본과 SSOT 를 모두 읽어 일꾼별 더 최신 시각을 쓴다(부분 사본이 SSOT 를 가리지 않게)."""
    paths = _wv_events_paths()
    sig = []
    for p in paths:
        try:
            st = p.stat()
            sig.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((str(p), None, None))
    sig = tuple(sig)
    if not any(x[1] is not None for x in sig):
        return {}
    if _WV_EVENTS_CACHE["sig"] == sig and _WV_EVENTS_CACHE["map"] is not None:
        return _WV_EVENTS_CACHE["map"]
    m = {}
    for p in paths:
        try:
            with p.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 600_000))
                tail = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(tail):
            try:
                ev = json.loads(line)
            except Exception:
                continue
            src = ev.get("source")
            if not src:
                continue
            # 선점·착수 알림은 자동화가 찍는 것이라 본인 진행으로 세지 않는다
            # (휴먼인 제미나이가 타이머로 다시 선점해 '일하는 중'이 되던 고리 차단).
            _txt = str(ev.get("task") or "") + " " + str(ev.get("summary") or "")
            if any(k in _txt for k in ("선점:", "스스로 가져감", "이동 완료")):
                continue
            if str(ev.get("status") or "").lower() in ("queued", "notice", "alert"):
                continue
            ts = parse_ts(ev.get("ts"))
            if ts is None:
                continue
            prev = m.get(src)
            if prev is None or ts > prev:
                m[src] = ts
    _WV_EVENTS_CACHE["sig"] = sig
    _WV_EVENTS_CACHE["map"] = m
    return m

ACTIVE_MIN = 30      # 이 안이면 최근 활동
SUSPECT_MIN = 60     # 이 넘게 조용하면 조용함 의심
# 261220-P542: 생존확인 핑 무응답(ticket_wake)이 쓴 human 은 지우님 휴먼 지시가 아니다.
#   짧은 TTL 만 인정하고, 지나면 저장 지시·일반 판정으로 되돌린다(하루 잠금 방지).
TICKET_WAKE_HUMAN_TTL_MIN = 30

# 충전(한도 초기화) 시각 — 지우님이 알려준 것: 키링 매일 00시, 피클 매일 04시.
# 뮤즈·큐잉은 주간 한도라 시각이 확인되지 않았다 → None(시간으로 자동 전환하지 않음).
# 개선3(2026-12-17): 피클은 전부 04시, 키링은 전부 00시. 뮤즈·큐잉은 주간,
# 제미나이는 지시에 적힌 복귀 시각만 본다(매일 충전으로 자동 전환하지 않음).
CHARGE_HOUR = {}
for _w in ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5"):
    CHARGE_HOUR[_w] = 0
for _w in ("pickle", "pickle_2", "pickle_3", "pickle_4"):
    CHARGE_HOUR[_w] = 4
WEEKLY_WORKERS = frozenset({"muse", "muse_2", "muse_3", "queing", "queing_2",
                            "queing_3", "queuing_3", "gemini_agent",
                            "gemini_auto", "gemini_auto_2"})
# 상태 파일이 없어도 판정에 올리는 식구(뮤즈3·큐잉3는 파일 없이 활동 중이었다)
ROSTER = ("pickle", "pickle_2", "pickle_3", "pickle_4", "keyring", "keyring_2",
          "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_3",
          "queing", "queing_2", "queuing_3", "hermes", "hermes_2",
          "gemini_agent", "gemini_auto", "gemini_auto_2")

_TS = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})")

# ---------- 261221-BN-LIMIT1: 한도초과 오해제 방지 + 서킷브레이커 ----------
# 2026-12-21 16:51 지우님 지시(keyring_4 한도초과 오해제 사고).
#   LIMIT_GUARD_V1=0 (환경변수 또는 이 상수) 이면 즉시 OFF — 옛 판정 그대로.
LIMIT_GUARD_V1 = int(os.environ.get("LIMIT_GUARD_V1", "1") or 1)
# 261221-AUTO-HEAL1: 유령 quiet·옛 별칭 human 자동 idle 복구 (0 이면 즉시 OFF)
AUTO_HEAL_V1 = int(os.environ.get("AUTO_HEAL_V1", "1") or 1)
LEGACY_HUMAN_ALIASES = frozenset({"pickle", "queing", "queuing_3", "hermes"})
GHOST_QUIET_MIN = 5
HUMAN_FRESH_MIN = 360
LIMIT_STATES = ("limit", "quota", "limit_waiting")

# 261230-153 B: worker_status 어휘 enum 정규화 + TTL 유령 소멸.
#   롤백: WORKER_STATUS_ENUM_V1=0 → 정규화/TTL 판정 보정 없이 옛 동작.
#   TTL: WORKER_STATUS_TTL_MIN(기본 1440분=24시간) 넘게 갱신 없는 상태는
#   티켓 미보유·한도 아님일 때 dead(유령 소멸)로 본다. 파일은 지우지 않는다(delete=0).
WORKER_STATUS_ENUM_V1 = int(os.environ.get("WORKER_STATUS_ENUM_V1", "1") or 1)
WORKER_STATUS_TTL_MIN = int(os.environ.get("WORKER_STATUS_TTL_MIN", "1440") or 1440)
WORKER_STATUS_ENUM = frozenset({"working", "idle", "waiting", "limit", "dead"})
_WORKER_STATUS_ALIASES = {
    "working": "working", "active": "working", "busy": "working", "running": "working",
    "idle": "idle", "available": "idle", "ready": "idle",
    "waiting": "waiting", "quiet": "waiting", "resting": "waiting",
    "human": "waiting", "suspect_quiet": "waiting", "suspect_no_record": "waiting",
    "limit": "limit", "quota": "limit", "limit_waiting": "limit",
    "dead": "dead", "offline": "dead", "unknown": "dead", "": "dead",
}


def normalize_worker_status(raw, updated_at=None, ref=None, held=False) -> dict:
    """상태 파일 어휘를 enum 5종으로 정규화한다(순수 함수, 파일 안 건드림).

    반환: {raw, enum, expired, age_min}. TTL 만료(expired)면 enum=dead 로
    유령이 소멸한 것으로 본다. 티켓 보유(held)·한도(limit)는 만료로 지우지 않는다.
    WORKER_STATUS_ENUM_V1=0 이면 옛 어휘 그대로 돌려준다(롤백).
    """
    raw_s = str(raw or "").strip().lower()
    if not WORKER_STATUS_ENUM_V1:
        return {"raw": raw_s, "enum": raw_s, "expired": False, "age_min": None}
    enum = _WORKER_STATUS_ALIASES.get(raw_s, "dead")
    upd = parse_ts(updated_at) if updated_at else None
    age_min = None
    if upd is not None:
        age_min = int(((ref or now()) - upd).total_seconds() / 60.0)
    expired = bool(age_min is not None and age_min > WORKER_STATUS_TTL_MIN
                   and not held and enum != "limit")
    if expired:
        enum = "dead"
    return {"raw": raw_s, "enum": enum, "expired": expired, "age_min": age_min}


def status_enum(worker: str, ref: datetime | None = None) -> dict:
    """단일 verdict API 소비자용: 상태 파일 직접 읽기 대신 이걸 쓴다(261230-153 C).

    정규화된 enum + TTL 만료 여부 + judge() 판정 상태를 한 번에 준다.
    """
    ref = ref or now()
    st = read_status(worker)
    norm = normalize_worker_status(
        st.get("status"), st.get("updated_at") or st.get("last_seen"),
        ref=ref, held=bool(held_ticket(worker)))
    return {"worker": worker, **norm, "verdict_state": judge(worker, ref)["state"]}

LIMIT_RE = re.compile(
    r"((?:http(?:/[\d.]+)?\s*|status(?:_code)?\s*[:=]?\s*|code\s*[:=]?\s*|error\s*[:=]?\s*|llm\s*실패\s*[:：]?\s*)\b429\b"
    r"|\b429\s+(?:too\s+many\s+requests|rate[\s_-]?limit)\b"
    r"|\brate[\s_-]?limit[\s_-]?(?:exceeded|reached|hit|error)\b"
    r"|\btoo\s+many\s+requests\b"
    r"|\b(?:insufficient[\s_-]?quota|quota[\s_-]?(?:exceeded|reached|exhausted))\b"
    r"|(?:^|[:：\s])(?:한도\s*(?:초과|소진|도달)(?:로\s*(?:중단|대기|종료|실패)|입니다|됨)?|포인트\s*한도\s*(?:초과|소진)))",
    re.I,
)
_LIMIT_FILE_RE = re.compile(r"\b[\w.-]+\.(?:py|js|ts|sh|json|md|yaml|yml)\b", re.I)
_LIMIT_META_RE = re.compile(r"(?:오탐|잠금\s*방지|패턴만\s*잠금|반납\s*한도\s*초과|설계\s*문구|\[info\]\s*안\s*가져간\s*티켓)")
LIMIT_BACKOFF = (1800, 7200, 14400)   # 재잠금 1회 30분 → 2회 2시간 → 3회부터 4시간 상한
LIMIT_MAX_LOCK_SEC = int(os.environ.get("LIMIT_MAX_LOCK_SEC", "14400") or 14400)
LIMIT_PROBE_V1 = int(os.environ.get("LIMIT_PROBE_V1", "1") or 1)
LIMIT_PROBE_INTERVAL_SEC = int(os.environ.get("LIMIT_PROBE_INTERVAL_SEC", "1800") or 1800)
def _locks_path():
    return STATE_DIR / "limit_locks.json"   # 상태 파일을 watcher 가 덮어도 잠금이 남는 자리


# ---------- 261227 LIMIT_LOCKS_FLOCK_V1: limit_locks.json 공통 flock (team_bus 와 같은 .flock 경로) ----------
# 롤백: LIMIT_LOCKS_FLOCK_V1=0 → 예전처럼 잠금 없이 기존 tmp 경로·방식 그대로.
def _limit_locks_flock_on():
    return os.environ.get("LIMIT_LOCKS_FLOCK_V1", "1").strip() != "0"


def _limit_locks_guard(path):
    """limit_locks.json 공통 flock 컨텍스트. team_bus 와 같은 <path>.flock 파일을 쓴다."""
    import contextlib
    import fcntl

    @contextlib.contextmanager
    def _cm():
        if not _limit_locks_flock_on():
            yield
            return
        fd = None
        try:
            lk = str(path) + ".flock"
            os.makedirs(os.path.dirname(lk) or ".", exist_ok=True)
            fd = os.open(lk, os.O_CREAT | os.O_RDWR, 0o664)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = None
        try:
            yield
        finally:
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(fd)
                except OSError:
                    pass

    return _cm()


def _limit_locks_write_json(path, data):
    """flock 안에서 부른다: tmp fsync → os.replace → 디렉터리 fsync.
    LIMIT_LOCKS_FLOCK_V1=0 이면 예전 방식 그대로(tmp 고정경로 write_text + os.replace)."""
    if not _limit_locks_flock_on():
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return
    import threading
    tmp = path.with_name(path.name + ".tmp.%d.%d" % (os.getpid(), threading.get_ident()))
    with open(tmp, "w", encoding="utf-8") as _f:
        _f.write(json.dumps(data, ensure_ascii=False, indent=1))
        _f.flush()
        os.fsync(_f.fileno())
    os.replace(tmp, path)
    try:
        _dfd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(_dfd)
        finally:
            os.close(_dfd)
    except OSError:
        pass


def _load_locks() -> dict:
    try:
        if _WV_BATCH_ON:
            d = _wv_json_file(_locks_path())      # 실행 창 안에서는 파일당 1회 읽기
        else:
            d = json.loads(_locks_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_locks(d: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        _limit_locks_write_json(_locks_path(), d)
    except Exception:
        pass
    _wv_batch_forget(_locks_path())


def _lock_record(worker: str, until_ts: int, why: str = "", strikes: int = 0,
                 since: str = "") -> None:
    with _limit_locks_guard(_locks_path()):
        d = _load_locks()
        cur = d.get(worker) or {}
        # 270102-1330: 상태 파일에서 잠금 기록을 만들 때 since 를 지금으로 찍으면
        # 잠금 뒤 본인 활동(복귀 근거)이 기록 생성 시각보다 앞이 돼 영원히 복귀 못 한다.
        d[worker] = {"until_ts": int(until_ts), "since": cur.get("since") or since or iso(),
                     "strikes": strikes or cur.get("strikes") or 1, "why": why[:120]}
        _save_locks(d)


def _drop_lock_record(worker: str) -> None:
    with _limit_locks_guard(_locks_path()):
        d = _load_locks()
        if worker in d:
            d.pop(worker, None)
            _save_locks(d)


def _limit_status(st: dict) -> bool:
    """상태 파일이 '한도초과 잠금' 인가. source=human_jiwoo 도 한도 지시로 본다."""
    s = str(st.get("status") or "").strip().lower()
    if s in LIMIT_STATES or "limit" in s:
        return True
    if str(st.get("source") or "").strip().lower() == "human_jiwoo":
        return True
    # 감시자가 worker_verdict 판정을 human 으로 옮겨 적은 경우(노트에 표식)도 한도 잠금으로 본다.
    # (안 그러면 watcher 가 status 를 human 으로 덮은 뒤 한도 가드가 풀린다)
    if "한도초과 잠금" in str(st.get("note") or ""):
        return True
    return False


def next_reset_at(worker: str, ref: datetime | None = None) -> datetime | None:
    """다음 도래 리셋 시각: keyring* 00:00, pickle* 04:00 (지우님 확정 규칙)."""
    ref = ref or now()
    if worker in WEEKLY_WORKERS:
        return None
    hh = CHARGE_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand <= ref:
        cand += timedelta(days=1)
    return cand


def limit_locked(worker: str, ref: datetime | None = None) -> dict:
    """한도초과 잠금이 아직 유지돼야 하는지. 과거 reset_at 만으로는 안 푼다.
    푸는 증거는 둘 중 하나: limit_probe_ok(실제 1회 프로브/로그 무에러) 또는
    limit_cleared_at(사람이 명시 해제). 없으면 cooldown_until_ts·다음 리셋까지 잠근다."""
    ref = ref or now()
    if not LIMIT_GUARD_V1:
        return {"locked": False, "why": "LIMIT_GUARD_V1=0 (OFF)"}
    st = read_status(worker)
    if str(st.get("limit_probe_ok") or "").strip().lower() in ("1", "true", "yes") or parse_ts(st.get("limit_cleared_at")) is not None:
        _drop_lock_record(worker)
        return {"locked": False, "why": "프로브 성공·명시 해제 기록 있음"}
    if os.environ.get("LIMIT_LEDGER_RELEASE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            _qlp = Path.home() / ".hermes" / "state" / "receipts" / "quota_ledger_latest.json"
            if _qlp.exists():
                _qrec = (json.loads(_qlp.read_text(encoding="utf-8")).get("accounts") or {}).get(worker)
                if isinstance(_qrec, dict):
                    _p5 = _qrec.get("primary_5h_used_percent")
                    _p7 = _qrec.get("secondary_7d_used_percent")
                    if _p5 is not None and _p7 is not None and float(_p5) < 90.0 and float(_p7) < 90.0:
                        _drop_lock_record(worker)
                        return {"locked": False, "why": f"최신 한도 장부 여유 확인(5h={_p5}% 7d={_p7}%) — 낡은 잠금 해제"}
        except Exception:
            pass
    rec = _load_locks().get(worker)
    if rec:
        # 상태 파일을 watcher 가 quiet/idle 로 덮어도 잠금 기록은 남는다.
        try:
            _raw_until = float(rec.get("until_ts") or 0)
            _capped_until = min(_raw_until, ref.timestamp() + LIMIT_MAX_LOCK_SEC)
            if _capped_until > ref.timestamp():
                return {"locked": True,
                        "until": datetime.fromtimestamp(_capped_until, tz=KST).strftime("%Y-%m-%d %H:%M"),
                        "until_ts": int(_capped_until), "since": str(rec.get("since") or ""),
                        "why": "한도초과 잠금 유지(기록) — 해제 예정 " + datetime.fromtimestamp(_capped_until, tz=KST).strftime("%Y-%m-%d %H:%M")}
        except Exception:
            pass
        # 기한이 지났으면 기록을 푼다(프로브 불필요 — 기한이 해제 조건).
        # 270101-KR1: 기한 만료 = 해제(아래로 흘러 낡은 상태 파일 문구로 4시간씩 재잠금되던 것 차단).
        _drop_lock_record(worker)
        _rst_exp = parse_ts(st.get("reset_at"))
        # 270102-1330: watcher 가 judge 의 human 을 상태 파일에 reset_at=내일 자정으로
        # 옮겨 적으면, 잠금 기한이 지나도 reset_at 이 미래라 아래로 흘러 +4시간 재잠금이
        # 무한 반복됐다(실측 muse_4 13:27 만료 -> 17:27 재잠금, 실행 중인데 선점 불가).
        # 잠금 기록의 기한 만료 자체가 해제 조건이다. 롤백 LIMIT_LOCK_EXPIRY_RELEASE_V1=0.
        if (os.environ.get("LIMIT_LOCK_EXPIRY_RELEASE_V1", "1").strip() != "0"
                or _rst_exp is None or _rst_exp <= ref):
            # 270101-KR1: 만료 해제를 상태 파일에도 남겨 다음 호출이 곧바로 재잠금하지 않게 한다.
            try:
                _st2 = dict(st)
                _st2["limit_cleared_at"] = ref.replace(microsecond=0).isoformat()
                # watcher 복사본 human 을 그대로 두면 directive_for 가 그것을 지시로
                # 다시 읽어 해제 직후에도 human 이 된다. 저장된 실제 지시는 별도 파일이라
                # 여기서 상태만 idle 로 되돌려도 진짜 지시는 judge 가 계속 존중한다.
                if _limit_status(st):
                    _st2["status"] = "idle"
                    _st2.pop("reset_at", None)
                _st2["updated_at"] = ref.replace(microsecond=0).isoformat()
                _st2["note"] = "한도 잠금 기한 만료 — 자동 해제"
                _tmp2 = (STATUS_DIR / (worker + ".json")).with_suffix(".tmp")
                _tmp2.write_text(json.dumps(_st2, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(_tmp2, STATUS_DIR / (worker + ".json"))
                try:
                    _wv_batch_forget(STATUS_DIR / (worker + ".json"))
                except Exception:
                    pass
            except Exception:
                pass
            return {"locked": False, "why": "잠금 기한 만료 — 해제 예정 시각 경과"}
    if not _limit_status(st):
        return {"locked": False, "why": "한도 상태 아님"}
    if str(st.get("limit_probe_ok") or "").strip().lower() in ("1", "true", "yes"):
        return {"locked": False, "why": "프로브 성공 확인됨"}
    if parse_ts(st.get("limit_cleared_at")) is not None:
        return {"locked": False, "why": "명시 해제 기록 있음"}
    until = None
    try:
        cd = float(st.get("cooldown_until_ts") or 0)
        if cd > ref.timestamp():
            until = datetime.fromtimestamp(cd, tz=KST)
    except Exception:
        until = None
    if until is None:
        until = next_reset_at(worker, ref)
    max_cap = ref + timedelta(seconds=LIMIT_MAX_LOCK_SEC)
    if until is None or until > max_cap:
        until = max_cap
    return {"locked": True, "until": _fmt(until), "until_ts": (int(until.timestamp()) if until else 0),
            "since": str(st.get("updated_at") or ""),
            "why": "한도초과 잠금 — 과거 reset_at 만으로 해제하지 않음"}


def _wake_chonggwal(worker: str, reason: str) -> dict:
    """프로브 통과 등 한도 해제 시 #총괄 토픽으로 wake 신호 1회 발송."""
    if not LIMIT_PROBE_V1:
        return {"skipped": "LIMIT_PROBE_V1=0"}
    msg = "[%s] 한도 프로브 통과 — limit_locks 자동 해제 · %s" % (worker, (reason or "복귀 가능")[:120])
    try:
        import sys as _sys
        _p = str(Path(__file__).resolve().parent)
        if _p not in _sys.path:
            _sys.path.insert(0, _p)
        import team_bus
        return team_bus.send("#총괄", msg, source="worker_verdict", kind="wake")
    except Exception as exc:
        return {"error": str(exc)[:100]}


def _probe_state_path() -> Path:
    return STATE_DIR / "limit_probe_state.json"


def _load_probe_state() -> dict:
    try:
        d = json.loads(_probe_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_probe_state(d: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _probe_state_path().with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, _probe_state_path())
    except Exception:
        pass


def clear_limit_lock(worker: str, reason: str = "프로브 통과", ref: datetime | None = None,
                     wake: bool = True) -> dict:
    """limit_locks.json 및 상태 파일의 한도 잠금을 해제하고 필요 시 #총괄 wake."""
    ref = ref or now()
    _drop_lock_record(worker)
    st = read_status(worker)
    rec = dict(st)
    rec.update({
        "worker": worker,
        "status": "idle" if _limit_status(st) or not st.get("status") else st.get("status"),
        "limit_probe_ok": True,
        "limit_cleared_at": ref.replace(microsecond=0).isoformat(),
        "limit_strikes": 0,
        "updated_at": ref.replace(microsecond=0).isoformat(),
        "source": "limit_probe",
        "note": "한도 프로브 통과 자동 해제: " + (reason or "")[:100],
    })
    rec.pop("cooldown_until_ts", None)
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = (STATUS_DIR / (worker + ".json")).with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATUS_DIR / (worker + ".json"))
    _wv_batch_forget(STATUS_DIR / (worker + ".json"))
    wake_res = _wake_chonggwal(worker, reason) if wake else {}
    return {"cleared": True, "worker": worker, "cleared_at": rec["limit_cleared_at"], "wake": wake_res}


def probe_limit_recovery(worker: str | None = None, probe_ok: bool | None = None,
                         evidence: str = "", ref: datetime | None = None,
                         notify: bool = True) -> dict:
    """30분 1건 자동 회복 프로브 SSOT.
    - LIMIT_PROBE_V1=0 이면 즉시 비활성.
    - 전역 30분(LIMIT_PROBE_INTERVAL_SEC) 내 1건 제한을 지킨다.
    - worker 미지정 시 limit_locks.json 에서 기한이 지난 잠금 1건을 고른다.
    - probe_ok=True 면 limit_locks 자동 해제 + #총괄 wake.
    - probe_ok=False 면 note_limit_hit(30m->2h->4h 상한) 재잠금.
    - probe_ok=None 이면 0토큰 상태/활동 근거로 판정(활동/명시해제 있으면 통과, 없으면 대기).
    """
    ref = ref or now()
    if not LIMIT_PROBE_V1:
        return {"ok": False, "skipped": True, "why": "LIMIT_PROBE_V1=0 (OFF)"}
    pstate = _load_probe_state()
    last_ts = float(pstate.get("last_probe_ts") or 0)
    if last_ts and (ref.timestamp() - last_ts) < LIMIT_PROBE_INTERVAL_SEC:
        rem = int(LIMIT_PROBE_INTERVAL_SEC - (ref.timestamp() - last_ts))
        return {"ok": False, "rate_limited": True, "retry_after_sec": rem,
                "why": f"30분 1건 프로브 쿨다운 중 ({rem}초 남음)"}

    locks = _load_locks()
    target = worker
    if not target:
        due = []
        for w, rec in locks.items():
            if isinstance(rec, dict) and float(rec.get("until_ts") or 0) <= ref.timestamp():
                due.append((float(rec.get("until_ts") or 0), w))
        if not due:
            return {"ok": False, "idle": True, "why": "프로브 대상(만료된 한도 잠금) 없음"}
        due.sort()
        target = due[0][1]

    pstate["last_probe_ts"] = int(ref.timestamp())
    pstate["last_worker"] = target
    pstate["last_at"] = ref.replace(microsecond=0).isoformat()
    _save_probe_state(pstate)

    if probe_ok is None:
        st = read_status(target)
        rec = locks.get(target) or {}
        lock_since = parse_ts(rec.get("since"))
        act, act_basis = last_activity(target, ref)
        has_probe_flag = str(st.get("limit_probe_ok") or "").strip().lower() in ("1", "true", "yes")
        has_cleared = parse_ts(st.get("limit_cleared_at")) is not None
        has_post_act = bool(act and lock_since and act > lock_since)
        if has_probe_flag or has_cleared or has_post_act:
            probe_ok = True
            evidence = evidence or (act_basis if has_post_act else "상태 파일 회복 근거")
        else:
            return {"ok": True, "worker": target, "passed": False, "pending": True,
                    "why": "0토큰 프로브: 아직 회복 근거 없음 (유지)"}

    if probe_ok:
        res = clear_limit_lock(target, reason=evidence or "프로브 통과", ref=ref, wake=notify)
        return {"ok": True, "worker": target, "passed": True, **res}
    res = note_limit_hit(target, evidence=evidence or "프로브 실패 재잠금", ref=ref, notify=notify)
    return {"ok": True, "worker": target, "passed": False, **res}


def _limit_notify(worker: str, until_txt: str, reason: str) -> dict:
    """총괄팀·pickle_3 인박스로 한도 잠금 1줄 통지. 실패해도 판정은 멈추지 않는다."""
    msg = "[%s] 한도초과 재잠금 — 해제 예정 %s · %s" % (worker, until_txt or "-", (reason or "")[:120])
    out = {}
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import team_bus
        out["총괄팀"] = team_bus.publish("총괄팀", msg, source="worker_verdict")
        out["pickle_3"] = team_bus.publish("pickle_3", msg, source="worker_verdict")
        out["pickle_4"] = team_bus.publish("pickle_4", msg, source="worker_verdict")
    except Exception as exc:
        out["error"] = str(exc)[:100]
    return out


def note_limit_hit(worker: str, evidence: str = "", ref: datetime | None = None,
                   notify: bool = True) -> dict:
    """서킷브레이커: 로그·핑에 한도오류가 다시 잡히면 즉시 한도 잠금.
    백오프 30분 → 2시간 → 다음 자정(또는 +12시간). 상태 파일에 limit_strikes 를 센다."""
    ref = ref or now()
    if not LIMIT_GUARD_V1:
        return {"locked": False, "why": "LIMIT_GUARD_V1=0 (OFF)"}
    st = read_status(worker)
    strikes = int(st.get("limit_strikes") or 0) + 1
    max_cap = ref + timedelta(seconds=LIMIT_MAX_LOCK_SEC)
    if strikes <= len(LIMIT_BACKOFF):
        until = ref + timedelta(seconds=LIMIT_BACKOFF[strikes - 1])
    else:
        until = max_cap
    if until > max_cap:
        until = max_cap
    rec = dict(st)
    rec.update({
        "worker": worker,
        "status": "limit",
        "ticket": st.get("ticket"),
        "reset_at": until.strftime("%Y-%m-%d %H:%M"),
        "cooldown_until_ts": int(until.timestamp()),
        "limit_strikes": strikes,
        "updated_at": ref.replace(microsecond=0).isoformat(),
        "last_seen": st.get("last_seen") or ref.replace(microsecond=0).isoformat(),
        "source": "limit_guard",
        "note": "한도 오류 재잠금(서킷브레이커): " + (evidence or "")[:120],
    })
    rec.pop("limit_probe_ok", None)
    try:
        _lock_record(worker, int(until.timestamp()), why=evidence or "", strikes=strikes)
    except Exception:
        pass
    tmp = (STATUS_DIR / (worker + ".json")).with_suffix(".tmp")
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATUS_DIR / (worker + ".json"))
    _wv_batch_forget(STATUS_DIR / (worker + ".json"))
    until_txt = until.strftime("%Y-%m-%d %H:%M")
    nl = _limit_notify(worker, until_txt, evidence) if notify else {}
    return {"locked": True, "strikes": strikes, "until": until_txt, "until_ts": int(until.timestamp()),
            "notify": nl}


def relock_if_limit_text(worker: str, text: str, ref: datetime | None = None,
                         notify: bool = True) -> dict | None:
    """워커 로그/tmux 출력 글에 한도오류가 보이면 재잠금. 없으면 None."""
    if not LIMIT_GUARD_V1 or not text:
        return None
    raw = str(text)
    if _LIMIT_META_RE.search(raw):
        return None
    cleaned = _LIMIT_FILE_RE.sub(" ", raw)
    m = LIMIT_RE.search(cleaned)
    if not m:
        return None
    line = next((ln.strip() for ln in raw.splitlines()
                 if not _LIMIT_META_RE.search(ln) and LIMIT_RE.search(_LIMIT_FILE_RE.sub(" ", ln))), m.group(0))
    return note_limit_hit(worker, evidence=line[:120], ref=ref, notify=notify)


def now() -> datetime:
    return datetime.now(KST)


def parse_ts(v) -> datetime | None:
    if not v:
        return None
    m = _TS.search(str(v))
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except ValueError:
        return None


def iso(dt: datetime | None = None) -> str:
    # Keyring reset times (human) set to 2026-12-21 00:00
    KEYRING_RESET = {"keyring_2": "2026-12-21 00:00", "keyring_3": "2026-12-21 00:00", "keyring_4": "2026-12-21 00:00"}
    # Ticket resume times set to 2026-12-21 00:00
    RESUME_TICKETS = {"261220-V3C": "2026-12-21 00:00", "261220-V3B": "2026-12-21 00:00", "261220-SKL1": "2026-12-21 00:00"}

    # Prevent reallocation before reset time
    if now() < datetime(2026, 12, 21, 0, 0, tzinfo=KST):
        raise RuntimeError("Reallocation before reset time is prohibited")
    return (dt or now()).replace(microsecond=0).isoformat()


def _fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def read_status(worker: str) -> dict:
    try:
        if _WV_SLIM_ON:
            d = _wv_json_file(STATUS_DIR / f"{worker}.json")
            return d if isinstance(d, dict) else {}
        return json.loads((STATUS_DIR / f"{worker}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ---------- 지시 입력 ----------
def load_directives() -> dict:
    try:
        if _WV_SLIM_ON:
            d = _wv_json_file(DIRECTIVES)
        else:
            d = json.loads(DIRECTIVES.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_directives(d: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIRECTIVES.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DIRECTIVES)
    _wv_batch_forget(DIRECTIVES)


def set_directive(worker: str, kind: str, reset_at: str | None = None, note: str = "",
                  at: str | None = None) -> dict:
    """지우님 지시를 조건 입력으로 저장한다. kind: human | return | charge"""
    d = load_directives()
    rec = {"kind": kind, "at": at or iso(), "reset_at": reset_at or None, "note": note[:200]}
    if kind == "return":
        d.pop(worker, None)
    else:
        prev = d.get(worker) or {}
        if kind == "charge" and prev.get("kind") == "human":
            rec["kind"] = "human"
            rec["at"] = prev.get("at") or rec["at"]
        d[worker] = rec
    save_directives(d)
    return rec


PING_HUMAN_MARKS = ("생존확인 핑 무응답", "무기록 20분 초과", "휴먼/한도 추정", "생존확인 핑")


def _is_ping_human(st: dict) -> bool:
    """261219-S02: 생존확인 핑 무응답으로 찍힌 human 인가(지우님 지시 human 은 아니다).

    새 기록은 source == "ticket_wake", 옛 기록(12-19 이전)은 source 칸 없이 note 에
    '생존확인 핑 무응답 — 무기록 20분 초과로 휴먼/한도 추정' 이 붙는다.
    """
    note = str(st.get("note") or "")
    if "지우님 지시" in note:
        return False
    if str(st.get("source") or "") == "ticket_wake":
        return True
    return any(k in note for k in PING_HUMAN_MARKS)


def directive_for(worker: str) -> dict:
    """저장된 지시. 없으면 상태 파일이 human 일 때 그것을 지시로 본다(옛 기록 호환).
    261218-RC01 P0-2 (pickle_2): 상태 파일의 human 이 저장된 지시보다 최근이면(예: 오늘 다시 적힌 한도 휴먼)
    저장된 옛 지시 대신 상태 파일의 최신 지시를 쓴다. 예전에는 옛 지시의 지난 reset_at 때문에
    방금 human 이 된 일꾼이 곧바로 '빈손(배정 가능)'으로 판정됐다."""
    rec = load_directives().get(worker)
    st = read_status(worker)
    if str(st.get("status") or "").lower() == "human":
        cand = {"kind": "human", "at": st.get("updated_at") or "",
                "reset_at": st.get("reset_at") or None,
                "note": str(st.get("note") or "")}
        _ra = parse_ts((rec or {}).get("at"))
        _sa = parse_ts(cand.get("at"))
        if rec is None or (_sa is not None and (_ra is None or _sa > _ra)):
            # 261220-P542: ticket_wake 가 쓴 human 은 '무응답 기록'일 뿐 휴먼 지시가 아니다.
            #   짧은 TTL 만 인정하고, TTL 이 지나면 이 후보를 버려 저장 지시/일반 판정으로 간다.
            if _is_ping_human(st):
                _ttl_end = (_sa + timedelta(minutes=TICKET_WAKE_HUMAN_TTL_MIN)) if _sa else None
                if _ttl_end is None or _ttl_end <= now():
                    cand = None
                else:
                    cand["reset_at"] = _ttl_end.strftime("%Y-%m-%d %H:%M")
                    cand["note"] = (str(cand.get("note") or "") +
                                    " · 핑 무응답 TTL %d분" % TICKET_WAKE_HUMAN_TTL_MIN)
            if cand is not None:
                return cand
    if rec:
        return rec
    return {}


def stale_ticket_wake_human(worker: str) -> bool:
    """261220-P542: ticket_wake 가 찍은 human 이 TTL 을 넘겼는지.

    생존확인 핑 무응답은 지우님 휴먼 지시가 아니다. TTL(기본 30분)이 지났으면
    더 이상 '휴먼 처리'로 잠그지 않고 일반 판정으로 되돌린다.
    """
    st = read_status(worker)
    if str(st.get("status") or "").strip().lower() != "human":
        return False
    if not _is_ping_human(st):
        return False
    at = parse_ts(st.get("updated_at"))
    if at is None:
        return True
    return (at + timedelta(minutes=TICKET_WAKE_HUMAN_TTL_MIN)) <= now()


def charge_at(worker: str, ref: datetime | None = None) -> datetime | None:
    """다음 충전 시각(앞으로). 지시에 적힌 reset_at 이 있으면 그것."""
    ref = ref or now()
    rec = directive_for(worker)
    r = parse_ts(rec.get("reset_at")) if rec else None
    if r is not None:
        return r
    if worker in WEEKLY_WORKERS:
        return None
    hh = CHARGE_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand <= ref:
        cand += timedelta(days=1)
    return cand


def charge_last(worker: str, ref: datetime | None = None) -> datetime | None:
    """가장 최근에 지나간 충전 시각(지금 이전). 주간 한도 일꾼은 None."""
    ref = ref or now()
    rec = directive_for(worker)
    r = parse_ts(rec.get("reset_at")) if rec else None
    if r is not None and r <= ref:
        return r
    if worker in WEEKLY_WORKERS:
        return None
    hh = CHARGE_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand > ref:
        cand -= timedelta(days=1)
    return cand


# ---------- 티켓·활동 ----------
_TID = re.compile(r"(AP\d+|2612\d{2}-[A-Za-z]*\d+)")  # SL06·MH01 같은 번호도 든 티켓으로 본다


# ---------- 261228 VERDICT-BATCH-CACHE: queue.db 읽기 연결 재사용 ----------
# 예전에는 held_ticket()·judge() 임대 확인마다 연결을 열고 닫아, 일꾼 31명 판정에 queue.db open 이
# 60여 번(실행 전체로는 41~62번) 났다. 읽기 전용 연결 하나를 스레드별로 재사용한다.
# 롤백(1초): WORKER_VERDICT_BATCH_CACHE_V1=0 → 매번 새로 열고 닫는다(예전과 동일).
_WV_QDB_TL = threading.local()


def _wv_qdb_close():
    c = getattr(_WV_QDB_TL, "conn", None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass
    _WV_QDB_TL.conn = None
    _WV_QDB_TL.key = None


def _wv_qdb_conn():
    """queue.db 읽기 전용 연결. 못 열면 None(예외 없이 보수적 폴터 경로로)."""
    try:
        import sqlite3 as _sq
        _db = STATE_DIR / "queue.db"
        if not _db.exists():
            return None
        if not _WV_BATCH_ON:
            return _sq.connect(f"file:{_db}?mode=ro", uri=True, timeout=2)
        _st = os.stat(_db)
        _key = (str(_db), _st.st_dev, _st.st_ino)
        if getattr(_WV_QDB_TL, "conn", None) is not None and getattr(_WV_QDB_TL, "key", None) == _key:
            return _WV_QDB_TL.conn
        _wv_qdb_close()
        _c = _sq.connect(f"file:{_db}?mode=ro", uri=True, timeout=2)
        _WV_QDB_TL.conn = _c
        _WV_QDB_TL.key = _key
        return _c
    except Exception:
        return None


def _wv_qdb_row(sql, params):
    """queue.db 읽기 1행. 오류·없음은 None(예전의 except pass 와 같은 뜻)."""
    _c = _wv_qdb_conn()
    if _c is None:
        return None
    try:
        return _c.execute(sql, params).fetchone()
    except Exception:
        _wv_qdb_close()
        return None


def held_ticket(worker: str) -> str | None:
    # 261228 muse_4: 폴더+파일명 정규식만으로는 진행중 루트 티켓과
    # REVIVE-GROWTH/IDEA-5/STUDY-STAGE2 같은 ID를 놓쳐, 티켓을 든 일꾼이
    # idle(assignable)로 판정돼 슬롯 12/12와 실제 가동이 어긋났다.
    # 장부 정본(queue.db claimed_by)을 먼저 보고, 폴더는 보조로만 쓴다.
    # 롤백: HELD_TICKET_DB_V1=0 이면 옛 폴더 방식.
    if os.getenv("HELD_TICKET_DB_V1", "1").strip() != "0":
        _r = _wv_qdb_row(
            "select id from tickets where status=? and claimed_by=? "
            "order by updated_at desc limit 1",
            ("진행중", worker))
        if _r and _r[0]:
            return str(_r[0])
    try:
        qdir = QUEUE_ROOT / "진행중" / worker
        if not qdir.is_dir():
            return None
        for p in sorted(qdir.glob("*.md")):
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
                m = re.search(r"^id:\s*\"?([^\"\n]+)\"?\s*$", head, re.M)
                if m:
                    return m.group(1).strip()
            except Exception:
                pass
            m = _TID.search(p.name)
            if m:
                return m.group(1)
            return p.stem
    except Exception:
        pass
    return None


def last_activity(worker: str, ref: datetime | None = None) -> tuple[datetime | None, str]:
    """마지막 활동 시각과 근거. 대기열 티켓 mtime, events 알림, 상태 파일, agent_state."""
    ref = ref or now()
    best, basis = None, ""
    def bump(dt, why):
        nonlocal best, basis
        if dt is not None and (best is None or dt > best):
            best, basis = dt, why
    try:
        qdir = QUEUE_ROOT / "진행중" / worker
        if qdir.is_dir():
            for p in qdir.glob("*.md"):
                mt = datetime.fromtimestamp(p.stat().st_mtime, tz=KST)
                # 선점·배정 직후 파일 변경은 본인 활동이 아니다(자동화가 옮기며 찍힌다).
                # 비서 메모도 mtime 을 바꾸므로, 선점 2분 안의 변경은 활동으로 세지 않는다.
                head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
                claim = None
                for k in ("claimed_at", "assigned_at"):
                    m = re.search(r"(?m)^%s:\s*\"?([^\"\n]+)" % k, head)
                    if m:
                        claim = max(claim, parse_ts(m.group(1))) if claim and parse_ts(m.group(1)) else (parse_ts(m.group(1)) or claim)
                if claim is None or mt > claim + timedelta(minutes=2):
                    bump(mt, "대기열 티켓")
    except Exception:
        pass
    try:
        if _WV_SLIM_ON:
            _evts = _wv_events_last_map()
            if worker in _evts:
                bump(_evts.get(worker), "알림 기록")
        elif EVENTS_PATH.exists():
            with EVENTS_PATH.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 600_000))
                tail = f.read().decode("utf-8", "replace").splitlines()
            for line in reversed(tail):
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if ev.get("source") != worker:
                    continue
                # 선점·착수 알림은 자동화가 찍는 것이라 본인 진행으로 세지 않는다
                # (휴먼인 제미나이가 타이머로 다시 선점해 '일하는 중'이 되던 고리 차단).
                _txt = str(ev.get("task") or "") + " " + str(ev.get("summary") or "")
                if any(k in _txt for k in ("선점:", "스스로 가져감", "이동 완료")):
                    continue
                if str(ev.get("status") or "").lower() in ("queued", "notice", "alert"):
                    continue
                bump(parse_ts(ev.get("ts")), "알림 기록")
                break
    except Exception:
        pass
    st = read_status(worker)
    # 감시자가 쓴 상태 파일의 last_seen 은 '내가 방금 쓴 시각'이라 활동 근거로 쓰지 않는다(되먹임 방지).
    # 남(뮤즈·감시자)이 쓴 상태 파일은 본인 활동이 아니다. 본인·실행 래퍼만 센다.
    if str(st.get("source") or "") in ("agent", "self", "wrapper", worker):
        bump(parse_ts(st.get("last_seen") or st.get("updated_at")), "상태 파일")
    try:
        if _WV_SLIM_ON:
            a = _wv_json_file(STATE_DIR / "agent_state.json") or {}
        else:
            a = json.loads((STATE_DIR / "agent_state.json").read_text(encoding="utf-8"))
        rec = (a.get("agents") or {}).get(worker) or {}
        # 261217-137: 'reaped'(회수)로 찍힌 last_seen 은 본인 활동이 아니라 회수 사건이다.
        # 이걸 활동으로 세면 죽은 일꾼이 '방금 활동함 = 빈손'이 되어 배정 후보로 올라온다.
        _note = str(rec.get("note") or "").strip()
        if _note.lower() not in ("reaped", "회수", "회수함") and not _note.startswith(("선점", "가져감", "착수")):
            bump(parse_ts(rec.get("last_seen") or rec.get("updated_at")), "상태 1줄")
    except Exception:
        pass
    return best, basis


# ---------- 판정 ----------
KR = {"working": "일하는 중", "idle": "빈손", "human": "휴먼 처리", "resting": "쉬는 중",
      "suspect_no_record": "기록 없음 의심", "suspect_quiet": "조용함 의심",
      "limit": "한도 잠금"}


# ---------- 261227-304 PATCH_WAKE_MUSE_KEYRING_RELEASE_HUMAN_V1 ----------
# 쉬는 중(resting)인 muse*/keyring* 일꾼을 배정 가능(idle)으로 깨우고, 안전선(돈·외부삭제·
# 시크릿/OAuth·인우/0o444)에 닿지 않는 휴먼 지시(need_human 보류)는 빈손/일하는 중으로 복귀시킨다.
#   · gemini_agent·gemini_web(design_only)은 대상 아님 — 역할 가드 그대로.
#   · 한도초과 잠금(limit_locks)은 절대 풀지 않는다(load_gate·쿼터 안전선 보존).
#   · 롤백: WAKE_MUSE_KEYRING_V1=0 → 아래 판정 보정 전부 OFF(예전 그대로).
WAKE_MUSE_KEYRING_ENV = "WAKE_MUSE_KEYRING_V1"
_WAKE_TARGET_RE = re.compile(r"^(?:muse|keyring)(?:_\d+)?$")
_WAKE_HUMAN_UNSAFE_RE = re.compile(
    r"시크릿|secret|oauth|비밀\s*번호|비밀\s*값|토큰\s*값|인우|0o444|core_lock"
    r"|결제|송금|환불|계좌|카드\s*번호|외부\s*삭제|삭제|과금|유료", re.I)


def wake_muse_keyring_enabled() -> bool:
    """261227-304: 기본 ON. WAKE_MUSE_KEYRING_V1=0 이면 1초 롤백(예전 판정 그대로)."""
    return os.environ.get(WAKE_MUSE_KEYRING_ENV, "1").strip() != "0"


def wake_target_worker(worker: str) -> bool:
    """깨우기 대상 = muse·muse_2~4·keyring·keyring_2~5 (gemini_*·design_only 제외)."""
    w = str(worker or "").strip().lower()
    if not _WAKE_TARGET_RE.match(w):
        return False
    try:
        st = read_status(w)
        if str(st.get("role") or "").strip().lower() == "design_only":
            return False
    except Exception:
        pass
    return True


def human_directive_safe(d: dict) -> bool:
    """안전 복귀 가능한 휴먼 지시(need_human)인가 — 돈·외부삭제·시크릿/OAuth·인우·0o444 가 아니면 True."""
    txt = str((d or {}).get("note") or "")
    return not bool(_WAKE_HUMAN_UNSAFE_RE.search(txt))


def wake_apply(worker, state, why, ticket, is_human, d, limit_locked_now=False):
    """261227-304: 판정 결과에 쉬는 중 해제·안전 휴먼 지시 해제를 적용한다(flag OFF 면 그대로)."""
    if not wake_muse_keyring_enabled() or not wake_target_worker(worker) or limit_locked_now:
        return state, why
    if state == "resting":
        return "idle", (why + " · WAKE_MUSE_KEYRING_V1: 쉬는 중 해제 → 빈손(배정 가능)")
    if state == "human" and is_human and human_directive_safe(d):
        if ticket:
            return "working", (why + " · WAKE_MUSE_KEYRING_V1: 안전 휴먼 지시 해제 → 일하는 중")
        return "idle", (why + " · WAKE_MUSE_KEYRING_V1: 안전 휴먼 지시 해제 → 빈손(배정 가능)")
    return state, why


# ---------- 261228-18 PATCH_WAKE_IDLE_ALL_V1 ----------
# 유휴(resting·suspect_quiet) 일꾼 일반 해방: 261227-304 가 muse*/keyring* 만 깨운 것을
# 레지스트리(teams.json)의 본티켓 가능 일꾼 전체로 넓힌다(codex_auto*·pickle_2/4·queing*·hermes* 등).
#  - 제외: design_only(역할)·자문전용(gemini_agent·gemini_web)·선작업 전용(restrictions "본티켓 선점 금지")
#    ·휴면(teams.휴면, pickle_3_app)·레지스트리 밖 이름(nvidia_team·openrouter_team·coord_duty 등).
#  - 한도 잠금(limit_locks)은 절대 해제하지 않는다(limit_locked_now → 무변경).
#  - 사람 지시(human) 해제는 예전처럼 muse*/keyring* 범위 그대로 — 넓히지 않는다(사람 보류 미접촉).
#  - 티켓을 든 일꾼(suspect_no_record·working)은 건드리지 않는다(회수 판정은 기존 규칙).
#  - 롤백: WAKE_IDLE_ALL_V1=0 → 아래 보정 전부 OFF(예전 그대로 resting/suspect_quiet).
WAKE_IDLE_ALL_ENV = "WAKE_IDLE_ALL_V1"
_WAKE_ADVISORY_ONLY = frozenset({"gemini_agent", "gemini_web"})
_WAKE_TEAMS_FILE = os.environ.get("WORKER_REGISTRY_TEAMS_FILE") or os.path.expanduser("~/.hermes/registry/teams.json")
_WAKE_TEAMS_CACHE = {"sig": None, "names": None}


def wake_idle_all_enabled() -> bool:
    """261228-18: 기본 ON. WAKE_IDLE_ALL_V1=0 이면 1초 롤백(261227-304 범위만 남는다)."""
    return os.environ.get(WAKE_IDLE_ALL_ENV, "1").strip() != "0"


def _registry_ticket_workers():
    """teams.json 에서 '본티켓 가능' 일꾼 이름 집합(휴면 제외). 읽기 실패 → None(보수적)."""
    try:
        st = os.stat(_WAKE_TEAMS_FILE)
        sig = (st.st_mtime_ns, st.st_size)
        if _WAKE_TEAMS_CACHE.get("sig") == sig and _WAKE_TEAMS_CACHE.get("names"):
            return _WAKE_TEAMS_CACHE["names"]
        with open(_WAKE_TEAMS_FILE, encoding="utf-8") as _f:
            d = json.load(_f)
        teams = d.get("teams") if isinstance(d, dict) else None
        if not isinstance(teams, dict):
            return None
        dormant = {str(x).strip().lower() for x in (teams.get("휴면") or [])}
        names = set()
        for tname, mem in teams.items():
            if str(tname).strip() == "휴면":
                continue
            for m in (mem or []):
                w = str(m).strip().lower()
                if w and w not in dormant:
                    names.add(w)
        _WAKE_TEAMS_CACHE["sig"] = sig
        _WAKE_TEAMS_CACHE["names"] = names
        return names
    except Exception:
        return None


def wake_idle_target_worker(worker: str) -> bool:
    """WAKE_IDLE_ALL_V1 대상: 레지스트리 본티켓 일꾼 중 design_only·자문전용·선작업전용·휴면 제외."""
    w = str(worker or "").strip().lower()
    if not w or w in _WAKE_ADVISORY_ONLY:
        return False
    reg = _registry_ticket_workers()
    if not reg or w not in reg:
        return False
    try:
        st = read_status(w)
        if str(st.get("role") or "").strip().lower() == "design_only":
            return False
        restr = st.get("restrictions") or []
        if isinstance(restr, (list, tuple)) and any(
                ("본티켓" in str(r)) and ("금지" in str(r)) for r in restr):
            return False
    except Exception:
        pass
    return True


def wake_idle_apply(worker, state, why, ticket, limit_locked_now=False):
    """261228-18: resting·suspect_quiet(티켓 없음) → idle. 한도 잠금·티켓 보유는 건드리지 않는다."""
    if limit_locked_now or not wake_idle_all_enabled() or not wake_idle_target_worker(worker):
        return state, why
    if state == "resting":
        return "idle", (why + " · WAKE_IDLE_ALL_V1: 쉬는 중 해제 → 빈손(배정 가능)")
    if state == "suspect_quiet" and not ticket:
        return "idle", (why + " · WAKE_IDLE_ALL_V1: 조용함 의심 해제 → 빈손(배정 가능)")
    return state, why


def _wv_wake_log_lines(p):
    """wake_fail.log 끝 200줄 — VERDICT-BATCH-CACHE 가 켜져 있으면 실행 창 안에서 1회만 읽는다."""
    if not _WV_BATCH_ON:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    _t = _WV_WAKE_LOG.get("ts")
    if _t is not None and (time.monotonic() - _t) < _WV_BATCH_WINDOW and _WV_WAKE_LOG.get("lines") is not None:
        return _WV_WAKE_LOG["lines"]
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    _WV_WAKE_LOG["ts"] = time.monotonic()
    _WV_WAKE_LOG["lines"] = lines
    return lines


def wake_fail_recent(worker, ref=None, ttl_min=30):
    """261220-WAKE2: ~/.hermes/state/wake_fail.log 의 최근 깨우기 실패 1건."""
    try:
        ref = ref or now()
        p = STATE_DIR / "wake_fail.log"
        if not p.is_file():
            return None
        last = None
        _sig = None
        if _WV_SLIM_ON:
            try:
                _st = p.stat()
                _sig = (_st.st_mtime_ns, _st.st_size)
                _hit = _WV_WAKE_CACHE.get(worker)
                if _hit is not None and _hit[0] == _sig:
                    last = _hit[1]
            except OSError:
                return None
        if _sig is None or _WV_WAKE_CACHE.get(worker, (None,))[0] != _sig:
            for line in _wv_wake_log_lines(p):
                parts = line.split("\t")
                if len(parts) >= 3 and parts[1] == worker:
                    last = parts
            if _WV_SLIM_ON and _sig is not None:
                if len(_WV_WAKE_CACHE) > 128:
                    _WV_WAKE_CACHE.clear()
                _WV_WAKE_CACHE[worker] = (_sig, last)
        if not last:
            return None
        at = parse_ts(last[0])
        if at is None or (ref - at).total_seconds() > ttl_min * 60:
            return None
        return {"at": at, "reason": last[2]}
    except Exception:
        return None


def judge(worker: str, ref: datetime | None = None) -> dict:
    """조건으로 판정. returns {"state","state_kr","working","reclaim_candidate","basis":{...}}"""
    ref = ref or now()
    st = read_status(worker)
    ticket = held_ticket(worker) or (st.get("ticket") or None)
    act, act_basis = last_activity(worker, ref)
    act_age = (ref - act).total_seconds() / 60.0 if act else None
    # 270102-1330: 잠금 만료 해제의 상태 파일 반영이 같은 판정에 보이도록 먼저 잰다.
    _lg = limit_locked(worker, ref) if LIMIT_GUARD_V1 else {"locked": False}
    d = directive_for(worker)
    is_human = d.get("kind") == "human"
    chg = charge_at(worker, ref)
    # '충전 시간이 지났다': 지시에 적힌 reset_at 이 있으면 그 시각이 지났는지,
    # 없으면 오늘의 충전 시각(키링 00시·피클 04시)을 이미 지났는지로 본다.
    # 주간 한도 일꾼은 시각이 확인되지 않아 자동 전환하지 않는다(None → 안 지남).
    _rst = parse_ts(d.get("reset_at")) if d else None
    if _rst is not None:
        chg_passed, _last = (_rst <= ref), _rst
    elif worker in WEEKLY_WORKERS:
        chg_passed, _last = None, None
    else:
        _hh = CHARGE_HOUR.get(worker, 0)
        _today = ref.replace(hour=_hh, minute=0, second=0, microsecond=0)
        # 261218-RC01 P0-2: 지시가 오늘 충전 시각보다 늦게 왔으면 다음 충전 시각까지 기다린다.
        # (예: 14:28 에 human 으로 찍힌 일꾼을 00:00 이 이미 지났다는 이유만으로 빈손·배정 가능으로 보던 것)
        _dir_at = parse_ts(d.get("at")) if d else None
        if _dir_at is not None and _dir_at >= _today:
            _today = _today + timedelta(days=1)
        chg_passed, _last = (ref >= _today), _today
    chg_txt = _fmt(_last) if (_last is not None) else ""

    # 휴먼 지시보다 최근 활동이 우선이려면, 활동이 지시 '뒤'에 본인이 한 것이어야 한다.
    _dir_at = parse_ts(d.get("at")) if d else None
    _active = act_age is not None and act_age <= ACTIVE_MIN and \
        (not is_human or _dir_at is None or (act is not None and act > _dir_at))
    if _lg.get("locked"):
        try:
            if worker not in _load_locks():
                _cap = ref + timedelta(hours=4); _nr = next_reset_at(worker, ref); _ut = int(_lg.get("until_ts") or 0) or int((min(_nr, _cap) if _nr else _cap).timestamp())
                _lock_record(worker, _ut, why=str(_lg.get("why") or ""), since=str(_lg.get("since") or ""))
        except Exception:
            pass
        # 261221-BN-LIMIT1: 한도초과 잠금은 과거 reset_at 만으로 풀지 않는다.
        #   잠금 시각(updated_at) 뒤에 본인 활동(진행 기록·본인 알림)이 실제로 보이면 그때만 복귀.
        _lock_at = parse_ts(_lg.get("since"))
        if _active and _lock_at is not None and act is not None and act > _lock_at:
            state = "working" if ticket else "idle"
            why = "한도 잠금 시각(%s) 뒤 본인 활동 확인 → 복귀" % _fmt(_lock_at)
        else:
            state = "human"
            why = "한도초과 잠금 유지(오해제 방지) — 해제 예정 %s" % (_lg.get("until") or "")
    elif _active:
        state = "working" if ticket else "idle"
        why = ("마지막 활동 %d분 전(%s)" % (int(act_age), act_basis)) + \
              (" · 휴먼 지시보다 최근 활동 우선" if is_human else "")
    elif is_human and not chg_passed:
        state, why = "human", "지우님 휴먼 지시 · 충전 %s 전" % (_fmt(chg) if chg else "")
    elif stale_ticket_wake_human(worker):
        # 261220-P542: 핑 무응답 기록(TTL 지남)은 하루 잠금이 아니다.
        #   티켓을 아직 쥐고 있으면 회수 후보, 아니면 빈손(배정 가능)으로 되돌린다.
        if ticket:
            state, why = "suspect_no_record", "핑 무응답 %d분 TTL 지남 · 티켓 %s 보유(회수 후보)" % (
                TICKET_WAKE_HUMAN_TTL_MIN, ticket)
        else:
            state, why = "idle", "핑 무응답 기록 %d분 TTL 지남 → 빈손 복귀(하루 잠금 아님)" % TICKET_WAKE_HUMAN_TTL_MIN
    elif is_human and chg_passed:
        if _lg.get("locked"):
            state, why = ("human", "휴먼 지시 + 한도초과 잠금 유지(오해제 방지) — 해제 예정 %s"
                          % (_lg.get("until") or ""))
        else:
            state, why = "idle", "휴먼 지시가 있었지만 충전 시간(%s)이 지나 빈손으로 자동 전환" % chg_txt
    elif ticket:
        state, why = "suspect_no_record", "티켓 %s 보유 · 마지막 활동 30분 초과" % ticket
    elif act_age is not None and act_age > SUSPECT_MIN and chg_passed:
        state, why = "suspect_quiet", "티켓 없음 · 1시간 초과 조용 · 충전 시간 지남"
    else:
        state, why = "resting", "티켓 없음 · 마지막 활동 30분 초과"

    # 261221-AUTO-HEAL1: 유령 quiet / 옛 별칭 human 자동 idle 복구
    # 261230-153 B: enum 정규화 경유 + TTL 만료 유령은 idle 로 소멸 처리
    _norm = normalize_worker_status(
        st.get("status"), st.get("updated_at") or st.get("last_seen"),
        ref=ref, held=bool(ticket))
    if AUTO_HEAL_V1 and not _lg.get("locked"):
        _st = str(st.get("status") or "").strip().lower()
        _held = held_ticket(worker)
        if _norm["expired"] and not _held and not is_human:
            state = "idle"
            why = "상태 파일 TTL 만료(%d분 무갱신, %s→dead) 유령 소멸 → idle" % (
                _norm["age_min"] or 0, _norm["raw"] or "빈값")
        elif _st == "quiet" and not _held:
            _upd = parse_ts(st.get("updated_at") or st.get("last_seen"))
            if _upd is not None and (ref - _upd).total_seconds() / 60.0 >= GHOST_QUIET_MIN:
                state = "idle"
                why = "유령 quiet(진행중 티켓 없음) %d분 경과 → idle 복구" % int((ref - _upd).total_seconds() / 60.0)
        elif state == "human" and is_human and worker in LEGACY_HUMAN_ALIASES:
            _stored = (load_directives() or {}).get(worker) or {}
            _genuine = str(_stored.get("kind") or "").lower() == "human"
            _sreset = parse_ts(_stored.get("reset_at")) if _stored else None
            if (not _genuine) or (_sreset is not None and _sreset <= ref):
                state = "idle"
                why = "옛 별칭 %s 휴먼 고착(저장 지시 없음/기한 지남) → idle 복구" % worker
    # 261227-304 WAKE_MUSE_KEYRING_V1: 쉬는 중 muse*/keyring* 깨우기 + 안전 휴먼 지시(need_human) 복귀.
    state, why = wake_apply(worker, state, why, ticket, is_human, d, bool(_lg.get("locked")))
    # 261228-18 WAKE_IDLE_ALL_V1: 레지스트리 일꾼 전체 유휴 해방(resting·suspect_quiet → idle).
    state, why = wake_idle_apply(worker, state, why, ticket, bool(_lg.get("locked")))
    # 261220-WAKE2: 깨우기 실패 기록이 있고 그 뒤 본인 활동이 없으면 빈손으로 세지 않는다
    _wf = wake_fail_recent(worker, ref)
    if _wf and state == "idle":
        _wf_at = _wf.get("at")
        _wf_rs = str(_wf.get("reason") or "")
        # 261226 kr2: 우리가 안 깨운 것(cooldown_skip)으로 워커를 배정 제외로 굳히지 않는다.
        _wf_cd_skip = (os.environ.get("WAKE_FAIL_COOLDOWN_SKIP_V1", "1") != "0"
                       and "cooldown_skip" in _wf_rs)
        # 261230 WAKE_FAIL_LOCK_HELD_SKIP_V1(기본 ON): 깨우기 순간 잠금 경합(lock_held·nerve_lock_held)은
        #   일꾼 문제가 아니라 일시 경합이라 배정 제외(suspect_quiet)로 굳히지 않는다(skip_unready 완화).
        #   롤백(1초): WAKE_FAIL_LOCK_HELD_SKIP_V1=0 → 예전처럼 lock_held 도 배정 제외.
        _wf_lk_skip = (os.environ.get("WAKE_FAIL_LOCK_HELD_SKIP_V1", "1") != "0"
                       and "lock_held" in _wf_rs)
        if (act is None or (_wf_at is not None and act <= _wf_at)) and not _wf_cd_skip and not _wf_lk_skip:
            state = "suspect_quiet"
            why = "깨우기 실패(%s %s) 뒤 활동 없음 — 못 깨운 담당은 배정 제외" % (
                _wf.get("reason") or "", _fmt(_wf_at) if _wf_at else "")
    # 261228 muse_4: 티켓을 든 일꾼은 빈손(idle)이 아니다. 휴먼 지시 만료
    # 분기가 든 티켓을 무시해 idle/assignable로 만들던 것을 막는다.
    # 임대(lease_until)가 미래면 일하는 중, 지났으면 기록 없음 의심(회수 후보).
    if ticket and state == "idle" and os.getenv("HELD_TICKET_DB_V1", "1").strip() != "0":
        _r = _wv_qdb_row(
            "select lease_until from tickets where status=? and claimed_by=? "
            "order by updated_at desc limit 1",
            ("진행중", worker))
        _lease = parse_ts(_r[0]) if _r else None
        if _lease is not None and _lease > ref:
            state, why = "working", (why + f" · 티켓 {ticket} 보유·임대 {_fmt(_lease)}까지 → 일하는 중")
        else:
            state, why = "suspect_no_record", (why + f" · 티켓 {ticket} 보유·임대 만료/없음 → 회수 후보")
    return {"worker": worker, "state": state, "state_kr": KR.get(state, state),
            "working": state == "working",
            "reclaim_candidate": state == "suspect_no_record" or (state == "human" and bool(ticket)),
            "assignable": state == "idle",
            "basis": {"why": why, "last_activity": iso(act) if act else None,
                      "last_activity_kr": act.strftime("%m-%d %H:%M") if act else "",
                      "activity_basis": act_basis, "ticket": ticket,
                      "human_directive": is_human, "directive_at": d.get("at") or "",
                      "charge_at": _fmt(chg) if chg else "",
                      "charge_last": _fmt(_last) if _last else "", "charge_passed": chg_passed,
                      "status_raw": _norm["raw"], "status_enum": _norm["enum"],
                      "status_expired": _norm["expired"], "status_age_min": _norm["age_min"]},
            "measured_at": iso(ref)}


def all_verdicts(ref: datetime | None = None) -> dict:
    out = {}
    try:
        names = sorted(set(ROSTER) | {p.stem for p in STATUS_DIR.glob("*.json") if not p.stem.startswith("_")})
    except Exception:
        names = []
    for w in names:
        try:
            out[w] = judge(w, ref)
        except Exception as exc:
            out[w] = {"worker": w, "state": "unknown", "state_kr": "미확인",
                      "working": False, "reclaim_candidate": False,
                      "basis": {"why": "판정 오류: %s" % str(exc)[:80]}}
    return out



def _selftest() -> int:
    """임시 폴더로 판정 규칙 시험 (실제 상태 파일은 안 건드림)."""
    global STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH
    import tempfile
    ok = True
    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond
    keep = (STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH)
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        STATUS_DIR = base / "worker_status"; STATUS_DIR.mkdir()
        STATE_DIR = base / "state"; STATE_DIR.mkdir()
        DIRECTIVES = STATE_DIR / "worker_directives.json"
        QUEUE_ROOT = base / "queue"
        (QUEUE_ROOT / "진행중" / "keyring_1").mkdir(parents=True)
        EVENTS_PATH = base / "events.jsonl"; EVENTS_PATH.write_text("", encoding="utf-8")
        ref = datetime(2026, 12, 17, 12, 0, tzinfo=KST)
        # 261227-304: 기존 규칙 시험은 깨우기 보정 OFF 로 돌리고, 19)에서 ON/OFF 를 따로 검사한다.
        _wake_env_keep = os.environ.get("WAKE_MUSE_KEYRING_V1")
        os.environ["WAKE_MUSE_KEYRING_V1"] = "0"
        # 261228-18: 기존 규칙 시험(1~18)은 일반 유휴 해방 OFF 로 돌린다(19)·20에서 따로 검사).
        _wake_all_keep0 = os.environ.get("WAKE_IDLE_ALL_V1")
        os.environ["WAKE_IDLE_ALL_V1"] = "0"
        def put(w, status, upd, reset=None, ticket=None):
            (STATUS_DIR / (w + ".json")).write_text(json.dumps({
                "worker": w, "status": status, "ticket": ticket, "reset_at": reset,
                "updated_at": upd, "last_seen": upd, "source": "watcher", "note": ""},
                ensure_ascii=False), encoding="utf-8")
        # 1) 키링1 사례: 자정 지난 휴먼 + 활동 없음 → 빈손(자동 전환)
        put("keyring_1", "human", "2026-12-16T23:00:00+09:00", "2026-12-17 00:00")
        v = judge("keyring_1", ref)
        check("자정 지난 휴먼 → 빈손 자동 전환", v["state"] == "idle")
        # 2) 휴먼 + 충전 전 → 휴먼 유지
        put("keyring_1", "human", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("keyring_1", ref)
        check("충전 전 휴먼 → 휴먼 유지", v["state"] == "human")
        # 3) 휴먼 지시여도 최근 활동(30분 내) → 일하는 중(티켓) 또는 빈손
        (QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md").write_text("x", encoding="utf-8")
        os.utime(QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md",
                 (ref.timestamp() - 300, ref.timestamp() - 300))
        v = judge("keyring_1", ref)
        check("휴먼 지시보다 최근 활동 우선 → 일하는 중", v["state"] == "working" and v["basis"]["ticket"] == "261217-1")
        # 4) 티켓 들고 30분 넘음 → 기록 없음 의심(회수 후보)
        os.utime(QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md",
                 (ref.timestamp() - 2400, ref.timestamp() - 2400))
        put("keyring_1", "working", "2026-12-16T19:00:00+09:00", None, "261217-1")
        v = judge("keyring_1", ref)
        check("티켓 보유 + 40분 조용 → 기록 없음 의심", v["state"] == "suspect_no_record" and v["reclaim_candidate"])
        # 5) 티켓 없음 + 40분 조용 + 충전 전 → 쉬는 중
        (QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md").unlink()
        put("keyring_2", "idle", "2026-12-17T11:20:00+09:00")
        v = judge("keyring_2", ref)
        check("티켓 없음 · 40분 조용 · 충전 전 → 쉬는 중", v["state"] == "resting")
        # 6) 티켓 없음 + 70분 조용 + 충전 지남 → 조용함 의심
        put("keyring_3", "idle", "2026-12-16T22:00:00+09:00")
        (STATE_DIR / "agent_state.json").write_text(json.dumps({"agents": {
            "keyring_3": {"state": "idle", "last_seen": "2026-12-17T10:50:00+09:00"}}}), encoding="utf-8")
        v = judge("keyring_3", ref)
        check("티켓 없음 · 70분 조용 · 충전 지남 → 조용함 의심", v["state"] == "suspect_quiet")
        # 7) 지시 저장: return 은 지시를 지운다
        set_directive("keyring_1", "human", "2026-12-18 00:00", "한도 95%")
        check("지시 저장 → human", directive_for("keyring_1").get("kind") == "human")
        set_directive("keyring_1", "return")
        check("복귀 지시 → 지시 지움", directive_for("keyring_1") == {})
        # 8) 개선3: 피클3 충전은 04시(00시 아님), 뮤즈3·큐잉3는 주간
        check("피클3 충전 04시", CHARGE_HOUR.get("pickle_3") == 4 and CHARGE_HOUR.get("pickle_4") == 4)
        check("뮤즈3·큐잉3 주간", "muse_3" in WEEKLY_WORKERS and "queuing_3" in WEEKLY_WORKERS)
        # 9) 휴먼 지시 뒤 선점 알림만으로는 복귀가 아니다
        put("gemini_auto", "human", "2026-12-17T11:50:00+09:00", "2026-12-17 20:00")
        EVENTS_PATH.write_text(json.dumps({"source": "gemini_auto", "status": "running",
            "task": "261217-123 선점: 진행중/gemini_auto 이동 완료",
            "ts": "2026-12-17T11:55:00+09:00"}, ensure_ascii=False) + "\n", encoding="utf-8")
        v = judge("gemini_auto", ref)
        check("휴먼 뒤 선점 알림만 → 휴먼 유지", v["state"] == "human" and not v["assignable"])
        # 10) 휴먼 지시 뒤 본인 진행 알림이면 일할 수 있다
        EVENTS_PATH.write_text(json.dumps({"source": "gemini_auto", "status": "doing",
            "task": "[261217-123] 진행: 확인 중", "ts": "2026-12-17T11:55:00+09:00"},
            ensure_ascii=False) + "\n", encoding="utf-8")
        v = judge("gemini_auto", ref)
        check("휴먼 뒤 본인 진행 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        # 11) SL06 같은 번호도 든 티켓으로 본다
        (QUEUE_ROOT / "진행중" / "gemini_auto").mkdir(parents=True, exist_ok=True)
        (QUEUE_ROOT / "진행중" / "gemini_auto" / "261217-SL06_x.md").write_text("x", encoding="utf-8")
        check("SL06 든 티켓 인식", held_ticket("gemini_auto") == "261217-SL06")
        # 12) 261221-BN-LIMIT1: 한도 상태는 지난 reset_at 만으로 idle 이 되지 않는다
        (QUEUE_ROOT / "진행중" / "gemini_auto" / "261217-SL06_x.md").unlink()
        put("keyring_1", "limit", "2026-12-16T23:00:00+09:00", "2026-12-17 00:00")
        v = judge("keyring_1", ref)
        check("한도 상태 · 지난 reset_at → 오해제 안 됨", v["state"] == "human" and not v["assignable"])
        # 13) 프로브 성공 증거가 있으면 푼다
        (STATUS_DIR / "keyring_1.json").write_text(json.dumps({
            "worker": "keyring_1", "status": "limit", "limit_probe_ok": True,
            "updated_at": "2026-12-16T23:00:00+09:00"}, ensure_ascii=False), encoding="utf-8")
        v = judge("keyring_1", ref)
        check("limit_probe_ok → 잠금 해제", v["state"] != "human")
        # 14) human 지시 + status limit 도 오해제 안 됨
        put("keyring_1", "limit", "2026-12-16T23:00:00+09:00", "2026-12-17 00:00")
        set_directive("keyring_1", "human", "2026-12-17 00:00", "한도 소진")
        v = judge("keyring_1", ref)
        check("한도 상태 + human 지시 → 잠금 유지", v["state"] == "human")
        set_directive("keyring_1", "return")
        # 14b) 270102-1330: 잠금 기록 기한 만료 + watcher 복사본(reset_at 미래·노트 표식)
        #      이어도 재잠금하지 않고 해제한다. 만료 전 잠금은 계속 막는다(반례).
        (STATUS_DIR / "keyring_1.json").write_text(json.dumps({
            "worker": "keyring_1", "status": "human", "reset_at": "2026-12-18 00:00",
            "updated_at": "2026-12-17T11:50:00+09:00", "source": "watcher",
            "note": "worker_verdict human: 한도초과 잠금 유지(오해제 방지) — 해제 예정 2026-12-17 11:57"},
            ensure_ascii=False), encoding="utf-8")
        _save_locks({"keyring_1": {"until_ts": int(ref.timestamp()) + 3600,
                     "since": "2026-12-17T07:57:00+09:00", "strikes": 1, "why": "x"}})
        v = judge("keyring_1", ref)
        check("만료 전 잠금 기록 → 휴먼 유지", v["state"] == "human" and not v["assignable"])
        _save_locks({"keyring_1": {"until_ts": int(ref.timestamp()) - 180,
                     "since": "2026-12-17T07:57:00+09:00", "strikes": 1, "why": "x"}})
        v = judge("keyring_1", ref)
        check("잠금 기한 만료 + reset_at 미래 복사본 → 재잠금 없이 해제",
              v["state"] != "human" and "keyring_1" not in _load_locks()
              and bool(read_status("keyring_1").get("limit_cleared_at")))
        _lock_record("keyring_1", int(ref.timestamp()) + 3600, why="x",
                     since="2026-12-17T07:57:00+09:00")
        check("잠금 기록 since 원본 보존", _load_locks()["keyring_1"]["since"] == "2026-12-17T07:57:00+09:00")
        _drop_lock_record("keyring_1")
        # 15) 서킷브레이커: 30분 → 2시간 → 4시간 상한
        r1 = note_limit_hit("keyring_1", "429 rate limit", ref=ref, notify=False)
        check("재잠금 1회 30분", r1["strikes"] == 1 and r1["until_ts"] - int(ref.timestamp()) == 1800)
        r2 = note_limit_hit("keyring_1", "quota", ref=ref, notify=False)
        check("재잠금 2회 2시간", r2["strikes"] == 2 and r2["until_ts"] - int(ref.timestamp()) == 7200)
        r3 = note_limit_hit("keyring_1", "한도 초과", ref=ref, notify=False)
        check("재잠금 3회 4시간 상한", r3["strikes"] == 3 and r3["until_ts"] - int(ref.timestamp()) == 14400)
        r4 = note_limit_hit("keyring_1", "한도 재초과", ref=ref, notify=False)
        check("재잠금 4회도 4시간 상한 유지", r4["strikes"] == 4 and r4["until_ts"] - int(ref.timestamp()) == 14400)
        # 16) 프로브 통과 시 limit_locks 자동 해제 + 30분 1건 제한
        pr1 = probe_limit_recovery("keyring_1", probe_ok=True, evidence="selftest ok", ref=ref, notify=False)
        check("프로브 통과 → limit_locks 자동 해제", pr1.get("cleared") is True and "keyring_1" not in _load_locks())
        pr2 = probe_limit_recovery("keyring_1", probe_ok=True, evidence="dup", ref=ref + timedelta(minutes=5), notify=False)
        check("30분 내 재프로브 차단", pr2.get("rate_limited") is True)
        pr3 = probe_limit_recovery("keyring_1", probe_ok=True, evidence="after 30m", ref=ref + timedelta(minutes=31), notify=False)
        check("30분 경과 후 프로브 허용", pr3.get("cleared") is True)
        # 17) 로그 글에 한도오류가 없으면 안 잠근다 (스크립트명·설계 문구·단순 숫자 오탐 방지 포함)
        check("한도문구 없음 → 재잠금 안 함", relock_if_limit_text("keyring_1", "정상 동작", ref=ref, notify=False) is None)
        check("스크립트명 llm_quota_scan.py → 재잠금 안 함", relock_if_limit_text("keyring_1", "파일 확인: llm_quota_scan.py", ref=ref, notify=False) is None)
        check("설계 문구 rate_limit·quota → 재잠금 안 함", relock_if_limit_text("keyring_1", "rate_limit 설계 문구 및 quota 오탐 방지", ref=ref, notify=False) is None)
        check("단순 숫자 429 → 재잠금 안 함", relock_if_limit_text("keyring_1", "line 429 수정", ref=ref, notify=False) is None)
        check("실제 insufficient_quota → 재잠금 함", relock_if_limit_text("keyring_1", "error: insufficient_quota", ref=ref, notify=False) is not None)
        # 18) LIMIT_GUARD_V1=0 이면 옛 판정(idle)
        global LIMIT_GUARD_V1
        put("keyring_1", "limit", "2026-12-16T23:00:00+09:00", "2026-12-17 00:00")
        LIMIT_GUARD_V1 = 0
        v = judge("keyring_1", ref)
        LIMIT_GUARD_V1 = 1
        check("LIMIT_GUARD_V1=0 → OFF(옛 판정)", v["state"] != "human")
        # 19) 261227-304 WAKE_MUSE_KEYRING_V1: 쉬는 중 muse*/keyring* 깨우기 + 안전 휴먼 지시 해제
        # 261228-18: 이 기존 시험은 일반 해방(WAKE_IDLE_ALL_V1)을 끄고 예전 범위 그대로 검사한다.
        _wake_all_keep = os.environ.get("WAKE_IDLE_ALL_V1")
        os.environ["WAKE_IDLE_ALL_V1"] = "0"
        os.environ["WAKE_MUSE_KEYRING_V1"] = "1"
        put("muse_2", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("muse_2", ref)
        check("flag ON: resting muse_2 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        put("keyring_2", "idle", "2026-12-17T11:20:00+09:00")
        v = judge("keyring_2", ref)
        check("flag ON: resting keyring_2 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        put("pickle_2", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("pickle_2", ref)
        check("flag ON: 대상 아닌 pickle_2 는 resting 유지", v["state"] == "resting" and not v["assignable"])
        (STATUS_DIR / "gemini_agent.json").write_text(json.dumps({
            "worker": "gemini_agent", "status": "resting", "role": "design_only",
            "updated_at": "2026-12-17T10:40:00+09:00"}, ensure_ascii=False), encoding="utf-8")
        v = judge("gemini_agent", ref)
        check("flag ON: gemini_agent(design_only) 는 대상 아님", v["state"] == "resting")
        set_directive("muse_4", "human", "2026-12-18 00:00", "지시 쉬는 중")
        put("muse_4", "human", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("muse_4", ref)
        check("flag ON: 안전 휴먼 지시 → 해제(빈손)", v["state"] == "idle" and v["assignable"])
        set_directive("keyring_4", "human", "2026-12-18 00:00", "시크릿/OAuth 정리 대기")
        put("keyring_4", "human", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("keyring_4", ref)
        check("flag ON: 시크릿/OAuth 휴먼 지시는 유지", v["state"] == "human" and not v["assignable"])
        set_directive("muse_4", "return"); set_directive("keyring_4", "return")
        put("muse_3", "limit", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("muse_3", ref)
        check("flag ON: 한도 잠금은 유지(human)", v["state"] == "human" and not v["assignable"])
        os.environ["WAKE_MUSE_KEYRING_V1"] = "0"
        put("muse_2", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("muse_2", ref)
        check("flag OFF: resting muse_2 유지(롤백)", v["state"] == "resting" and not v["assignable"])
        if _wake_env_keep is None:
            os.environ.pop("WAKE_MUSE_KEYRING_V1", None)
        else:
            os.environ["WAKE_MUSE_KEYRING_V1"] = _wake_env_keep
        # 20) 261228-18 WAKE_IDLE_ALL_V1: 레지스트리 일꾼 전체로 유휴(resting·suspect_quiet) 해방
        os.environ["WAKE_IDLE_ALL_V1"] = "1"
        os.environ.pop("WAKE_MUSE_KEYRING_V1", None)
        put("codex_auto", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("codex_auto", ref)
        check("ALL ON: resting codex_auto → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        put("codex_auto_3", "idle", "2026-12-16T22:00:00+09:00")
        (STATE_DIR / "agent_state.json").write_text(json.dumps({"agents": {
            "codex_auto_3": {"state": "idle", "last_seen": "2026-12-17T10:50:00+09:00"}}}), encoding="utf-8")
        v = judge("codex_auto_3", ref)
        check("ALL ON: suspect_quiet codex_auto_3 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        put("hermes_2", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("hermes_2", ref)
        check("ALL ON: resting hermes_2 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        put("queuing_3", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("queuing_3", ref)
        check("ALL ON: resting queuing_3 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        (STATUS_DIR / "nvidia_team.json").write_text(json.dumps({
            "worker": "nvidia_team", "status": "resting", "restrictions": ["본티켓 선점 금지"],
            "updated_at": "2026-12-17T10:40:00+09:00"}, ensure_ascii=False), encoding="utf-8")
        v = judge("nvidia_team", ref)
        check("ALL ON: nvidia_team(선작업 전용) 은 대상 아님", v["state"] == "resting")
        (STATUS_DIR / "openrouter_team.json").write_text(json.dumps({
            "worker": "openrouter_team", "status": "resting", "restrictions": ["본티켓 선점 금지"],
            "updated_at": "2026-12-17T10:40:00+09:00"}, ensure_ascii=False), encoding="utf-8")
        v = judge("openrouter_team", ref)
        check("ALL ON: openrouter_team(선작업 전용) 은 대상 아님", v["state"] == "resting")
        (STATUS_DIR / "coord_duty.json").write_text(json.dumps({
            "worker": "coord_duty", "status": "resting",
            "updated_at": "2026-12-17T10:40:00+09:00"}, ensure_ascii=False), encoding="utf-8")
        v = judge("coord_duty", ref)
        check("ALL ON: coord_duty(레지스트리 밖) 은 대상 아님", v["state"] == "resting")
        (QUEUE_ROOT / "진행중" / "codex_auto_2").mkdir(parents=True, exist_ok=True)
        _tk2 = QUEUE_ROOT / "진행중" / "codex_auto_2" / "261217-X1_x.md"
        _tk2.write_text("x", encoding="utf-8")
        os.utime(_tk2, (ref.timestamp() - 2400, ref.timestamp() - 2400))
        v = judge("codex_auto_2", ref)
        check("ALL ON: 티켓 보유·40분 조용 → 기록 없음 의심 유지(회수 대상은 안 깨움)",
              v["state"] == "suspect_no_record" and not v["assignable"])
        _tk2.unlink()
        put("codex_auto_2", "limit", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("codex_auto_2", ref)
        check("ALL ON: 한도 잠금은 유지(human)", v["state"] == "human" and not v["assignable"])
        os.environ["WAKE_IDLE_ALL_V1"] = "0"
        put("codex_auto", "resting", "2026-12-17T10:40:00+09:00")
        v = judge("codex_auto", ref)
        check("ALL OFF: resting codex_auto 유지(롤백)", v["state"] == "resting" and not v["assignable"])
        if _wake_all_keep0 is None:
            os.environ.pop("WAKE_IDLE_ALL_V1", None)
        else:
            os.environ["WAKE_IDLE_ALL_V1"] = _wake_all_keep0
        # 261230-153 B·C 합성 시험: enum 정규화·TTL 유령 소멸·단일 API
        _n = normalize_worker_status("active", "2026-12-17T11:50:00+09:00", ref=ref)
        check("153 enum active→working", _n["enum"] == "working" and not _n["expired"])
        _n = normalize_worker_status("quiet", "2026-12-17T11:50:00+09:00", ref=ref)
        check("153 enum quiet→waiting", _n["enum"] == "waiting")
        _n = normalize_worker_status("resting", "2026-12-15T11:50:00+09:00", ref=ref)
        check("153 TTL 만료 resting→dead 유령 소멸", _n["enum"] == "dead" and _n["expired"])
        _n = normalize_worker_status("working", "2026-12-15T11:50:00+09:00", ref=ref, held=True)
        check("153 티켓 보유 working 은 TTL 로 안 지움", _n["enum"] == "working" and not _n["expired"])
        _n = normalize_worker_status("limit", "2026-12-15T11:50:00+09:00", ref=ref)
        check("153 limit 은 TTL 로 안 지움", _n["enum"] == "limit" and not _n["expired"])
        _n = normalize_worker_status("모르는어휘", "2026-12-17T11:50:00+09:00", ref=ref)
        check("153 모르는 어휘→dead", _n["enum"] == "dead")
        put("ghost153", "resting", "2026-12-15T11:50:00+09:00")
        v = judge("ghost153", ref)
        check("153 judge TTL 유령→idle+basis enum",
              v["state"] == "idle" and v["basis"]["status_enum"] == "dead"
              and v["basis"]["status_expired"])
        _se = status_enum("ghost153", ref)
        check("153 status_enum 단일 API", _se["enum"] == "dead" and _se["verdict_state"] == "idle")
    STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH = keep
    print("SELF-TEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="일꾼 상태 조건 판정 (261217-119)")
    sub = ap.add_subparsers(dest="cmd")
    p_set = sub.add_parser("set", help="지우님 지시를 저장: set <who> human|return [--reset-at] [--note]")
    p_set.add_argument("who")
    p_set.add_argument("kind", choices=["human", "return", "charge"])
    p_set.add_argument("--reset-at", default=None)
    p_set.add_argument("--note", default="")
    p_show = sub.add_parser("show", help="조건 판정 결과 출력")
    p_show.add_argument("who", nargs="*")  # 261221-405: verify_cmd 의 다중 이름 허용
    p_show.add_argument("--json", action="store_true")
    sub.add_parser("selftest", help="규칙 시험")
    p_lh = sub.add_parser("limit-hit", help="한도 오류 재잠금(서킷브레이커): limit-hit <who> [--text 글]")
    p_lh.add_argument("who")
    p_lh.add_argument("--text", default="")
    p_lh.add_argument("--no-notify", action="store_true")
    p_lc = sub.add_parser("limit-state", help="한도 잠금 상태 보기: limit-state <who>")
    p_lc.add_argument("who")
    p_pr = sub.add_parser("probe-limit", help="30분 1건 한도 회복 프로브: probe-limit [<who>] [--ok|--fail]")
    p_pr.add_argument("who", nargs="?", default=None)
    p_pr.add_argument("--ok", dest="probe_ok", action="store_const", const=True, default=None)
    p_pr.add_argument("--fail", dest="probe_ok", action="store_const", const=False)
    p_pr.add_argument("--evidence", default="")
    p_pr.add_argument("--no-notify", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return _selftest()
    if a.cmd == "probe-limit":
        print(json.dumps(probe_limit_recovery(a.who, probe_ok=a.probe_ok, evidence=a.evidence,
                                              notify=not a.no_notify), ensure_ascii=False))
        return 0
    if a.cmd == "limit-hit":
        txt = a.text or "한도 초과(수동 기록)"
        print(json.dumps(note_limit_hit(a.who, txt, notify=not a.no_notify),
                         ensure_ascii=False))
        return 0
    if a.cmd == "limit-state":
        print(json.dumps(limit_locked(a.who), ensure_ascii=False))
        return 0
    if a.cmd == "set":
        rec = set_directive(a.who, a.kind, a.reset_at, a.note)
        print(json.dumps(rec, ensure_ascii=False))
        return 0
    if a.cmd == "show":
        if len(a.who) == 1:
            v = judge(a.who[0])
            print(json.dumps(v, ensure_ascii=False, indent=1))
        elif a.who:
            print(json.dumps({w: judge(w) for w in a.who}, ensure_ascii=False, indent=1))
        else:
            vv = all_verdicts()
            if a.json:
                print(json.dumps(vv, ensure_ascii=False, indent=1))
            else:
                for w, v in vv.items():
                    print("%-12s %-8s %s" % (w, v["state_kr"], v["basis"].get("why", "")))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys
    sys.exit(_main())
