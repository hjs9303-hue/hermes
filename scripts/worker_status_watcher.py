#!/usr/bin/env python3
"""worker_status_watcher.py — 일꾼 상태 파일 감시자 (LLM 안 씀, 한도에 안 걸림).

5분마다 타이머로 돎. 일꾼의 기록(로그)·대기열·알림 기록을 읽고
상태 파일(/home/fred9303/.hermes/worker_status/<일꾼>.json)을 씀.

하는 일
  - 로그·알림 기록에 한도 오류(429, rate limit, quota, 한도 초과)가 보이면
    일꾼 대신 "limit_waiting"(쉬는 중, HH:MM 초기화)을 적음.
    (키링·피클은 로그가 없어서 알림 기록으로 봄. 2026-12-12 추가.)
  - 상태가 "near_limit"(95% 경고)인데 조용해지면 한도 꽉 찬 걸로 보고
    "limit_waiting"으로 올림. (한도 오류 기록이 없어도.)
  - 초기화 시간이 지났는데도 조용하면 "quiet"(조용함, 원인 모름)으로 바꿈.
  - 대기열에서 티켓을 들고 있으면 "working"(일하는 중)에 티켓 번호를 적음.
    (티켓을 들고 있는데 "idle"로 적혀 있으면 고침. 새 파일이어도 고침.)
  - 일꾼이 /events 알림을 보내면 그걸로 상태를 적음.
    "doing"/"running"이면 "working"(뭘 하는지 적음),
    "done"이면 "idle"(뭘 끝냈는지 적음).
  - 실제 활동(진행 기록·최근 알림·완료)이 보이면 "working"으로 적음 (261214-07).
  - 기록 없이 60분 넘게 조용하면 "resting"(쉬는 중)으로 적음 — 감독관이 안 넘김.
  - 그 사이(30~60분)면 "quiet"(조용함, 원인 모름)으로 적음. "idle"로 지어내지 않음.
    (활동은 있는데 뭘 하는지 모르면 quiet. 티켓도 없고 알림도
    분명하지 않으면 quiet.)
  - 완료함도 봄 (2026-12-12 추가). 티켓이 완료함에 들어가면 그 일꾼은
    "idle"(대기 중)로 바꿈. 알림이 없어도 됨. (키링 AP078이 완료함에
    들어갔는데 알림이 없어서 "quiet"으로 보인 문제 때문에.)
    들고 있던 티켓이 완료함에 있으면 무조건 idle. 상태 파일이
    10분 넘게 안 바뀌었거나 현재 "quiet"이면, 완료함에서 그 일꾼이
    60분 안에 끝낸 티켓이 있으면 idle로 정함. (모름으로 두지 않음.)
    completed_by를 먼저 보고, 없으면 claimed_by를 봄. owner는
    "any"일 수 있어서 안 씀. 끝낸 시간은 completed_at이 있으면
    그걸 쓰고, 없으면 파일 바뀐 시간을 씀.
  - 새 상태 파일(30분 안)이 있으면 건드리지 않음.
    (단, 티켓을 들고 있는데 "idle"이면 고침. 한도로 쉬는 중 /
    곧 쉬어요 상태는 초기화 시간이 안 지났으면 오래돼도 믿고
    건드리지 않음. 쉬는 중에는 조용한 게 정상이니까.)
  - 로그를 못 읽는 일꾼(키링·피클)은 대기열·알림 기록으로 활동만 보고
    상태를 정함. 원인을 지어내지 않음.

상태 파일 형식: {"worker", "status", "ticket", "reset_at",
  "updated_at", "last_seen", "source", "note"}
  status: working(일하는 중) / idle(대기 중) / near_limit(곧 쉬어요, 한도 95%)
          / limit_waiting(쉬는 중, 한도) / quiet(조용함, 원인 모름) / error(오류)
  reset_at: "YYYY-MM-DD HH:MM" (다음 초기화 시간). 없으면 null.
  source: worker(일꾼이 씀, 보조) / wrapper(껍데기가 씀) / watcher(감시자가 씀)

알려진 초기화 시간 (지우님, 2026-12-12): 키링 매일 밤 0시, 피클 매일 새벽 4시.
키링2·피클2 초기화 시간은 아직 모름 (미확인) — 임시로 다음 자정을 씀.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
STATUS_DIR = HOME / ".hermes" / "worker_status"
LIMIT_LOCKS_PATH = HOME / ".hermes" / "state" / "limit_locks.json"
LOG_PATH = HOME / ".hermes" / "logs" / "worker_status_watcher.log"
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
COMPLETED_DIR = QUEUE_ROOT / "완료"
EVENTS_PATH = Path("/home/fred9303/.hermes/state/events.jsonl")


def _resolve_events_path():
    """261224 AI협업 점검: 로컬 events.jsonl 이 빈 파일이면 SSOT(NAS) events_file 을 읽는다."""
    loc = Path("/home/fred9303/.hermes/state/events.jsonl")
    try:
        if loc.exists() and loc.stat().st_size > 0:
            return loc
    except OSError:
        pass
    try:
        import json as _j
        _p = _j.loads((HOME / ".hermes/config/system_ssot.json").read_text(encoding="utf-8")).get("events_file")
        if _p and Path(_p).exists():
            return Path(_p)
    except Exception:
        pass
    return Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")


EVENTS_PATH = _resolve_events_path()
KST = timezone(timedelta(hours=9))

STALE_MIN = 30        # 상태 파일·활동이 이보다 오래되면 "오래됨"으로 봄
REST_MIN = 60         # 기록 없이 이만큼(분) 조용하면 resting(쉬는 중)으로 봄 (261214-07)
QUIET_MIN = 15        # near_limit 뒤 이만큼 조용하면 한도 꽉 찬 걸로 봄
COMPLETED_IDLE_MIN = 10   # 상태 파일이 이보다 오래 안 바뀌면 완료함으로 상태를 정함
COMPLETED_WINDOW_MIN = 60 # 완료함에서 이 안에 끝낸 티켓만 idle 근거로 씀
COMPLETED_SCAN_MIN = 120  # 완료함 파일을 읽을 때 이 안에 바뀐 파일만 봄 (읽기 양 줄이기)
SELF_EVENT_MAX_MIN = 180  # 261216-292: 본인 알림이 이만큼 없으면 티켓만 들고 있어도 살아 있다고 보지 않음
SELF_EVENT_CHECK_WORKERS = frozenset({"pickle_3", "pickle_4", "keyring_3", "keyring_4"})
# 261216-292 대상 네 명만 본다. 큐잉(queing)처럼 알림 기록을 남기지 않는 일꾼에게
# 같은 규칙을 모두에게 걸면 살아 있는데도 '조용함'으로 잘못 적혀 배정이 끊긴다.

# 일꾼별 로그 (없으면 None — 대기열·알림 기록으로 활동만 봄)
WORKERS = {
    "hermes": HOME / ".hermes" / "logs" / "hermes_backlog_worker.log",
    "hermes_2": None,
    "keyring": None,
    "pickle": None,
    "keyring_2": None,
    "pickle_2": None,
    "keyring_3": None,
    "keyring_4": None,   # 261214-07: 목록에 없어 상태 파일이 낡은 채로 남았다
    "keyring_5": None,
    "pickle_3": None,
    "pickle_4": None,
    "queing": None,
    "queing": None,
    "queing_2": None,
    "muse": None,
    "muse_2": None,
    "muse_3": None,       # 개선3: 상태 파일 없이 활동하던 식구도 감시 대상
    "queuing_3": None,
    "gemini_agent": None,
    "gemini_auto": None,
    "gemini_auto_2": None,
}
# 261227 BOOST_QUOTA_ORDER_V1: 전 워커 한도 감지 대상 확장(롤백 BOOST_QUOTA_ORDER_V1=0 → 목록 그대로)
if os.environ.get("BOOST_QUOTA_ORDER_V1", "1").strip() != "0":
    WORKERS.update({"muse_4": None, "gemini_web": None,
                    "codex_auto": None, "codex_auto_2": None, "codex_auto_3": None})
# 일꾼별 기본 초기화 시각 (키링 0시·피클 4시는 지우님이 알려준 것, 2026-12-12)
# 개선3: 피클은 전부 04시, 키링은 전부 00시 (뮤즈·큐잉 주간·제미나이는 지시 시각 우선)
RESET_HOUR = {"keyring": 0, "pickle": 4, "keyring_2": 0, "pickle_2": 4, "hermes": 0,
            "hermes_2": 0, "keyring_3": 0, "keyring_4": 0, "keyring_5": 0,
            "pickle_3": 4, "pickle_4": 4,
            "queing": 0, "queing_2": 0, "queuing_3": 0, "muse": 0, "muse_2": 0, "muse_3": 0, "muse_4": 0}

# 261227 BOOST_QUOTA_ORDER_V1 (롤백: BOOST_QUOTA_ORDER_V1=0 → 예전처럼 limit_locks.json 에 아무것도 쓰지 않음)
#   전 워커 한도 자동 휴먼: 실제 한도 에러 신호(429/quota/usage limit/본인 보고)가 들어왔을 때만
#   limit_locks.json 에 충전 주기별 쿨다운으로 잠근다. 기존 스키마({until_ts,since,strikes,why}) 보존.
#   안전 가드:
#     - near_limit 추측·시간 경과만으로는 절대 잠그지 않는다(호출부가 limit_hit != None 확인).
#     - 이미 정상 진행 신호(심박·최근 활동)가 있는 진행중 티켓(활성 lease)은 시간만으로
#       뺏거나 강제 해제하지 않는다 — 이 잠금은 '새 배정·선점'만 막고 티켓 파일은 건드리지 않는다.
BOOST_QUOTA_ORDER_TIERS = (
    ("hermes", "free"),
    ("gemini_auto", "5h"),
    ("keyring", "daily"),
    ("muse", "weekly"),
    ("queing", "weekly"),
    ("queuing_3", "weekly"),
    ("codex_auto", "unlimited"),
)


def _boost_quota_order_on() -> bool:
    return os.environ.get("BOOST_QUOTA_ORDER_V1", "1").strip() != "0"


def quota_cycle(worker: str) -> str:
    """일꾼별 충전 주기 이름(5h/daily/weekly/unlimited/free/default)."""
    a = str(worker or "").strip().lower()
    if a == "queuing_3":
        return "weekly"
    for _p, _c in BOOST_QUOTA_ORDER_TIERS:
        if a == _p or a.startswith(_p + "_"):
            return _c
    if a.startswith("gemini"):      # gemini_agent·gemini_web(설계 전용)도 제미나이 5시간 주기
        return "5h"
    return "default"


def quota_cooldown_sec(worker: str, ref: datetime | None = None, line: str = "") -> int:
    """충전 주기별 기본 쿨다운(초).
    5h(제미나이)        : 1시간 ~ 리셋시각(상한 5시간) — 리셋 글자 없으면 1시간
    daily(키링)         : 다음 자정(00시 충전)이 6시간 안이면 그 시각, 아니면 6시간
    weekly(뮤즈·큐잉)    : 12시간(감지 시각 기준, 글자에 더 짧은 리셋시각이 있으면 그 시각)
    unlimited(코덱스)   : 30분(기존 gemini_worker_2 동작 유지)
    free(헤르메스)·그밖 : 1시간
    """
    ref = ref or now()
    a = str(worker or "").strip().lower()
    dur = None
    try:
        _d = reset_from_duration(line or "")
        if _d:
            _dt = parse_ts(_d)
            if _dt is not None:
                dur = (_dt - ref).total_seconds()
    except Exception:
        dur = None
    cycle = quota_cycle(a)
    if cycle == "5h":
        base = 3600
        if dur is not None and dur > 0:
            base = min(max(dur, 3600), 5 * 3600)
        return int(base)
    if cycle == "daily":
        base = 6 * 3600
        try:
            nr = parse_ts(next_reset(a, ref))
            if nr is not None:
                delta = (nr - ref).total_seconds()
                if 0 < delta < 6 * 3600:
                    base = delta
        except Exception:
            pass
        if dur is not None and dur > 0:
            base = min(max(dur, 60), 6 * 3600)
        return int(base)
    if cycle == "weekly":
        base = 12 * 3600
        if dur is not None and dur > 0:
            base = min(dur, 12 * 3600)
        return int(base)
    if cycle == "unlimited":
        base = 1800
        if dur is not None and dur > 0:
            base = min(dur, 1800)
        return int(base)
    base = 3600
    if dur is not None and dur > 0:
        base = min(dur, 3600)
    return int(base)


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


def _boost_write_limit_lock(worker: str, line: str = "", ref: datetime | None = None) -> dict | None:
    """실제 한도 에러 신호가 있을 때만 limit_locks.json 에 잠금 1건을 적는다(기존 항목·스키마 보존).
    261227 LIMIT_LOCKS_FLOCK_V1: 공통 flock(limit_locks.json.flock) 안에서 read-modify-write 후
    tmp fsync → os.replace → dir fsync. 티켓(활성 lease)은 절대 건드리지 않는다 — 새 배정·선점만 막는다."""
    if not _boost_quota_order_on():
        return None
    ref = ref or now()
    cd = quota_cooldown_sec(worker, ref, line)
    until_ts = int(ref.timestamp()) + int(cd)
    path = LIMIT_LOCKS_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _limit_locks_guard(path):
            d = {}
            try:
                if path.is_file():
                    _loaded = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(_loaded, dict):
                        d = _loaded
            except Exception:
                d = {}
            prev = d.get(worker) if isinstance(d.get(worker), dict) else {}
            try:
                prev_until = float(prev.get("until_ts") or 0)
            except Exception:
                prev_until = 0.0
            active_prev = prev_until > ref.timestamp()
            since = (prev.get("since") or iso()) if active_prev else iso()
            try:
                strikes = (int(prev.get("strikes") or 0) + 1) if active_prev else 1
            except Exception:
                strikes = 1
            _ev = " ".join(str(line or "").split())[:70]
            why = "한도 감지(%s) %d분 쿨다운" % (quota_cycle(worker), int(cd // 60))
            if _ev:
                why = why + " — " + _ev
            d[worker] = {"until_ts": until_ts, "since": since, "strikes": strikes, "why": why[:160]}
            _limit_locks_write_json(path, d)
    except Exception:
        return None
    return d[worker]

LIMIT_RES = [
    re.compile(r"(?:http(?:/[\d.]+)?\s*|status(?:_code)?\s*[:=]?\s*|code\s*[:=]?\s*|error\s*[:=]?\s*|llm\s*실패\s*[:：]?\s*)\b429\b|\b429\s+(?:too\s+many\s+requests|rate[\s_-]?limit)\b", re.I),
    re.compile(r"\brate[\s_-]?limit[\s_-]?(?:exceeded|reached|hit|error)\b", re.I),
    re.compile(r"\btoo\s+many\s+requests\b", re.I),
    re.compile(r"\b(?:insufficient[\s_-]?quota|quota[\s_-]?(?:exceeded|reached|exhausted))\b", re.I),
    re.compile(r"(?:^|[:：\s])(?:한도\s*(?:초과|도달|꽉|찼|초기화)(?:로\s*(?:중단|대기|종료|실패)|입니다|됨)?|포인트\s*한도\s*(?:초과|소진))"),
    re.compile(r"\b(?:usage[\s_-]?limit[\s_-]?(?:exceeded|reached)|limit[\s_-]?(?:exceeded|reached))\b", re.I),
]
_LIMIT_FILE_RE = re.compile(r"\b[\w.-]+\.(?:py|js|ts|sh|json|md|yaml|yml)\b", re.I)
_LIMIT_META_RE = re.compile(r"(?:오탐|잠금\s*방지|패턴만\s*잠금|반납\s*한도\s*초과|설계\s*문구|\[info\]\s*안\s*가져간\s*티켓)")
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")
_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})")


def now() -> datetime:
    return datetime.now(KST)


def iso() -> str:
    return now().replace(microsecond=0).isoformat()


def log(msg: str) -> None:
    line = f"{iso()} {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def parse_ts(text: str | None) -> datetime | None:
    """'2026-12-12T00:07:06+09:00' / '2026-12-12 00:07' 형태를 읽음."""
    if not text:
        return None
    m = _TS_RE.search(str(text))
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except ValueError:
        return None


def next_reset(worker: str, ref: datetime | None = None) -> str:
    """다음 초기화 시간 'YYYY-MM-DD HH:MM'."""
    ref = ref or now()
    hh = RESET_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand <= ref:
        cand += timedelta(days=1)
    return cand.strftime("%Y-%m-%d %H:%M")


_RESET_IN_RE = re.compile(r"resets?\s+in\s+(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", re.I)


def reset_from_duration(text: str) -> str | None:
    """'Resets in 167h16m4s'처럼 남은 시간을 읽으면 초기화 시간. 없으면 None."""
    m = _RESET_IN_RE.search(text or "")
    if not m or not any(m.groups()):
        return None
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    if hours == 0 and minutes == 0 and seconds == 0:
        return None
    cand = now() + timedelta(hours=hours, minutes=minutes, seconds=seconds)
    return cand.strftime("%Y-%m-%d %H:%M")


def reset_from_text(worker: str, text: str) -> str:
    """글에서 남은 시간('Resets in 167h')이나 HH:MM을 찾으면 그걸 쓰고,
    없으면 기본 초기화 시간."""
    dur = reset_from_duration(text)
    if dur:
        return dur
    m = _TIME_RE.search(text or "")
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            cand = now().replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now():
                cand += timedelta(days=1)
            return cand.strftime("%Y-%m-%d %H:%M")
    if "자정" in (text or ""):
        return next_reset(worker)
    return next_reset(worker)


def is_limit_line(line: str) -> bool:
    s = line or ""
    if not s or _LIMIT_META_RE.search(s):
        return False
    cleaned = _LIMIT_FILE_RE.sub(" ", s)
    return any(rx.search(cleaned) for rx in LIMIT_RES)


def read_status(worker: str) -> dict | None:
    try:
        return json.loads((STATUS_DIR / f"{worker}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def write_status(worker: str, status: str, ticket: str | None,
                 reset_at: str | None, note: str) -> None:
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    data = {"worker": worker, "status": status, "ticket": ticket,
            "reset_at": reset_at, "updated_at": iso(),
            "last_seen": iso(), "source": "watcher", "note": note}
    # 261227 ROLE_PRESERVE_V1(=0 롤백): 손으로 단 role(design_only 등)을 재기록이 지우지 않게 보존
    if os.environ.get("ROLE_PRESERVE_V1", "1").strip() != "0":
        try:
            prev = json.loads((STATUS_DIR / f"{worker}.json").read_text(encoding="utf-8"))
            if isinstance(prev, dict) and prev.get("role"):
                data["role"] = prev["role"]
        except Exception:
            pass
    tmp = STATUS_DIR / f".{worker}.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATUS_DIR / f"{worker}.json")


def find_limit_in_log(log_path: Path, since_min: int = 30) -> tuple[str, str] | None:
    """최근 로그에서 한도 오류를 찾음. (초기화 시간, matched 줄) 또는 None."""
    try:
        lines = tail_lines(log_path, 300)
    except Exception:
        return None
    cutoff = now() - timedelta(minutes=since_min)
    for line in reversed(lines):
        ts = parse_ts(line)
        if ts is not None and ts < cutoff:
            break
        if is_limit_line(line):
            return (reset_from_text("hermes", line), line.strip())
    return None


# ---------- 261229 COMBO-A: events.jsonl 1회 색인 + 단일 PID flock + nice 19 ----------
#   롤백(1초): WSW_FAST_EVENTS_V1=0 · WSW_SINGLE_FLOCK_V1=0 · WSW_NICE_V1=0 · WSW_FAST_NAS_V1=0
#   기존: worker 25명 × 3곳(latest_event·last_activity·find_limit_in_events)이 같은 1,200줄을
#   매번 json.loads → 실행당 78,210회 파싱(CPU 약 1.0초). 실행당 1번만 파싱해 source 별로 나눈다.
def _wsw_flag_on(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in ("0", "false", "off", "no")


_WSW_LOCK_FILE = HOME / ".hermes" / "state" / "worker_status_watcher.lock"
_WSW_SKIP_STATE = HOME / ".hermes" / "state" / "worker_status_watcher_skip.json"
_EVENTS_BY_SOURCE_CACHE: dict = {}


def _events_by_source():
    """events.jsonl(끝 1,200줄)을 한 번만 json.loads 해서 source 별 목록·마지막 알림으로 색인.
    파일이 바뀌면(stat mtime,size) 같은 프로세스 안에서 자동 재색인. 파일 없으면 ({}, {})."""
    try:
        st = EVENTS_PATH.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}, {}
    cached = _EVENTS_BY_SOURCE_CACHE.get("idx")
    if cached is not None and cached[0] == stamp:
        return cached[1], cached[2]
    by_source: dict = {}
    for line in tail_lines(EVENTS_PATH, 1200):
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        src = ev.get("source")
        if src is None:
            continue
        by_source.setdefault(src, []).append(ev)
    latest = {src: evs[-1] for src, evs in by_source.items() if evs}
    _EVENTS_BY_SOURCE_CACHE["idx"] = (stamp, by_source, latest)
    return by_source, latest


def _wsw_skip_log() -> None:
    """겹쳐서 건너뛴 횟수를 작은 상태 파일에만 남긴다(본 로그 27줄 소음 방지)."""
    try:
        d = {}
        try:
            d = json.loads(_WSW_SKIP_STATE.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        d["count"] = int(d.get("count") or 0) + 1
        d["last_skip"] = iso()
        d["pid"] = os.getpid()
        tmp = _WSW_SKIP_STATE.with_name(_WSW_SKIP_STATE.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _WSW_SKIP_STATE)
    except Exception:
        pass


def find_limit_in_events(worker: str, since_min: int = 120) -> tuple[str, str] | None:
    """최근 알림 기록(events.jsonl)에서 그 일꾼의 한도 오류를 찾음.
    로그가 없는 일꾼(키링·피클·제미나이)용. (초기화 시간, matched 줄) 또는 None."""
    try:
        if not EVENTS_PATH.exists():
            return None
        if _wsw_flag_on("WSW_FAST_EVENTS_V1"):
            evs = list((_events_by_source()[0].get(worker) or []))
            lines = None
        else:
            evs = None
            lines = tail_lines(EVENTS_PATH, 1200)
    except Exception:
        return None
    cutoff = now() - timedelta(minutes=since_min)
    latest_ts = None
    if evs is not None:
        for ev in reversed(evs):
            ts = parse_ts(ev.get("ts"))
            if ts is not None and ts < cutoff:
                break
            # 한도 얘기를 알린 뒤에도 계속 활동했으면 본인 한도가 아니다
            if latest_ts is None:
                latest_ts = ts
            elif ts is not None and latest_ts is not None and ts < latest_ts:
                continue
            # 261212-319: 완료(done) 알림은 한도 오류가 아니다. 성공 보고서에
            # "42962"(DSM 빌드 번호)나 "quota" 같은 말이 있어도 한도가 아니다.
            if str(ev.get("status") or "").strip().lower() == "done":
                continue
            text = f"{ev.get('task') or ''} {ev.get('summary') or ''}"
            if is_limit_line(text):
                return (reset_from_text(worker, text), text.strip()[:200])
        return None
    for line in reversed(lines):
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("source") != worker:
            continue
        ts = parse_ts(ev.get("ts"))
        if ts is not None and ts < cutoff:
            break
        # 한도 얘기를 알린 뒤에도 계속 활동했으면 본인 한도가 아니다
        if latest_ts is None:
            latest_ts = ts
        elif ts is not None and latest_ts is not None and ts < latest_ts:
            continue
        # 261212-319: 완료(done) 알림은 한도 오류가 아니다. 성공 보고서에
        # "42962"(DSM 빌드 번호)나 "quota" 같은 말이 있어도 한도가 아니다.
        if str(ev.get("status") or "").strip().lower() == "done":
            continue
        text = f"{ev.get('task') or ''} {ev.get('summary') or ''}"
        if is_limit_line(text):
            return (reset_from_text(worker, text), text.strip()[:200])
    return None



def tail_lines(path: Path, n: int, max_bytes: int = 1048576) -> list[str]:
    """파일 끝에서 n줄만 읽는다. NAS(SMB) 경로에서 전체 읽기는 120초를 넘겨
    타이머 실행이 timeout으로 실패했다(2026-12-13 밤 12회). 끝에서 max_bytes만
    읽고 첫 줄은 잘렸을 수 있으므로 버린다.

    2026-12-13 추가: 한 실행 안에서 같은 파일을 일꾼 수만큼 다시 읽고 있었다
    (events.jsonl 761KB × 10명 = 실행마다 7MB를 SMB로). 한 번 읽은 것은 같은
    실행 동안은 메모리에서 쓴다."""
    key = str(path)
    try:
        st = path.stat()
        stamp = (st.st_mtime, st.st_size)
        cached = _TAIL_CACHE.get(key)
        if cached is not None and cached[0] == stamp:
            return cached[1][-n:]
        with path.open('rb') as f:
            if st.st_size > max_bytes:
                f.seek(st.st_size - max_bytes)
                f.readline()
            raw = f.read()
        lines = raw.decode('utf-8', errors='replace').splitlines()
        _TAIL_CACHE[key] = (stamp, lines)
        return lines[-n:]
    except Exception:
        return []


_TAIL_CACHE: dict[str, tuple[tuple[float, int], list[str]]] = {}

_RUN_CACHE: dict = {}


def _root_progress_scan() -> list:
    """진행중/*.md 루트 티켓을 한 실행에서 1번만 읽는다(기존: worker 25명 × 20파일 = 500회 읽기).
    반환: [(Path, claimed_by, leased_by), ...]"""
    if "progress_root" in _RUN_CACHE:
        return _RUN_CACHE["progress_root"]
    root = QUEUE_ROOT / "진행중"
    rows = []
    try:
        for p in sorted(root.glob("*.md")):
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:4096]
            except OSError:
                continue
            rows.append((p, _frontmatter_field(head, "claimed_by"), _frontmatter_field(head, "leased_by")))
    except Exception:
        rows = []
    _RUN_CACHE["progress_root"] = rows
    return rows


def _worker_progress_tickets(worker: str) -> list[Path]:
    """261228 FEEL-D: 진행중/<일꾼>/ + 진행중/<파일>.md(root·WORKER_POOL_40_V1, claimed_by/leased_by==worker) 티켓."""
    root = QUEUE_ROOT / "진행중"
    out = sorted((root / worker).glob("*.md")) if (root / worker).is_dir() else []
    if _wsw_flag_on("WSW_FAST_QUEUE_SCAN_V1"):
        for p, _cb, _lb in _root_progress_scan():
            if worker in (_cb, _lb):
                out.append(p)
        return out
    for p in sorted(root.glob("*.md")):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:4096]
        except OSError:
            continue
        if worker in (_frontmatter_field(head, "claimed_by"), _frontmatter_field(head, "leased_by")):
            out.append(p)
    return out


def last_activity(worker: str, log_path: Path | None) -> tuple[datetime | None, str]:
    """마지막 활동 시간과 근거. (시간, 근거) — 없으면 (None, '')."""
    best: datetime | None = None
    basis = ""
    if log_path is not None and log_path.exists():
        try:
            lines = tail_lines(log_path, 200)
            if lines:
                ts = parse_ts(lines[-1])
                if ts is not None:
                    best, basis = ts, "워커 로그"
            mtime = datetime.fromtimestamp(log_path.stat().st_mtime, tz=KST)
            if best is None or mtime > best:
                best, basis = mtime, "워커 로그 파일"
        except Exception:
            pass
    # 대기열: 진행중/<일꾼>/ + 진행중/<파일>.md(root) 티켓 파일 바뀐 시간
    try:
        for p in _worker_progress_tickets(worker):
            mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=KST)
            if best is None or mtime > best:
                best, basis = mtime, "대기열 티켓"
    except Exception:
        pass
    # 알림 기록: events.jsonl 에서 해당 일꾼이 보낸 마지막 알림
    try:
        if EVENTS_PATH.exists():
            if _wsw_flag_on("WSW_FAST_EVENTS_V1"):
                ev = _events_by_source()[1].get(worker)
                if ev is not None:
                    ts = parse_ts(ev.get("ts"))
                    if ts is not None and (best is None or ts > best):
                        best, basis = ts, "알림 기록"
            else:
                lines = tail_lines(EVENTS_PATH, 1200)
                for line in reversed(lines):
                    try:
                        ev = json.loads(line)
                    except Exception:
                        continue
                    if ev.get("source") != worker:
                        continue
                    ts = parse_ts(ev.get("ts"))
                    if ts is not None and (best is None or ts > best):
                        best, basis = ts, "알림 기록"
                    break
    except Exception:
        pass
    return best, basis


_TICKET_RE = re.compile(r"(AP\d+|2612\d{2}-\d+)")  # 큐잉 직접 통로: 오늘 티켓 번호도 알아본다


def ticket_id_from_text(text: str | None) -> str | None:
    """글에서 티켓 번호(AP022, AP067)를 찾음. 없으면 None."""
    if not text:
        return None
    m = _TICKET_RE.search(str(text))
    return m.group(1) if m else None


def held_ticket(worker: str) -> tuple[str | None, datetime | None]:
    """대기열 진행중/<일꾼>/ + 진행중/<파일>.md(root) 에 들고 있는 티켓. (티켓 번호, 바뀐 시간) — 없으면 (None, None)."""
    try:
        for p in _worker_progress_tickets(worker):
            tid = ticket_id_from_text(p.name)
            if tid is None:
                continue
            mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=KST)
            return tid, mtime
    except Exception:
        pass
    return None, None


def self_event_age_min(worker: str, ev: dict | None = None) -> float | None:
    """본인 발신 알림이 몇 분 전인지. 알림 기록을 못 읽어 판단할 수 없으면 None.

    261216-292: 진행중 폴더에 티켓이 있다는 것만으로 last_seen을 새로 찍으면
    접속이 끊긴 담당자가 영원히 살아 있는 것으로 보여 감독관이 계속 일을 넘겼다.
    그래서 '본인이 직접 보낸 알림(source=본인)' 시각을 따로 재서 그 고리를 끊는다.
    알림 기록 파일이 없으면 None(판단 보류 — 예전처럼 움직인다).
    기록은 읽히는데 본인 알림이 하나도 없으면 아주 오래된 것으로 본다(float('inf')).
    """
    if not EVENTS_PATH.exists():
        return None
    _ev = ev if ev is not None else latest_event(worker)
    ts = parse_ts((_ev or {}).get("ts")) if _ev else None
    if ts is None:
        return float("inf")
    return (now() - ts).total_seconds() / 60.0


def latest_event(worker: str) -> dict | None:
    """그 일꾼이 보낸 가장 최근 /events 알림. 없으면 None."""
    try:
        if not EVENTS_PATH.exists():
            return None
        if _wsw_flag_on("WSW_FAST_EVENTS_V1"):
            return _events_by_source()[1].get(worker)
        lines = tail_lines(EVENTS_PATH, 1200)
        for line in reversed(lines):
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("source") == worker:
                return ev
    except Exception:
        pass
    return None


_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.S)


def _frontmatter_field(text: str, field: str) -> str | None:
    """티켓 앞부분(YAML)에서 field 값을 읽음. 없으면 None.
    값에 따옴표("AP067"처럼)가 있으면 벗김."""
    m = _FRONTMATTER_RE.search(text or "")
    if not m:
        return None
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        if k.strip() == field:
            val = v.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("\"", "'"):
                val = val[1:-1]
            return val or None
    return None


def ticket_in_completed(tid: str | None, completed_dir: Path | None = None) -> bool:
    """그 티켓이 완료함에 있으면 True."""
    if not tid:
        return False
    try:
        d = completed_dir or COMPLETED_DIR
        if not d.is_dir():
            return False
        for _p in d.glob(f"{tid}*.md"):
            return True
    except Exception:
        pass
    return False


def recently_completed(worker: str, within_min: int = COMPLETED_WINDOW_MIN,
                       completed_dir: Path | None = None) -> tuple[str | None, datetime | None]:
    """완료함에서 그 일꾼이 최근에 끝낸 티켓. (티켓 번호, 끝난 시간) — 없으면 (None, None).
    completed_by를 먼저 보고, 없으면 claimed_by를 봄. owner는 "any"일 수 있어서 안 씀.
    끝난 시간은 completed_at이 있으면 그걸 쓰고, 없으면 파일 바뀐 시간을 씀."""
    try:
        d = completed_dir or COMPLETED_DIR
        if not d.is_dir():
            return None, None
        cutoff = now() - timedelta(minutes=within_min)
        scan_cutoff = now() - timedelta(minutes=COMPLETED_SCAN_MIN)
        files = sorted(d.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            try:
                mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=KST)
            except Exception:
                continue
            if mtime < scan_cutoff:
                break
            try:
                head = p.read_text(encoding="utf-8", errors="replace")[:2000]
            except Exception:
                continue
            who = _frontmatter_field(head, "completed_by") or _frontmatter_field(head, "claimed_by")
            if who != worker:
                continue
            done_at = parse_ts(_frontmatter_field(head, "completed_at")) or mtime
            if done_at < cutoff:
                continue
            tid = ticket_id_from_text(p.name)
            if tid is None:
                continue
            return tid, done_at
        return None, None
    except Exception:
        return None, None


_VERDICT_KEEP = object()   # _verdict_state: "지금 상태 그대로" — 옛 규칙으로 내려가지 않는다


def _verdict_state(worker: str, cur: dict | None, held_tid: str | None,
                   fresh: bool) -> dict | None:
    """261217-137(제안 221): 일반 상태는 worker_verdict.judge 한 곳이 정한다.

    감독관 배정·대시보드가 이미 worker_verdict 를 쓰므로, 감시자가 옛 규칙으로
    다른 말을 하지 않게 같은 판정을 옮겨 적는다. 한도(쿼터) 판정은 judge 가
    모르는 영역이라 decide 앞부분(규칙 1~3)이 그대로 맡는다.
    """
    try:
        import worker_verdict as _wv
        jv = _wv.judge(worker)
    except Exception:
        return None
    st = str(jv.get("state") or "")
    m = {"working": "working", "idle": "idle", "human": "human",
         "suspect_no_record": "quiet", "suspect_quiet": "quiet", "resting": "resting"}
    status = m.get(st)
    if not status:
        return None
    ticket = held_tid if (status in ("working", "quiet") and held_tid) else None
    if status == "human":
        # 개선3: 지시로 휴먼인데 상태 파일이 일하는 중으로 남아 있으면 바로잡는다.
        # (예전엔 건드리지 않아 피클1·제미나이가 일중으로 보였다)
        if (cur or {}).get("status") == "human" and fresh:
            return _VERDICT_KEEP
        _why = str((jv.get("basis") or {}).get("why") or "")[:90]
        return {"status": "human", "ticket": None,
                "reset_at": (jv.get("basis") or {}).get("charge_at") or None,
                "note": "worker_verdict human: " + _why}
    if cur and (cur or {}).get("status") == status and (cur or {}).get("ticket") == ticket and fresh:
        return _VERDICT_KEEP              # 이미 같은 말 — 파일 안 쓰고, 옛 규칙으로도 내려가지 않는다
    # 방금까지 '일하는 중'이던 일꾼을 '쉬는 중·조용'으로 내리는 건 증거가 약하다
    # (마지막 알림이 30분 넘었다는 것뿐). 일하는 중을 쉬는 중으로 바꾸면 일이 끊긴다 — 261214-07 교훈.
    if status in ("resting", "quiet") and (cur or {}).get("status") == "working" and fresh:
        return _VERDICT_KEEP
    # 쉬는 중(resting)과 조용함(quiet) 사이 왕복은 뜻이 같다(둘 다 '일 안 하는 중·배정 보류').
    # 표시 이름만 바뀌며 하루 200줄씩 로그·상태를 다시 쓰던 것(hermes_2 198회)을 멈춘다.
    if (status in ("resting", "quiet") and (cur or {}).get("status") in ("resting", "quiet")
            and (cur or {}).get("ticket") == ticket and fresh):
        return _VERDICT_KEEP
    note = "worker_verdict %s: %s" % (st, str((jv.get("basis") or {}).get("why") or "")[:90])
    return {"status": status, "ticket": ticket, "reset_at": None, "note": note}


def decide(worker: str, cur: dict | None, activity_dt: datetime | None,
           activity_basis: str, limit_hit: tuple[str, str] | None,
           held_tid: str | None = None, ev: dict | None = None,
           cur_in_completed: bool = False,
           recent_done_tid: str | None = None,
           use_verdict: bool = False) -> dict | None:
    """쓸 상태가 있으면 dict, 건드리지 말 것이면 None."""
    n = now()
    cur_status = (cur or {}).get("status")
    cur_reset = parse_ts((cur or {}).get("reset_at")) if (cur or {}).get("reset_at") else None
    cur_updated = parse_ts((cur or {}).get("updated_at")) if (cur or {}).get("updated_at") else None
    fresh = cur_updated is not None and (n - cur_updated) <= timedelta(minutes=STALE_MIN)
    active = activity_dt is not None and (n - activity_dt) <= timedelta(minutes=STALE_MIN)

    # 0) 휴먼(사람이 처리 중)은 건드리지 않음 (261213-1046)
    # 손으로 적은 휴먼에 초기화 시간이 없으면 예전에는 조용함으로 덮어써서
    # 감독관이 준비된 줄 알고 일을 다시 넘겼다. 시간이 없으면 사람이 풀 때까지 둔다.
    if cur_status == "human" and (cur_reset is None or cur_reset > n):
        # 휴먼 뒤 본인이 직접 보낸 알림이 오면 복귀한 것으로 보고 휴먼을 푼다.
        # 남이 배정한 티켓 파일 변경만으로는 풀지 않는다.
        _ev_ts = parse_ts((ev or {}).get("ts")) if ev else None
        _ev_text = str((ev or {}).get("task") or "") + " " + str((ev or {}).get("summary") or "")
        if (_ev_ts is not None and cur_updated is not None and _ev_ts > cur_updated
                and (n - _ev_ts) <= timedelta(minutes=10)
                and any(k in _ev_text for k in ("복귀", "돌아왔", "작업 가능", "일할 수"))):
            return {"status": "idle", "ticket": None, "reset_at": None,
                    "note": "휴먼 뒤 본인 복귀 연락 확인됨"}
        return None

    # 1) 한도 오류 기록이 있으면 무조건 limit_waiting (가장 확실한 증거)
    if limit_hit is not None:
        reset_at, line = limit_hit
        if cur_status == "limit_waiting" and (cur or {}).get("reset_at") == reset_at:
            return None
        return {"status": "limit_waiting", "ticket": (cur or {}).get("ticket"),
                "reset_at": reset_at, "note": f"로그에 한도 오류: {line[:120]}"}

    # 2) 초기화 시간이 안 지난 limit_waiting / near_limit 은 건드리지 않음
    if cur_status in ("limit_waiting", "near_limit") and cur_reset is not None and cur_reset > n and not (cur_status == "limit_waiting" and active):
        if cur_status == "near_limit":
            ref = activity_dt or cur_updated
            if ref is not None and (n - ref) >= timedelta(minutes=QUIET_MIN):
                return {"status": "limit_waiting", "ticket": (cur or {}).get("ticket"),
                        "reset_at": (cur or {}).get("reset_at") or next_reset(worker),
                        "note": "95% 경고 뒤 15분 조용함 → 한도 꽉 찬 걸로 봄"}
        return None

    # 3) 초기화 시간이 지난 limit_waiting / near_limit / human
    if cur_status in ("limit_waiting", "near_limit", "human") and cur_reset is not None and cur_reset <= n:
        if active:
            return {"status": "idle", "ticket": None, "reset_at": None,
                    "note": "초기화 뒤 활동 확인됨, 복귀"}
        return {"status": "quiet", "ticket": None, "reset_at": None,
                "note": "초기화 시간 지남, 복귀 확인 안 됨"}

    # 3b) 261217-137(제안 221): 한도·휴먼 문을 지난 일반 상태는 worker_verdict 하나로 정한다.
    #     (판정 도구를 못 쓰면 아래 옛 규칙으로 그대로 내려간다 — 감시자는 멈추지 않는다)
    if use_verdict:
        _v = _verdict_state(worker, cur, held_tid, fresh)
        if _v is _VERDICT_KEEP:
            return None
        if _v is not None and _v["status"] in ("working", "quiet") and held_tid:
            # 261216-292 보호는 그대로 둔다: 본인 알림이 없거나 너무 오래됐으면 살아 있다고 적지 않는다.
            _age = self_event_age_min(worker, ev) if ev is not None else float("inf")
            if worker in SELF_EVENT_CHECK_WORKERS and (_age is None or _age > SELF_EVENT_MAX_MIN):
                _v = {"status": "quiet", "ticket": held_tid, "reset_at": None,
                      "note": f"티켓 {held_tid}만 들고 있고 본인 알림 {SELF_EVENT_MAX_MIN}분 넘게 없음 — 자동 배정 보류"}
        if _v is not None:
            return _v

    # 4) 티켓을 들고 있어도 60분 넘게 실제 활동이 없으면 토큰 소진으로 의심한다.
    if held_tid is not None and activity_dt is not None and (n - activity_dt) >= timedelta(minutes=REST_MIN):
        return {"status": "resting", "ticket": held_tid, "reset_at": next_reset(worker),
                "note": f"티켓 {held_tid} 보유 중 60분 넘게 활동 없음 — 토큰 소진 의심, 휴먼 처리"}
    if cur_status == "quiet" and (cur or {}).get("source") == "muse":
        return None  # 앱 막힘으로 표시한 조용함은 티켓 보유만으로 덮지 않는다
    # 4) 티켓을 들고 있으면 working + 티켓 번호 (새 파일이어도 고침)
    #    261216-292: 다만 본인 알림이 SELF_EVENT_MAX_MIN 넘게 없으면 살아 있다고 적지 않는다.
    #    (진행중 폴더 보유만으로 last_seen이 새로 찍혀 죽은 담당자에게 계속 배정되던 고리 차단)
    if held_tid is not None:
        # ev 가 None 이면 '본인 알림이 아예 없음'이다(다시 읽어 오지 않는다 — 시험·실제 모두 같은 뜻).
        _age = self_event_age_min(worker, ev) if ev is not None else float("inf")
        if worker in SELF_EVENT_CHECK_WORKERS and (_age is None or _age > SELF_EVENT_MAX_MIN):
            if cur_status == "quiet" and (cur or {}).get("ticket") == held_tid and fresh:
                return None
            return {"status": "quiet", "ticket": held_tid, "reset_at": None,
                    "note": f"티켓 {held_tid}만 들고 있고 본인 알림 {SELF_EVENT_MAX_MIN}분 넘게 없음 — 자동 배정 보류"}
        if cur_status == "working" and (cur or {}).get("ticket") == held_tid and fresh:
            return None
        return {"status": "working", "ticket": held_tid, "reset_at": None,
                "note": f"대기열에서 {held_tid}를 들고 있음"}

    # 4b) 들고 있던 티켓이 완료함에 있으면 idle (알림 없어도 됨)
    #     들고 있는 티켓·새 알림이 없을 때만 여기까지 옴. 기록된 일이
    #     끝났는데 상태가 working이면 고침. 이미 idle이면 건드리지 않음.
    cur_tid = (cur or {}).get("ticket")
    if cur_tid and cur_in_completed:
        if cur_status == "idle" and fresh:
            return None
        return {"status": "idle", "ticket": None, "reset_at": None,
                "note": f"완료함에서 {cur_tid} 확인됨 (알림 없음)"}

    # 5) 최신 알림이 상태 파일보다 새로우면 알림으로 상태를 적음
    if ev is not None:
        ev_ts = parse_ts(ev.get("ts"))
        if ev_ts is not None and (cur_updated is None or ev_ts > cur_updated):
            ev_status = str(ev.get("status") or "").lower()
            task_text = str(ev.get("task") or ev.get("summary") or "").strip()
            ev_tid = ticket_id_from_text(task_text) or held_tid
            if ev_status in ("doing", "running", "working"):
                if cur_status == "working" and (cur or {}).get("ticket") == ev_tid and fresh:
                    return None
                return {"status": "working", "ticket": ev_tid, "reset_at": None,
                        "note": f"알림({ev_status}): {task_text[:100]}"}
            if ev_status in ("done", "complete", "completed"):
                return {"status": "idle", "ticket": None, "reset_at": None,
                        "note": f"완료: {task_text[:100]}"}

    # 5b) 상태 파일이 10분 넘게 안 바뀌었거나 현재 quiet이면 완료함을 보고 idle로 정함
    #     들고 있는 티켓·새 알림이 없을 때만 여기까지 옴. 새 working은 건드리지 않음.
    #     (키링 AP078처럼 완료함에 들어갔는데 알림이 없어서 quiet으로 보이는 걸 막음.)
    if recent_done_tid is not None:
        stale10 = cur_updated is None or (n - cur_updated) > timedelta(minutes=COMPLETED_IDLE_MIN)
        if stale10 or cur_status == "quiet":
            if recent_done_tid in str((cur or {}).get("note") or ""):
                return None
            return {"status": "idle", "ticket": None, "reset_at": None,
                    "note": f"완료함에서 {recent_done_tid} 끝낸 걸 확인됨 (알림 없음)"}

    # 6) 새 working/idle 은 건드리지 않음
    if cur_status in ("working", "idle") and fresh:
        return None

    # 7) 실제 활동(진행 기록·최근 알림·완료)이 있으면 working (261214-07)
    #    예전에는 '뭘 하는지 모름'이라 quiet으로 적었고, 화면·감독관이 quiet를
    #    '대기 중'으로 읽어 쉬고 있는 분께 일이 넘어갔다. 활동이 보이면 일하는 중으로 적는다.
    if active and worker in ("muse", "muse_2") and held_tid is None:
        return {"status": "idle", "ticket": None, "reset_at": None,
                "note": f"최근 활동 있음({activity_basis}), 조율 검토 가능"}
    if active:
        last = activity_dt
        note = (f"최근 활동 있음({activity_basis}), 뭘 하는지 모름"
                + (f" · 마지막: {last.strftime('%Y-%m-%d %H:%M')}" if last else ""))
        return {"status": "working", "ticket": (cur or {}).get("ticket"), "reset_at": None,
                "note": note}

    # 8) 기록 없이 오래 조용하면 resting(쉬는 중). 감독관은 resting에게 새 일을 넘기지 않는다.
    last = activity_dt or cur_updated
    if last is None or (n - last) >= timedelta(minutes=REST_MIN):
        if cur_status == "resting" and fresh:
            return None
        note = f"마지막 활동: {last.strftime('%Y-%m-%d %H:%M')}" if last else "활동 기록 없음"
        return {"status": "resting", "ticket": None, "reset_at": None, "note": note}

    # 9) 30~60분 조용 — 아직은 조용함(원인 모름)으로 둔다
    if cur_status == "quiet" and fresh:
        return None
    note = f"마지막 활동: {last.strftime('%Y-%m-%d %H:%M')}"
    return {"status": "quiet", "ticket": None, "reset_at": None, "note": note}


def run_once() -> int:
    _RUN_CACHE.clear()
    for worker, log_path in WORKERS.items():
        try:
            cur = read_status(worker)
            limit_hit = find_limit_in_log(log_path) if log_path is not None else None
            if limit_hit is None:
                limit_hit = find_limit_in_events(worker)
            activity_dt, activity_basis = last_activity(worker, log_path)
            held_tid, _held_mtime = held_ticket(worker)
            ev = latest_event(worker)
            cur_in_completed = ticket_in_completed((cur or {}).get("ticket"))
            recent_done_tid, _recent_done_dt = recently_completed(worker)
            verdict = decide(worker, cur, activity_dt, activity_basis, limit_hit,
                             held_tid, ev, cur_in_completed, recent_done_tid,
                             use_verdict=True)
            if verdict is None:
                log(f"[{worker}] 그대로 둠 (현재: {(cur or {}).get('status')})")
                # 이미 limit_waiting 이고 이번에도 실제 한도 신호가 잡혔으면 잠금 기록만 보강(티켓은 안 건드림)
                if (limit_hit is not None and _boost_quota_order_on()
                        and str((cur or {}).get("status") or "") == "limit_waiting"):
                    _boost_write_limit_lock(worker, limit_hit[1], ref=now())
                continue
            write_status(worker, verdict["status"], verdict["ticket"],
                         verdict["reset_at"], verdict["note"])
            # 261227 BOOST_QUOTA_ORDER_V1: 실제 한도 에러(limit_hit)에만 limit_locks.json 기록.
            # near_limit 추측·시간 경과만으로는 기록하지 않는다. 진행중 티켓(lease)은 회수하지 않는다.
            if (limit_hit is not None and _boost_quota_order_on()
                    and verdict.get("status") == "limit_waiting"):
                _boost_write_limit_lock(worker, limit_hit[1], ref=now())
            log(f"[{worker}] {verdict['status']} 로 씀 — {verdict['note']}")
        except Exception as exc:
            log(f"[{worker}] 감시자 오류: {exc}")
    return 0


def _self_test() -> int:
    """파일을 안 건드리고 규칙만 검사함. --self-test 로 실행."""
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond

    # 한도 오류 찾기
    check("429를 한도로 봄", is_limit_line("LLM 실패: 429 Too Many Requests"))
    check("rate limit을 한도로 봄", is_limit_line("rate limit exceeded, resets at 04:00"))
    check("한도 초과를 한도로 봄", is_limit_line("한도 초과로 중단"))
    check("quota를 한도로 봄", is_limit_line("quota exceeded"))
    check("insufficient_quota를 한도로 봄", is_limit_line("insufficient_quota: check billing"))
    check("rate_limit_exceeded를 한도로 봄", is_limit_line("error: rate_limit_exceeded"))
    check("HTTP 429를 한도로 봄", is_limit_line("HTTP 429 Too Many Requests"))
    check("스크립트명 quota는 한도가 아님", not is_limit_line("확인 대상: 'llm_quota_scan.py' (112줄)"))
    check("설계 문구 rate_limit은 한도가 아님", not is_limit_line("rate_limit 설계 문구 및 quota 단어 오탐 방지"))
    check("반납 한도 초과 요약은 한도가 아님", not is_limit_line("2026-12-23T19:06:41+09:00 [info] 안 가져간 티켓 · 반납 한도 초과로 회수=1"))
    check("단순 숫자 429는 한도가 아님", not is_limit_line("line 429 확인 완료"))
    check("일반 실패는 한도가 아님", not is_limit_line("LLM 실패: 빈 응답"))
    check("주기 시작 줄은 한도가 아님", not is_limit_line("주기 시작 · load=6.96 · 예산 480s · 티켓 5건"))
    check("부하 줄은 한도가 아님", not is_limit_line("부하 16.66 > 15.0 — 바쁨 모드"))
    # 초기화 시간
    check("글에서 04:00을 찾음", reset_from_text("pickle", "resets at 04:00").endswith("04:00"))
    check("Resets in 167h를 읽음",
          reset_from_duration("Resets in 167h16m4s.") is not None)
    check("Resets in 2h30m을 읽음",
          reset_from_duration("quota reached. Resets in 2h30m.") is not None)
    check("남은 시간 없는 글은 None",
          reset_from_duration("일반 실패: 빈 응답") is None)
    ref = datetime(2026, 12, 12, 23, 30, tzinfo=KST)
    check("키링 23:30 → 다음날 00:00", next_reset("keyring", ref) == "2026-12-13 00:00")
    check("피클 03:00 → 오늘 04:00",
          next_reset("pickle", datetime(2026, 12, 12, 3, 0, tzinfo=KST)) == "2026-12-12 04:00")
    check("피클 05:00 → 다음날 04:00",
          next_reset("pickle", datetime(2026, 12, 12, 5, 0, tzinfo=KST)) == "2026-12-13 04:00")
    # 판단 규칙 (가짜 현재 시간 기준 — now()를 직접 쓰지 않고 decide 인자로만 검사)
    n = now()
    old = n - timedelta(minutes=40)
    recent = n - timedelta(minutes=5)
    cur_fresh_idle = {"status": "idle", "updated_at": recent.isoformat(), "reset_at": None}
    check("새 idle은 건드리지 않음",
          decide("hermes", cur_fresh_idle, recent, "워커 로그", None) is None)
    cur_near = {"status": "near_limit", "updated_at": old.isoformat(),
                "reset_at": next_reset("keyring", n), "ticket": None}
    v = decide("keyring", cur_near, old, "", None)
    check("95% 경고 뒤 40분 조용 → limit_waiting",
          v is not None and v["status"] == "limit_waiting")
    cur_lim = {"status": "limit_waiting", "updated_at": old.isoformat(),
               "reset_at": (n - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M"), "ticket": None}
    v = decide("keyring", cur_lim, old, "", None)
    check("초기화 시간 지나고 조용 → quiet",
          v is not None and v["status"] == "quiet")
    v = decide("keyring", cur_lim, recent, "알림 기록", None)
    check("초기화 시간 지나고 활동 있음 → idle",
          v is not None and v["status"] == "idle")
    v = decide("pickle", None, old, "", None)
    check("상태 없고 40분 조용 → quiet",
          v is not None and v["status"] == "quiet")
    v = decide("pickle", None, recent, "대기열 티켓", None)
    check("상태 없고 최근 활동(뭘 하는지 모름) → working (261214-07)",
          v is not None and v["status"] == "working")
    v = decide("pickle", None, n - timedelta(minutes=90), "대기열 티켓", None)
    check("기록 없이 90분 조용 → resting (261214-07)",
          v is not None and v["status"] == "resting")
    v = decide("pickle", None, n - timedelta(minutes=40), "대기열 티켓", None)
    check("40분 조용은 아직 quiet (resting 아님)",
          v is not None and v["status"] == "quiet")
    cur_rest = {"status": "resting", "updated_at": old.isoformat(), "reset_at": None, "ticket": None}
    v = decide("keyring_4", cur_rest, recent, "알림 기록", None)
    check("resting 상태 + 새 활동 → working 복귀 (261214-07)",
          v is not None and v["status"] == "working")
    # 티켓을 들고 있으면 working + 티켓 번호 (새 idle이어도 고침)
    cur_fresh_idle2 = {"status": "idle", "updated_at": recent.isoformat(),
                       "reset_at": None, "ticket": None}
    ev_recent_kr2 = {"source": "keyring_2", "status": "doing", "task": "AP022",
                     "ts": recent.isoformat()}
    v = decide("keyring_2", cur_fresh_idle2, recent, "대기열 티켓", None, "AP022", ev_recent_kr2)
    check("티켓 AP022 들고 있는데 idle이면 → working + AP022",
          v is not None and v["status"] == "working" and v["ticket"] == "AP022")
    cur_working = {"status": "working", "updated_at": recent.isoformat(),
                   "reset_at": None, "ticket": "AP022"}
    check("이미 working + AP022이면 건드리지 않음",
          decide("keyring_2", cur_working, recent, "대기열 티켓", None, "AP022", ev_recent_kr2) is None)
    # 알림으로 상태 정하기
    ev_doing = {"source": "keyring", "status": "doing",
                "task": "AP066 NAS 전수 탐색", "ts": recent.isoformat()}
    v = decide("keyring", {"status": "idle", "updated_at": old.isoformat(),
                           "reset_at": None, "ticket": None},
               recent, "알림 기록", None, None, ev_doing)
    check("doing 알림 → working + AP066",
          v is not None and v["status"] == "working" and v["ticket"] == "AP066")
    ev_done = {"source": "keyring", "status": "done",
               "task": "AP029 완료", "ts": recent.isoformat()}
    v = decide("keyring", {"status": "working", "updated_at": old.isoformat(),
                           "reset_at": None, "ticket": "AP029"},
               recent, "알림 기록", None, None, ev_done)
    check("done 알림 → idle",
          v is not None and v["status"] == "idle")
    # 오래된 idle 파일 + done 알림 → 새로 고침 (그대로 두면 안 됨)
    v = decide("keyring", {"status": "idle", "updated_at": old.isoformat(),
                           "reset_at": None, "ticket": None},
               recent, "알림 기록", None, None, ev_done)
    check("오래된 idle + done 알림 → 새로 고침 (idle 유지, 시간 갱신)",
          v is not None and v["status"] == "idle")
    # 새 idle 파일 + done 알림 → 건드리지 않음
    v = decide("keyring", {"status": "idle", "updated_at": recent.isoformat(),
                           "reset_at": None, "ticket": None},
               recent, "알림 기록", None, None, ev_done)
    check("새 idle + done 알림 → 건드리지 않음",
          v is None)
    # 티켓 번호 찾기
    check("글에서 AP067을 찾음", ticket_id_from_text("AP067 부교공 OCR") == "AP067")
    check("auto_AP022에서 AP022를 찾음",
          ticket_id_from_text("auto_AP022_공부앱_기계91단원.md") == "AP022")
    check("티켓 없는 글은 None", ticket_id_from_text("현황판 실시간 판정") is None)
    check("글에서 261212-54를 찾음",
          ticket_id_from_text("261212-54 음악앱 가사만 보기") == "261212-54")
    check("파일명에서 261212-49를 찾음",
          ticket_id_from_text("261212-49_04_에이전트_협업_5년_장기구조_개편.md") == "261212-49")
    cur_lim_future = {"status": "limit_waiting", "updated_at": old.isoformat(),
                      "reset_at": next_reset("keyring", n), "ticket": None}
    check("초기화 안 지난 limit_waiting은 건드리지 않음",
          decide("keyring", cur_lim_future, old, "", None) is None)
    # 완료함 판정 (임시 폴더로 검사 — 앞부분 따옴표·completed_by·claimed_by·시간 창)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cdir = Path(td)
        t35 = (now() - timedelta(minutes=35)).strftime("%Y-%m-%dT%H:%M:%S+09:00")
        t20 = (now() - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%S+09:00")
        t40 = (now() - timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%S+09:00")
        (cdir / "AP078_test.md").write_text(
            "---\nid: AP078\nowner: any\ncompleted_by: keyring\n"
            f"completed_at: {t35}\n---\n", encoding="utf-8")
        (cdir / "AP067_test.md").write_text(
            "---\nid: \"AP067\"\nowner: \"any\"\nclaimed_by: \"pickle_2\"\n"
            f"completed_at: \"{t20}\"\n---\n", encoding="utf-8")
        (cdir / "AP072_test.md").write_text(
            "---\nid: AP072\nowner: any\nclaimed_by: \"keyring_2\"\n---\n", encoding="utf-8")
        old_file = cdir / "AP077_test.md"
        old_file.write_text("---\nid: AP077\ncompleted_by: keyring\n"
                            f"completed_at: {t40}\n---\n", encoding="utf-8")
        old_mtime = (now() - timedelta(minutes=40)).timestamp()
        os.utime(old_file, (old_mtime, old_mtime))
        check("따옴표 있는 completed_by를 읽음",
              _frontmatter_field("---\ncompleted_by: \"keyring\"\n---\n", "completed_by") == "keyring")
        check("따옴표 없는 owner를 읽음",
              _frontmatter_field("---\nowner: any\n---\n", "owner") == "any")
        check("없는 field는 None",
              _frontmatter_field("---\nid: AP078\n---\n", "completed_by") is None)
        check("완료함에 AP078 있음", ticket_in_completed("AP078", cdir))
        check("완료함에 AP099 없음", not ticket_in_completed("AP099", cdir))
        check("티켓 없으면 False", not ticket_in_completed(None, cdir))
        tid, _dt = recently_completed("keyring", 60, cdir)
        check("최근 완료 keyring → AP078", tid == "AP078")
        tid, _dt = recently_completed("pickle_2", 60, cdir)
        check("최근 완료 pickle_2 → AP067 (claimed_by만 있어도 됨)", tid == "AP067")
        tid, _dt = recently_completed("keyring_2", 60, cdir)
        check("최근 완료 keyring_2 → AP072 (completed_at 없어도 파일 시간으로 봄)", tid == "AP072")
        tid, _dt = recently_completed("hermes", 60, cdir)
        check("최근 완료 hermes → 없음", tid is None)
        tid, _dt = recently_completed("keyring", 5, cdir)
        check("5분 창으로는 keyring 완료 없음 (AP078은 5분보다 오래됨)",
              tid is None)
    # decide() 완료함 규칙
    cur_work_old = {"status": "working", "updated_at": old.isoformat(),
                    "reset_at": None, "ticket": "AP078"}
    v = decide("keyring", cur_work_old, old, "", None, None, None, True, None)
    check("들고 있던 티켓이 완료함에 있으면 → idle",
          v is not None and v["status"] == "idle" and v["ticket"] is None)
    v = decide("keyring", {"status": "idle", "updated_at": recent.isoformat(),
                           "reset_at": None, "ticket": None},
               recent, "", None, None, None, True, "AP078")
    check("이미 idle이면 완료함 규칙도 건드리지 않음", v is None)
    cur_human_manual = {"status": "human", "updated_at": old.isoformat(),
                        "reset_at": None, "ticket": None}
    check("초기화 시간 없는 수동 휴먼은 조용함으로 덮지 않음",
          decide("queing", cur_human_manual, old, "", None) is None)
    cur_quiet_old = {"status": "quiet", "updated_at": old.isoformat(),
                     "reset_at": None, "ticket": None}
    v = decide("keyring", cur_quiet_old, old, "", None, None, None, False, "AP078")
    check("상태 40분 안 바뀜 + 최근 완료 AP078 → idle",
          v is not None and v["status"] == "idle")
    v = decide("keyring", cur_quiet_old, old, "", None, None, None, False, None)
    check("상태 40분 안 바뀜 + 최근 완료 없음 → quiet 유지",
          v is not None and v["status"] == "quiet")
    cur_work_fresh = {"status": "working", "updated_at": recent.isoformat(),
                      "reset_at": None, "ticket": "AP022"}
    ev_recent_kr = {"source": "keyring", "status": "doing", "task": "AP022",
                    "ts": recent.isoformat()}
    check("새 working(AP022) + 최근 완료(다른 티켓) → 건드리지 않음",
          decide("keyring", cur_work_fresh, recent, "대기열 티켓", None,
                 "AP022", ev_recent_kr, False, "AP078") is None)
    # 261216-292: 폴더만 들고 있고 본인 알림이 없으면 살아 있다고 적지 않는다
    v = decide("pickle_3", {"status": "idle", "updated_at": recent.isoformat(),
                            "reset_at": None, "ticket": None},
               recent, "대기열 티켓", None, "AP022", None)
    check("티켓만 들고 본인 알림 없음 → quiet (자동 배정 보류)",
          v is not None and v["status"] == "quiet")
    ev_stale = {"source": "keyring_4", "status": "doing", "task": "AP022",
                "ts": (n - timedelta(minutes=SELF_EVENT_MAX_MIN + 20)).isoformat()}
    v = decide("keyring_4", {"status": "idle", "updated_at": recent.isoformat(),
                             "reset_at": None, "ticket": None},
               recent, "대기열 티켓", None, "AP022", ev_stale)
    check("본인 알림이 200분 전 + 티켓 보유 → quiet (자동 배정 보류)",
          v is not None and v["status"] == "quiet")
    ev_mid = {"source": "pickle_4", "status": "doing", "task": "AP022",
              "ts": (n - timedelta(minutes=40)).isoformat()}
    v = decide("pickle_4", {"status": "idle", "updated_at": recent.isoformat(),
                            "reset_at": None, "ticket": None},
               recent, "대기열 티켓", None, "AP022", ev_mid)
    check("본인 알림이 40분 전(3시간 안) + 티켓 보유 → working 유지",
          v is not None and v["status"] == "working")
    print("SELF-TEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main() -> int:
    _args = sys.argv[1:]
    _usage = "사용법: worker_status_watcher.py [--self-test]  (무인자=일꾼 상태 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args == ["--self-test"]:
        return _self_test()
    if _args:
        print(_usage, file=sys.stderr); return 2
    # 261229 COMBO-A: 남는 자원을 쓰도록 우선순위를 낮춘다(nice 19). 롤백 WSW_NICE_V1=0
    if _wsw_flag_on("WSW_NICE_V1"):
        try:
            os.nice(19)
        except OSError:
            pass
    # 261229 COMBO-A: 단일 PID flock — 타이머(state_wake)와 직접 호출이 겹쳐도 같은 스캔을
    # 동시에 두 번 돌리지 않는다. 이미 돌고 있으면 상태 파일을 건드리지 않고 바로 끝낸다.
    # 롤백 WSW_SINGLE_FLOCK_V1=0
    if _wsw_flag_on("WSW_SINGLE_FLOCK_V1"):
        lf = None
        try:
            import fcntl
            _WSW_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
            lf = open(_WSW_LOCK_FILE, "a+", encoding="utf-8")
        except OSError:
            lf = None
        if lf is not None:
            try:
                fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                _wsw_skip_log()
                lf.close()
                return 0
            except OSError:
                lf.close()
                return run_once()
            try:
                lf.seek(0); lf.truncate(); lf.write(f"{os.getpid()}\n"); lf.flush()
                return run_once()
            finally:
                try:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
                lf.close()
    return run_once()


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    # 261229 COMBO-A: 이미 마운트돼 있으면 zr_core(0.25초 import)를 안 끌어온다.
    #   NAS 가 빠졌을 때만 zr_core.ensure_nas_mounted 를 불러 기존처럼 RuntimeError 로 멈춘다.
    #   롤백 WSW_FAST_NAS_V1=0 → 예전처럼 항상 import 후 검증.
    if _wsw_flag_on("WSW_FAST_NAS_V1") and os.path.ismount("/mnt/nas_10tb"):
        pass
    else:
        from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
        _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())


