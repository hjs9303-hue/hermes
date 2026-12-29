#!/usr/bin/env python3
"""core_lock.py — 핵심 파일 잠금 해제/재잠금을 한 절차로 (티켓 261215-62)

문제: 잠금(444) 해제는 `chmod 644` 한 줄이라 쉽고, 다시 잠그는 일은 아무도 책임지지
않는다. 그래서 해제한 채로 하루가 지난다.

해법: 해제할 때 반드시 사유와 시간(기본 30분)을 함께 기록하고, 그 시간이 지나면
누군가(5분 점검 묶음)가 자동으로 다시 잠근다. 재잠금은 백업 → 문법검사 → 기준선
해시 갱신 → chmod 444 → 검증까지 한 번에 한다.

사용:
  core_lock.py unlock <파일> --who <이름> --why "<사유>" [--minutes 30] [--force]  # 남이 쥔 파일은 거부
  core_lock.py relock <파일> [--who auto]
  core_lock.py due [--apply]        # 시간 지난 해제를 재잠금(점검 묶음이 부름)
  core_lock.py status [--json]      # 지금 열려 있는 파일과 남은 시간(비차단)
  core_lock.py is-open <파일>       # 유효한 해제 기록이 있으면 0, 없으면 1
  261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1=0 롤백) — 읽기 준비와 쓰기 점유 분리:
  core_lock.py read-prep <파일> [--who <이름>]   # 읽기 준비: 쓰기·상태 변경 없이 가용성만 본다(비차단)
  core_lock.py reserve <파일> --who <이름> --why "<사유>" [--minutes 30]  # 쓰기 점유(state_reservation)
  core_lock.py release <파일> [--who <이름>]     # 쓰기 점유 해제(점유자 본인·auto)
  core_lock.py reservations [--json]            # 현재 쓰기 점유 목록(비차단)

기록: ~/.hermes/state/core_lock_log.jsonl (한 줄 = 한 사건)
기준선: ~/.hermes/protected_core_hashes.json (잠금 대상 목록 겸 해시)
"""
import argparse
import contextlib
import fcntl
import re
import shlex
import datetime
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
LOG = Path(os.environ.get("CORE_LOCK_LOG", HOME / ".hermes/state/core_lock_log.jsonl"))
QUEUE_ROOT = Path(os.environ.get("CORE_LOCK_QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐"))
BASELINE = HOME / ".hermes/protected_core_hashes.json"
BACKUP_DIR = HOME / ".hermes/backups/core_relock"
DEFAULT_MINUTES = 30

# ---- 261226-PREVENTIVE-3GUARDS: RTC-03 인라인 80줄+ 기준선 초과 사전 점검 ----
# policy_gate.py 의 RTC-03 과 같은 기준(policy_baseline.json rule_to_code.RTC-03.files)을
# 무거운 policy_gate import 없이 경량으로 미리 본다. 기본은 경고만(재잠금은 진행),
# 차단은 RTC03_PRECHECK_BLOCK=1 일 때만. 끄기(롤백)는 RTC03_PRECHECK_V1=0.
RTC03_MIN_LINES = 80
RTC03_PRECHECK_BASELINE = Path(os.environ.get("RTC03_PRECHECK_BASELINE", str(HOME / ".hermes/state/policy_baseline.json")))
RTC03_DASHBOARD_DIR = Path(os.environ.get("RTC03_PRECHECK_DASH_DIR", str(HOME / ".hermes/services/runtime/dashboard")))
RTC03_DASH_EXCLUDE = {"backups", "_backups", "backup_evidence", "_staging", "_modular_bak_20261220",
                      "_bak_archive", "_bak_archive_shift", ".ruff_cache", "__pycache__", ".release_locks", ".git"}
RTC03_BLOCK_RE = re.compile(r"<(script|style)([^>]*)>(.*?)</\1>", re.S | re.I)
LOCKED_MODE = 0o444
OPEN_MODE = 0o644

# ══════════════════ 261228 묶음G BASE-SHA-WARN: relock 시점에 unlock 당시 sha256 대조 (롤백: CORE_LOCK_BASE_SHA_WARN_V1=0) ══════════════════
#  free_llm_helper.py 덮어쓰기 사고(15:18 unlock → 15:19 relock 때 다른 사본으로 교체) 재발 방지용 경고 1줄.
#  unlock 기록에 파일 내용 sha256을 남기고, relock 때 내용이 unlock 당시와 다르면 경고만 남긴다(차단 없음).
#  기본 ON(=1): CORE_LOCK_BASE_SHA_WARN_V1=0 일 때만 끔(261228 기본 0→1 전환). 켜져도 chmod/기준선/로그 외 동작 변화 0.
BASE_SHA_WARN_FLAG = "CORE_LOCK_BASE_SHA_WARN_V1"


def base_sha_warn_enabled():
    return os.getenv(BASE_SHA_WARN_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _unlock_sha_now(p):
    """unlock 기록에 남길 파일 내용 sha256(읽기 실패는 빈 값)."""
    try:
        return sha(p)
    except Exception:
        return ""


# ══════════════════ 261228 HOTFILE-LOCK: 실행 스크립트(.sh) +x 보존 (롤백: CORE_LOCK_EXEC_KEEP_V1=0) ══════════════════
#  drive_box_0token_sync.sh 처럼 cron 이 직접 실행(flock … script.sh)하는 보호 파일을 444 로 잠그면
#  실행 비트가 사라져 다음 크론 회차가 Permission denied 로 실패한다. 원래 +x(0o111)가 있던 파일이나
#  .sh/.bash 스크립트는 잠글 때 555, 열 때 755 로 모드를 유지한다. =0 이면 예전처럼 444/644 고정(롤백).
EXEC_KEEP_FLAG = "CORE_LOCK_EXEC_KEEP_V1"


def exec_keep_enabled():
    return os.getenv(EXEC_KEEP_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _mode_keep_exec(path, base_mode):
    """실행 스크립트면 base_mode 에 +x 를 보존한다(롤백 =0 이면 base_mode 그대로 = 예전 444/644)."""
    if not exec_keep_enabled():
        return base_mode
    try:
        if (os.stat(path).st_mode & 0o111) or str(path).lower().endswith((".sh", ".bash")):
            return base_mode | 0o111
    except Exception:
        pass
    if str(path).lower().endswith((".sh", ".bash")):
        return base_mode | 0o111
    return base_mode

# ══════════════════ 261227 IDEA-2: 읽기 준비(read_prep) ↔ 쓰기 점유(state_reservation) 분리 ══════════════════
#  (Lockable Resources 원리 · 롤백: CORE_LOCK_RW_SPLIT_V1=0 → 아래 가드 전부 비활성, 기존 동작 그대로)
#  - 읽기 준비/상태 조회(read_prep · status · reservations)는 비차단·읽기 전용 — 상태를 바꾸지 않는다.
#  - 쓰기 점유(state_reservation)는 state/core_lock_reservations.json 에 flock + os.replace 로 원자적 기록.
#  - unlock: 점유를 잡은 뒤에만 상태 전이(chmod/로그). 다른 일꾼의 활성 점유·활성 해제와 충돌하면 상태 무변경 거부.
#  - relock: 다른 일꾼의 활성 점유가 남아 있으면 상태 전이 거부(auto·점유자 본인 예외). 성공 시 점유 해제.
RW_SPLIT_FLAG = "CORE_LOCK_RW_SPLIT_V1"
RESERVATIONS = Path(os.environ.get("CORE_LOCK_RESERVATIONS", str(HOME / ".hermes/state/core_lock_reservations.json")))
RESERVATIONS_LOG = Path(os.environ.get("CORE_LOCK_RESERVATIONS_LOG", str(HOME / ".hermes/state/core_lock_reservations_log.jsonl")))
STATE_LOCK_TIMEOUT = 2.0


def rw_split_enabled():
    """롤백: CORE_LOCK_RW_SPLIT_V1=0(또는 false/off/no) → 분리 가드 전부 비활성(기존 동작 그대로)."""
    return os.getenv(RW_SPLIT_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


@contextlib.contextmanager
def _state_guard(timeout=STATE_LOCK_TIMEOUT):
    """예약 상태 파일의 원자적 갱신용 배타 락(flock, 비블로킹 재시도). yield got(bool)."""
    RESERVATIONS.parent.mkdir(parents=True, exist_ok=True)
    fh = open(str(RESERVATIONS) + ".lock", "a+")
    got = False
    t0 = time.monotonic()
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except OSError:
                if time.monotonic() - t0 >= timeout:
                    break
                time.sleep(0.02)
        yield got
    finally:
        if got:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
        fh.close()


def _load_reservations():
    """예약 상태 읽기(비차단·읽기 전용). 쓰기는 os.replace 원자적 치환이라 부분 읽기가 생기지 않는다."""
    if RESERVATIONS.exists():
        try:
            d = json.loads(RESERVATIONS.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("reservations"), dict):
                return d
        except Exception:
            pass
    return {"version": 1, "reservations": {}}


def _save_reservations(data, locked=False):
    """원자적 쓰기(tmp + os.replace). locked=False 면 내부에서 배타 락을 잡는다."""
    if not locked:
        with _state_guard() as got:
            if not got:
                return False
            return _save_reservations(data, locked=True)
    RESERVATIONS.parent.mkdir(parents=True, exist_ok=True)
    data = dict(data)
    data["version"] = 1
    data["updated_at"] = ts()
    tmp = RESERVATIONS.with_name("%s.tmp.%d" % (RESERVATIONS.name, os.getpid()))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, RESERVATIONS)
    return True


def _res_log(entry):
    try:
        RESERVATIONS_LOG.parent.mkdir(parents=True, exist_ok=True)
        e = dict(entry)
        e.setdefault("at", ts())
        with open(RESERVATIONS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _active_reservation(recs, path, now_dt=None):
    rec = (recs or {}).get(path)
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec.get("deadline") or "")
    except Exception:
        return None
    cur = now_dt or now()
    return rec if cur < dl else None


def _live_open_other(path, who, now_dt=None):
    """같은 파일의 살아 있는 해제 기록 중 다른 일꾼(who)의 것 → 동시 쓰기 충돌."""
    rec = open_records().get(_norm(path))
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec.get("deadline") or "")
    except Exception:
        return None
    cur = now_dt or now()
    if cur >= dl:
        return None
    holder = str(rec.get("who") or "").strip()
    if holder and holder != str(who or "").strip():
        return rec
    return None


def read_prep(path, who="", why=""):
    """읽기 준비: 쓰기·상태 변경 없이 '지금 쓸 수 있는가'만 본다(비차단 — 항상 ok=True, blocking=False)."""
    p = Path(path)
    out = {"ok": True, "blocking": False, "mode": "read_prep", "path": _norm(p), "exists": p.exists(),
           "write_open": is_write_open(p), "who": str(who or ""), "rw_split": rw_split_enabled(),
           "reservation": None, "open_record": None, "ticket_holders": [], "would_block": False,
           "block_reason": "", "next": "proceed"}
    try:
        if p.exists():
            out["file_mode"] = oct(os.stat(p).st_mode & 0o777)
            _hs_all = file_holders(p, include_stale=True)
            out["ticket_holders"] = [h for h in _hs_all if not h.get("stale")]
            _stale_hs = [h for h in _hs_all if h.get("stale")]
            if _stale_hs:
                out["stale_holders"] = _stale_hs
        rec = valid_open(p)
        if rec:
            out["open_record"] = {"who": rec.get("who"), "deadline": rec.get("deadline"), "why": rec.get("why")}
        if not out["rw_split"]:
            return out
        key = out["path"]
        rr = _active_reservation(_load_reservations().get("reservations") or {}, key)
        w = str(who or "").strip()
        other_res = bool(rr and str(rr.get("who") or "").strip() != w)
        if rr:
            out["reservation"] = {"who": rr.get("who"), "deadline": rr.get("deadline"), "why": rr.get("why")}
        other_open = _live_open_other(p, who)
        if other_res:
            out["would_block"] = True
            out["block_reason"] = "WRITE_CONFLICT"
            out["next"] = "wait_or_other_holder"
        elif other_open:
            out["would_block"] = True
            out["block_reason"] = "WRITE_OPEN_BY_OTHER"
            out["next"] = "wait_until_relock"
        elif p.exists() and not out["write_open"]:
            out["next"] = "unlock"
        return out
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        return out


def reserve_write(path, who, why, minutes=DEFAULT_MINUTES):
    """쓰기 점유(state_reservation) 획득. 다른 일꾼의 활성 점유·활성 해제와 충돌하면 상태 무변경으로 거부."""
    if not rw_split_enabled():
        return {"ok": True, "skipped": True, "reason": "CORE_LOCK_RW_SPLIT_V1=0", "reservation": None}
    p = Path(path)
    key = _norm(p)
    w = str(who or "").strip() or "unknown"
    if not str(why or "").strip():
        return {"ok": False, "error": "사유(--why)가 비어 있음 — 점유는 사유 없이 기록되지 않습니다",
                "state_changed": False, "path": key}
    with _state_guard() as got:
        if not got:
            return {"ok": False, "error": "STATE_LOCK_TIMEOUT — 점유 상태 잠금 실패(상태 무변경)",
                    "state_changed": False, "path": key}
        data = _load_reservations()
        recs = data.setdefault("reservations", {})
        cur = now()
        for k in list(recs.keys()):
            if not _active_reservation(recs, k, cur):
                recs.pop(k, None)
        rr = recs.get(key)
        if rr and str(rr.get("who") or "").strip() != w:
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼이 쓰기 점유 중 — 상태 전이 금지",
                    "conflict": True, "holder": rr.get("who"), "deadline": rr.get("deadline"),
                    "why": rr.get("why"), "state_changed": False, "path": key}
        other_open = _live_open_other(p, w, cur)
        if other_open and str(other_open.get("who") or "").strip() not in ("", w):
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼이 해제 중(쓰기 연 상태) — 상태 전이 금지",
                    "conflict": True, "holder": other_open.get("who"), "deadline": other_open.get("deadline"),
                    "state_changed": False, "path": key}
        deadline = (cur + datetime.timedelta(minutes=int(minutes))).isoformat(timespec="seconds")
        rec = {"who": w, "why": str(why).strip(), "acquired_at": cur.isoformat(timespec="seconds"),
               "deadline": deadline, "minutes": int(minutes), "kind": "write"}
        recs[key] = rec
        if not _save_reservations(data, locked=True):
            return {"ok": False, "error": "STATE_SAVE_FAILED — 상태 무변경", "state_changed": False, "path": key}
        _res_log({"action": "reserve", "file": key, "who": w, "why": rec["why"], "deadline": deadline})
        return {"ok": True, "path": key, "reservation": rec, "state_changed": True, "conflict": False}


def release_reservation(path, who="", why=""):
    """쓰기 점유 해제(점유자 본인 또는 auto). 다른 일꾼의 점유는 풀 수 없다."""
    if not rw_split_enabled():
        return {"ok": True, "skipped": True, "reason": "CORE_LOCK_RW_SPLIT_V1=0"}
    key = _norm(path)
    w = str(who or "").strip()
    with _state_guard() as got:
        if not got:
            return {"ok": False, "error": "STATE_LOCK_TIMEOUT", "state_changed": False, "path": key}
        data = _load_reservations()
        recs = data.setdefault("reservations", {})
        rr = recs.get(key)
        if not rr:
            return {"ok": True, "released": False, "reason": "no_reservation", "path": key, "state_changed": False}
        holder = str(rr.get("who") or "").strip()
        if w not in ("", "auto") and holder != w:
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼의 점유는 풀 수 없음", "holder": holder,
                    "state_changed": False, "path": key}
        recs.pop(key, None)
        _save_reservations(data, locked=True)
        _res_log({"action": "release", "file": key, "who": w or "auto", "holder": holder, "why": str(why or "")[:120]})
        return {"ok": True, "released": True, "path": key, "holder": holder, "state_changed": True}


def list_reservations():
    recs = (_load_reservations().get("reservations") or {}) if rw_split_enabled() else {}
    cur = now()
    rows = []
    for f, r in recs.items():
        left = None
        try:
            left = round((datetime.datetime.fromisoformat(r["deadline"]) - cur).total_seconds() / 60, 1)
        except Exception:
            pass
        if left is not None and left <= 0:
            continue
        rows.append({"file": f, "who": r.get("who"), "why": r.get("why"), "deadline": r.get("deadline"), "minutes_left": left})
    return {"ok": True, "enabled": rw_split_enabled(), "count": len(rows), "reservations": rows}


def _relock_conflict(path, who):
    """relock 상태 전이 차단 검사 — 다른 일꾼의 활성 쓰기 점유가 남아 있으면 거부(auto 예외)."""
    if not rw_split_enabled():
        return None
    key = _norm(path)
    w = str(who or "").strip()
    rr = _active_reservation(_load_reservations().get("reservations") or {}, key)
    if not rr:
        return None
    holder = str(rr.get("who") or "").strip()
    if w != "auto" and holder and holder != w:
        return {"error": "WRITE_CONFLICT: 다른 일꾼(%s)의 활성 쓰기 점유 — 재잠금(상태 전이) 금지" % holder,
                "holder": holder, "deadline": rr.get("deadline"), "path": key}
    return None


def _safe_hint_enabled():
    """GATE_SAFE_HINT_V1=0(또는 false/off/no)이면 대체 명령 안내를 끈다(기존 출력 그대로 롤백)."""
    return os.getenv("GATE_SAFE_HINT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _with_safe_alt(res, alt):
    """차단 응답에 안전한 대체 명령 1줄(safe_alt)을 붙인다. 기존 필드·문구는 그대로 둔다."""
    if _safe_hint_enabled() and isinstance(res, dict) and not res.get("ok") and alt:
        res["safe_alt"] = alt
    return res


def now():
    return datetime.datetime.now().astimezone()


def ts():
    return now().isoformat(timespec="seconds")


def _log(entry):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("at", ts())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _events():
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def baseline():
    if not BASELINE.exists():
        return {}
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _realpath_v1_enabled():
    """CORE_LOCK_REALPATH_V1=0 이면 예전 경로 비교(별칭 미해석) 그대로(롤백)."""
    return os.getenv("CORE_LOCK_REALPATH_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _realpath(p):
    """261227-04: os.path.realpath 로 심볼릭 링크·상대경로 별칭을 실제 파일 경로 하나로 정규화."""
    raw = str(p).strip().strip('"').strip("'")
    try:
        return os.path.realpath(os.path.expanduser(raw))
    except Exception:
        return raw


def _norm(p):
    """기준선은 절대경로 문자열로 들고 있다. 같은 파일인지 절대경로로 맞춘다."""
    try:
        if _realpath_v1_enabled():
            return _realpath(p)
        return str(Path(p).resolve())
    except Exception:
        return str(p)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_write_open(path):
    try:
        return bool(os.stat(path).st_mode & 0o222)
    except Exception:
        return False


def open_records():
    """파일별로 지금 살아 있는 해제 기록(가장 최근 unlock, 그 뒤 relock 없음)."""
    live = {}
    for ev in _events():
        f = ev.get("file")
        if not f:
            continue
        if ev.get("action") == "unlock":
            live[f] = ev
        elif ev.get("action") == "relock":
            live.pop(f, None)
    return live


def valid_open(path):
    """사유 기록이 있고 아직 시간 안이면 그 기록을 돌려준다. 아니면 None."""
    rec = open_records().get(_norm(path))
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec["deadline"])
    except Exception:
        return None
    return rec if now() < dl else None



def _same_file(candidate, target):
    """files 표기(맨이름·상대경로·절대경로·~)가 같은 파일인지 본다 (261220-1111).
    261227-04 CORE_LOCK_REALPATH_V1=1: os.path.realpath 로 정규화해 심볼릭 링크·상대경로 별칭도
    같은 물리 파일로 본다(별칭으로 잠금 우회·이중 작업 차단). 0 이면 예전 비교 그대로(롤백)."""
    cand = str(candidate).strip().strip('"').strip("'")
    if not cand:
        return False
    tgt = Path(target)
    if not _realpath_v1_enabled():
        if "/" not in cand:
            return cand == tgt.name
        cp = Path(cand).expanduser()
        if cp.is_absolute():
            return _norm(cp) == _norm(tgt)
        # scripts/x.py 같은 상대 표기는 절대경로 끝부분과 맞으면 같은 파일로 본다.
        return str(tgt).endswith("/" + cand.lstrip("./"))
    tgt_real = _realpath(tgt)
    if "/" not in cand:
        # 맨이름은 실제 파일 이름(심볼릭 링크면 링크가 가리키는 실제 이름)과도 비교한다.
        return cand == os.path.basename(tgt_real) or cand == tgt.name
    cp = os.path.expanduser(cand)
    if os.path.isabs(cp):
        return _realpath(cp) == tgt_real
    # 상대 표기: 현재 폴더·~/.hermes·~/.hermes/scripts 기준 realpath 로 먼저 대조하고,
    # 그래도 없으면 실제 경로 끝부분으로 대조한다(scripts/x.py · zr_modules/x.py 등).
    try:
        _cwd = os.getcwd()
    except Exception:
        _cwd = ""
    bases = (_cwd, str(HOME / ".hermes"), str(HOME / ".hermes" / "scripts"), str(tgt.parent))
    for base in bases:
        try:
            if _realpath(os.path.join(base, cp)) == tgt_real:
                return True
        except Exception:
            continue
    rel = cand[2:] if cand.startswith("./") else cand
    return tgt_real.endswith("/" + rel)

def _flat_scan_v1_enabled():
    """CORE_LOCK_FLAT_V1=0 이면 예전처럼 진행중/*/*.md(하위폴더)만 본다(롤백)."""
    return os.getenv("CORE_LOCK_FLAT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# ══════════════════ 261228 STRUCT_WASTE_FIX 슬롯3: 검증 게이트 파일의 배타 잠금 분리 ══════════════════
# 현상: 실제 고치는 파일은 invest.html 인데 티켓 files: 에 검증/실행 전용 스크립트
#       (ui_dynamic_gate.py · policy_gate.py · app_deep_qa.py …)가 함께 적혀 있어서,
#       file_holders() 가 그 스크립트를 '배타 수정 잠금'으로 쥐고 다른 슬롯을 FILE_HELD 로 막았다.
# 해결: 티켓에 target_file/target 이 따로 있으면 그 게이트 스크립트는 잠금 목록에서 뺀다.
#       단, 티켓 target 자체가 게이트 파일이면(게이트를 고치는 티켓) 예전처럼 정상 잠금한다.
# 롤백: LOCK_EXCLUDE_VERIFY_GATES_V1=0 (1초, 기존 동작 100% 그대로)
READONLY_VERIFY_GATES = frozenset({
    "ui_dynamic_gate.py", "pre_deploy_ui_gate.py", "policy_gate.py", "run_all_gates.py",
    "app_deep_qa.py", "done_exit_hard_gate.py", "patch_verify_" + "gate.py",
    "ui_smoke_390.py", "compound_bypass_audit.py", "zero_shift_qa.py",
})
VERIFY_GATE_EXCLUDE_FLAG = "LOCK_EXCLUDE_VERIFY_GATES_V1"


def verify_gate_exclude_enabled():
    """롤백: LOCK_EXCLUDE_VERIFY_GATES_V1=0 → 검증 게이트 제외 없음(기존 동작)."""
    return os.getenv(VERIFY_GATE_EXCLUDE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def is_verify_gate_name(token):
    """이 표기가 읽기/실행 전용 검증 게이트 스크립트인가(맨이름 기준)."""
    s = str(token or "").strip().strip('"').strip("'").replace("\\", "/")
    if not s:
        return False
    return s.rsplit("/", 1)[-1].lower() in READONLY_VERIFY_GATES


def _declared_targets(meta):
    """티켓이 '고칠 대상'으로 선언한 target_file/target 표기 목록."""
    out = []
    for key in ("target_file", "target"):
        raw = str((meta or {}).get(key) or "")
        for x in raw.replace(";", ",").replace("|", ",").split(","):
            x = x.strip().strip('"').strip("'")
            if x:
                out.append(x)
    return out


def strip_verify_gate_locks(names, meta):
    """잠금 목록에서 검증 게이트를 뺀다(티켓 target 이 그 게이트면 유지).

    - target_file/target 이 비어 있으면(대상 미기재) 게이트가 실제 대상일 수 있으므로 그대로 둔다.
    - target 이 게이트 파일이면 그 게이트 하나는 정상 잠금한다(다른 게이트는 여전히 제외).
    """
    names = list(names or [])
    if not verify_gate_exclude_enabled():
        return names
    tgts = _declared_targets(meta)
    if not tgts:
        return names
    keep_gates = {t.replace("\\", "/").rsplit("/", 1)[-1].lower() for t in tgts if is_verify_gate_name(t)}
    out = []
    for n in names:
        if is_verify_gate_name(n):
            base = str(n).strip().strip('"').strip("'").replace("\\", "/").rsplit("/", 1)[-1].lower()
            if base in keep_gates:
                out.append(n)
            continue
        out.append(n)
    return out


# ══════════════════ 261228 체감K STALE-RELEASE: 만료 lease + 무응답( reclaim_asked / 만료 후 N분 무활동 ) 죽은 문고리 자동 해제 ══════════════════
#  배경: lease_until 이 이미 만료됐고 reclaim_asked_at 이 붙은(또는 만료 후 N분 넘게 무활동인) 죽은 티켓이
#        진행중/ 에 남아 file_holders() 가 계속 FILE_HELD 로 막아 급한 수리를 못 하게 했다(261227-460 -> timer_hub_core038.py).
#  규칙: (1) lease_until 이 미래(살아있는 lease)면 절대 해제 금지.
#        (2) lease_until 이 없거나 못 읽으면 해제 금지(보수적).
#        (3) lease 만료 + 티켓 mtime 이 N분(기본 15)보다 오래 무활동 이고,
#            [reclaim_asked_at 이 ask 유예(기본 10분) 지났거나 lease 만료 후 N분 초과] 일 때만 stale.
#        stale 보유자는 file_holders() 기본 반환에서 빠지고(다른 소비자 free_preflight·work_core 도 자동 일관),
#        unlock() 은 stale_holder 경고를 결과·로그에 남긴다.
#  롤백: CORE_LOCK_STALE_RELEASE_V1=0 (기존 동작 100% 그대로)
STALE_RELEASE_FLAG = "CORE_LOCK_STALE_RELEASE_V1"
STALE_GRACE_ENV = "CORE_LOCK_STALE_GRACE_MIN"
STALE_ASK_GRACE_ENV = "CORE_LOCK_STALE_ASK_GRACE_MIN"


def stale_release_enabled():
    return os.getenv(STALE_RELEASE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _stale_minutes(env_name, default_min):
    try:
        v = float(os.getenv(env_name, str(default_min)))
        return v if v >= 0 else float(default_min)
    except Exception:
        return float(default_min)


def _iso_dt_local(raw):
    try:
        s = str(raw or "").strip().strip('"').strip("'")
        if not s:
            return None
        d = datetime.datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=now().tzinfo)
    except Exception:
        return None


def _stale_holder_state(meta, fpath, cur=None):
    """진행중 티켓이 죽은 문고리인지 판정 -> (stale: bool, reason: str). 살아있는 lease·최근 활동은 절대 stale 아님."""
    if not stale_release_enabled():
        return False, ""
    cur = cur or now()
    lease = _iso_dt_local(meta.get("lease_until"))
    if lease is None or cur < lease:
        return False, ""        # lease 없음/못 읽음 또는 살아있는 lease -> 절대 해제 금지
    grace = datetime.timedelta(minutes=_stale_minutes(STALE_GRACE_ENV, 15))
    ask_grace = datetime.timedelta(minutes=_stale_minutes(STALE_ASK_GRACE_ENV, 10))
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(str(fpath)), tz=cur.tzinfo)
    except Exception:
        return False, ""        # mtime 확인 불가 -> 보수적으로 해제 안 함
    if (cur - mtime) < grace:
        return False, ""        # 최근 활동 있음 -> 절대 해제 금지
    asked = _iso_dt_local(meta.get("reclaim_asked_at"))
    expired_for = cur - lease
    if asked is not None and (cur - asked) >= ask_grace:
        return True, "lease_expired+reclaim_asked(%dm, expired %dm)" % (
            int((cur - asked).total_seconds() // 60), int(expired_for.total_seconds() // 60))
    if expired_for >= grace:
        return True, "lease_expired_%dm_no_activity" % int(expired_for.total_seconds() // 60)
    return False, ""


def file_holders(path, include_stale=False):
    """진행중 티켓 중 이 파일을 files/target_file로 쥔 목록을 돌려준다.

    261228 체감K: lease 만료 + reclaim_asked/무활동으로 죽은 문고리(stale)는 기본 반환에서 빼서
    FILE_HELD 오탐을 막는다(include_stale=True 면 stale 도 함께, stale=True 표시). 롤백 CORE_LOCK_STALE_RELEASE_V1=0.
    """
    holders = []
    if _realpath_v1_enabled():
        # 261227-04: 심볼릭 링크·상대경로로 넘어온 대상도 실제 파일 기준으로 보유자를 찾는다.
        path = _realpath(path)
    root = QUEUE_ROOT / "진행중"
    if not root.exists():
        return holders
    _cands = list(root.glob("*/*.md"))
    if _flat_scan_v1_enabled():
        # 261227 CORE_LOCK_FLAT_V1: 진행중/ 루트에 평평하게 놓인 티켓도 함께 본다.
        _cands += list(root.glob("*.md"))
    for f in _cands:
        try:
            head = f.open("rb").read(4096).decode("utf-8", "ignore")
        except Exception:
            continue
        meta = {}
        for key in ("id", "title", "files", "target_file", "claimed_by", "leased_by",
                    "lease_until", "reclaim_asked_at"):
            m = re.search(r"^" + key + r":\s*(.+)$", head, re.M)
            if m:
                meta[key] = m.group(1).strip().strip('"')
        names = []
        for key in ("files", "target_file"):
            names += [x.strip() for x in meta.get(key, "").split(",") if x.strip()]
        # 261228 슬롯3: 읽기/실행 전용 검증 게이트는 배타 잠금을 쥐지 않는다(롤백 LOCK_EXCLUDE_VERIFY_GATES_V1=0).
        names = strip_verify_gate_locks(names, meta)
        if any(_same_file(n, path) for n in names):
            _owner = (f.parent.name if f.parent != root else
                      (meta.get("claimed_by") or meta.get("leased_by") or root.name))
            _h = {"owner": _owner, "id": meta.get("id", ""),
                  "title": meta.get("title", f.name)[:80],
                  "claimed_by": meta.get("claimed_by", "")}
            if stale_release_enabled():
                _stale, _why = _stale_holder_state(meta, f)
                _h["lease_until"] = meta.get("lease_until", "")
                _h["stale"] = bool(_stale)
                if _stale:
                    _h["stale_reason"] = _why
                if _stale and not include_stale:
                    continue
            holders.append(_h)
    return holders

# ══════════════════ 261229 WC3_PRE_EDIT_HOOK: unlock → 3단계 pre_edit 훅(중간 경보 + 자동 백업 1벌) 직결 ══════════════════
#  모든 일꾼이 core_lock.py unlock 으로 파일을 열 때 자동으로 work_core_3stage_v1.hook("pre_edit", ...) 를 실행한다.
#  경고·백업 전용 · 예외 안전 — 어떤 경우에도 정상 unlock/relock 을 막지 않는다.
#  롤백(1초): CORE_LOCK_WC3_HOOK_V1=0 (또는 WORK_CORE_3STAGE_V1=0)
def _wc3_hook_enabled():
    return os.getenv("CORE_LOCK_WC3_HOOK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _wc3_pick_ticket(who, holders):
    """pre_edit 훅에 넘길 티켓 ID — env WORK_CORE_TICKET 우선, 없으면 이 파일을 쥔 티켓(보유자 우선)."""
    t = (os.getenv("WORK_CORE_TICKET") or "").strip()
    if t:
        return t
    hs = [h for h in (holders or []) if isinstance(h, dict)]
    mine = [h for h in hs if h.get("claimed_by") == (who or "") or h.get("owner") == (who or "")]
    pick = (mine or hs or [{}])[0]
    return str(pick.get("id") or "").strip()


def _wc3_pre_edit_hook(path, who, why="", holders=None):
    """unlock 직결 — work_core_3stage_v1.hook('pre_edit') 실행 결과 요약(경고·백업 전용, 예외 안전)."""
    if not _wc3_hook_enabled():
        return None
    try:
        _scripts = str(Path(__file__).resolve().parent)
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import work_core_3stage_v1 as _wc3
        _res = _wc3.hook("pre_edit", target=str(path), ticket=_wc3_pick_ticket(who, holders),
                         worker=str(who or ""), do_backup=True)
        if isinstance(_res, dict):
            _pm = _res.get("path_mutex") or {}
            _lf = _res.get("lease_fence") or {}
            return {"ok": bool(_res.get("ok", True)), "ms": _res.get("ms"),
                    "alerts": list(_res.get("alerts") or [])[:5],
                    "write_blocked": bool(_res.get("write_blocked")),
                    "block_reason": _res.get("block_reason", ""),
                    "lease_fence": {"allowed": _lf.get("allowed"), "reason": _lf.get("reason"), "blocked": _lf.get("blocked")},
                    "path_mutex": {"acquired": _pm.get("acquired"), "queued": _pm.get("queued"), "conflicts": _pm.get("conflicts")},
                    "backup": [{"ok": b.get("ok"), "path": b.get("path"), "skipped_duplicate": bool(b.get("skipped_duplicate"))}
                               for b in (_res.get("backup") or []) if isinstance(b, dict)]}
    except Exception as e:  # noqa: BLE001 — 경고·백업 전용, 정상 unlock 을 막지 않는다
        return {"ok": False, "error": ("%s: %s" % (type(e).__name__, e))[:160]}


def _wc3_path_mutex_release(who, holders=None):
    """relock 직결 — 파일 경로 순차 잠금 해제(티켓 owner + worker:who 후보). 예외 안전·반환만."""
    if not _wc3_hook_enabled():
        return None
    try:
        _scripts = str(Path(__file__).resolve().parent)
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import work_core_3stage_v1 as _wc3
        cands = []
        t = _wc3_pick_ticket(who, holders)
        if t:
            cands.append(t)
        if who:
            cands.append("worker:%s" % who)
        _res = _wc3.hook("path_mutex_release", owners=cands)
        if isinstance(_res, dict):
            return {"released": _res.get("released") or [], "promoted": _res.get("promoted") or []}
    except Exception:
        return None
    return None


def unlock(path, who, why, minutes, force=False):
    p = Path(path)
    if not p.exists():
        return _with_safe_alt({"ok": False, "error": "파일 없음: %s" % p},
                              "ls -l %s ~/.hermes/scripts/%s  # 실제 경로 확인 후 다시 unlock" % (
                                  shlex.quote(str(p)), shlex.quote(p.name)))
    if not why or not str(why).strip():
        return _with_safe_alt(
            {"ok": False, "error": "사유(--why)가 비어 있음 — 사유 없는 해제는 기록되지 않습니다"},
            "python3 ~/.hermes/scripts/core_lock.py unlock %s --who %s --why \"<사유>\"" % (
                shlex.quote(str(p)), shlex.quote(str(who or "unknown"))))
    _holders_all = file_holders(p, include_stale=True)
    stale_holders = [h for h in _holders_all if h.get("stale")]
    holders = [h for h in _holders_all if not h.get("stale")]
    others = [h for h in holders if h["owner"] != (who or "") and h.get("claimed_by") != (who or "")]
    if others and not force:
        _owner = str(others[0].get("owner") or "")
        _held_alt = ("python3 ~/.hermes/scripts/core_lock.py status --json  # 보유자 확인%s → "
                     "본인 일이면 --who <보유자>, 아니면 해제 만료 후 재시도") % (
                         (" (지금 보유자: %s)" % _owner) if _owner else "")
        return _with_safe_alt(
            {"ok": False, "error": "FILE_HELD: 다른 일꾼이 이 파일을 쥐고 있어요. 본인 일이면 --who를 맞추고, 정말 열어야 하면 --force를 붙이세요",
             "file": _norm(p), "holders": others}, _held_alt)
    # 261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1): 쓰기 점유(state_reservation) 획득이 성공해야만 상태 전이.
    _rsv = None
    if rw_split_enabled():
        _rsv = reserve_write(p, who, why, minutes)
        if not _rsv.get("ok"):
            _alt = ("python3 ~/.hermes/scripts/core_lock.py reservations --json  # 점유자 확인%s → 만료 후 재시도"
                    % ((" (지금 점유자: %s)" % _rsv.get("holder")) if _rsv.get("holder") else ""))
            return _with_safe_alt({"ok": False, "error": _rsv.get("error"), "conflict": True,
                                   "holder": _rsv.get("holder"), "deadline": _rsv.get("deadline"),
                                   "file": _norm(p), "state_changed": False}, _alt)
    rec = {
        "action": "unlock",
        "file": _norm(p),
        "who": who or "unknown",
        "why": str(why).strip(),
        "minutes": int(minutes),
        "deadline": (now() + datetime.timedelta(minutes=int(minutes))).isoformat(timespec="seconds"),
        "holders": holders, "forced": bool(force and others),
        "sha256": _unlock_sha_now(p),
    }
    if stale_holders:
        rec["stale_holders"] = stale_holders
    mode_before = oct(os.stat(p).st_mode & 0o777)
    os.chmod(p, _mode_keep_exec(p, OPEN_MODE))
    _log(rec)
    _out = {"ok": True, "file": rec["file"], "mode_before": mode_before,
            "mode_after": oct(os.stat(p).st_mode & 0o777),
            "deadline": rec["deadline"], "minutes": int(minutes), "holders": holders, "forced": rec["forced"]}
    if stale_holders:
        _out["stale_holders"] = stale_holders
        _out["stale_holder"] = "STALE_RELEASED: " + ", ".join(
            "%s(%s:%s)" % (h.get("id", ""), h.get("claimed_by") or h.get("owner", ""), h.get("stale_reason", ""))
            for h in stale_holders[:5])
    if rw_split_enabled() and _rsv and _rsv.get("reservation"):
        _out["state_reservation"] = _rsv["reservation"]
    # 261229 WC3_PRE_EDIT_HOOK: 파일을 여는 순간 3단계 pre_edit 훅 — 중간 충돌 경보 + 자동 백업 1벌(경고 전용, 정상 unlock 무영향).
    _wc3_pe = _wc3_pre_edit_hook(p, who, why, holders=holders)
    if _wc3_pe is not None:
        _out["wc3_pre_edit"] = _wc3_pe
    return _out


HUB_GUARD_BASELINE = HOME / ".hermes/state/hub_guard_baseline.json"
HUB_GUARD_FILES = {
    str(HOME / ".hermes/services/runtime/dashboard/shared/app-shell.js"): "shared/app-shell.js",
    str(HOME / ".hermes/services/runtime/dashboard/shared/paper-tokens.css"): "shared/paper-tokens.css",
    str(HOME / ".hermes/scripts/queue_board.py"): "scripts/queue_board.py",
}


def _hub_guard_reconcile(key):
    """261226-T4: HUB_GUARD 대상 공용 허브 파일이면 444 재잠금된 지금 해시를 hub_guard_baseline 에 수용."""
    gkey = HUB_GUARD_FILES.get(key)
    if not gkey or not HUB_GUARD_BASELINE.exists():
        return ""
    base = json.loads(HUB_GUARD_BASELINE.read_text(encoding="utf-8"))
    files = base.get("files") if isinstance(base.get("files"), dict) else {}
    cur = sha(key)
    if (files.get(gkey) or {}).get("sha256") == cur:
        return ""
    files[gkey] = {"path": key, "sha256": cur, "locked_at": now().strftime("%Y-%m-%dT%H:%M:%S%z")}
    base["version"] = 1
    base["files"] = files
    base["updated_at"] = now().strftime("%Y-%m-%dT%H:%M:%S%z")
    tmp = HUB_GUARD_BASELINE.with_name(HUB_GUARD_BASELINE.name + ".tmp")
    tmp.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, HUB_GUARD_BASELINE)
    return gkey


def rtc03_precheck_enabled():
    """RTC03_PRECHECK_V1=0 이면 사전 점검 끄기(롤백)."""
    return os.getenv("RTC03_PRECHECK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def rtc03_precheck_block():
    """RTC03_PRECHECK_BLOCK=1 일 때만 기준선 초과 파일 재잠금을 막는다(기본 경고만)."""
    return os.getenv("RTC03_PRECHECK_BLOCK", "0").strip().lower() in ("1", "true", "on", "yes")


def _rtc03_count_inline(path):
    try:
        t = Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    n = 0
    for m in RTC03_BLOCK_RE.finditer(t):
        if "src=" in (m.group(2) or "").lower():
            continue
        if "data-inline=" in (m.group(2) or "").lower():
            continue  # 261227 빌드 인라인 블록(study)은 신규 인라인 중복 아님
        if (m.group(3) or "").count("\n") + 1 >= RTC03_MIN_LINES:
            n += 1
    return n


def _rtc03_baseline_blocks(baseline_path=None):
    p = Path(baseline_path) if baseline_path else RTC03_PRECHECK_BASELINE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        rtc = ((data.get("rule_to_code") or {}).get("RTC-03") or {})
        files = rtc.get("files") if isinstance(rtc, dict) else {}
        if not isinstance(files, dict):
            return {}, "baseline_missing"
        out = {}
        for rel, v in files.items():
            out[str(rel)] = int((v.get("blocks", 0) if isinstance(v, dict) else v) or 0)
        return out, ""
    except Exception:
        return {}, "baseline_unreadable"


def _rtc03_dash_files(dash_dir=None):
    base = Path(dash_dir) if dash_dir else RTC03_DASHBOARD_DIR
    out = []
    if not base.is_dir():
        return out
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d not in RTC03_DASH_EXCLUDE and not d.startswith(".")]
        for f in fn:
            if not f.lower().endswith(".html") or ".bak" in f or ".tmp" in f or f.startswith("."):
                continue
            p = Path(dp) / f
            try:
                rel = p.relative_to(base).as_posix()
            except ValueError:
                continue
            if rel.startswith("archive/"):
                continue
            bn = rel.rsplit("/", 1)[-1]
            if rel.startswith("static/shared/design_") or rel.startswith("design-studio/") or "preview" in bn:
                continue
            out.append((rel, p))
    return out


def rtc03_precheck(paths=None, dash_dir=None, baseline_path=None):
    """RTC-03 인라인 80줄+ 블록이 policy_baseline 기준선을 넘는지 미리 본다(0토큰·경량).
    paths 없으면 대시보드 전체 HTML 점검. 기본 warn-only, RTC03_PRECHECK_BLOCK=1 이면 status=block.
    RTC03_PRECHECK_V1=0 이면 status=disabled. 상태를 남기지 않아 기준선 아래로 돌아오면 바로 ok."""
    res = {"enabled": rtc03_precheck_enabled(), "block": rtc03_precheck_block(),
           "status": "ok", "checked": 0, "violations": [], "warnings": []}
    if not res["enabled"]:
        res["status"] = "disabled"
        return res
    base_blocks, b_err = _rtc03_baseline_blocks(baseline_path)
    if b_err:
        res["warnings"].append("RTC-03:" + b_err)
    dash_base = Path(dash_dir) if dash_dir else RTC03_DASHBOARD_DIR
    cand = []
    if paths:
        for raw in paths:
            p = Path(raw).expanduser()
            if not p.is_absolute():
                p = p.resolve() if p.is_file() else (dash_base / raw)
            if not p.is_file():
                res["warnings"].append("missing:" + str(raw))
                continue
            if ".bak" in p.name or ".tmp" in p.name or p.suffix.lower() != ".html":
                continue
            try:
                rel = p.resolve().relative_to(dash_base.resolve()).as_posix()
            except Exception:
                rel = p.name
            cand.append((rel, p))
    else:
        cand = _rtc03_dash_files(dash_base)
    for rel, p in cand:
        res["checked"] += 1
        n = _rtc03_count_inline(p)
        allowed = int(base_blocks.get(rel, 0) or 0)
        if n > allowed:
            res["violations"].append({"file": rel, "count": int(n), "baseline": allowed, "path": str(p)})
    if res["violations"]:
        res["status"] = "block" if res["block"] else "warn"
    return res


def relock(path, who="auto", why=""):
    p = Path(path)
    if not p.exists():
        return _with_safe_alt({"ok": False, "error": "파일 없음: %s" % p},
                              "ls -l %s ~/.hermes/scripts/%s  # 실제 경로 확인 후 다시 relock" % (
                                  shlex.quote(str(p)), shlex.quote(p.name)))
    key = _norm(p)
    steps = []

    # 261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1): 다른 일꾼의 활성 쓰기 점유가 남아 있으면 상태 전이 금지(파일·기준선·로그 무변경).
    if rw_split_enabled():
        _rc = _relock_conflict(p, who)
        if _rc:
            _rc["steps"] = steps
            _rc.update({"ok": False, "conflict": True, "file": key, "state_changed": False})
            return _with_safe_alt(_rc, "python3 ~/.hermes/scripts/core_lock.py reservations --json  # 활성 점유 확인 → 해제/만료 후 relock")

    # 1) 지금 본을 백업한다. 재잠금 직전 상태를 남겨야 나중에 비교할 수 있다.
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        b = BACKUP_DIR / ("%s.%s.bak" % (p.name, now().strftime("%Y%m%d_%H%M%S")))
        shutil.copy2(p, b)
        steps.append("backup:%s" % b.name)
    except Exception as e:
        steps.append("backup_fail:%s" % str(e)[:60])

    # 2) 파이썬 파일이면 문법검사. 깨진 파일을 444 로 굳히면 아무도 못 고친다.
    if p.suffix == ".py":
        try:
            import tempfile
            # cfile=os.devnull 은 py_compile 이 "non-regular file" 로 거부한다(실측 2026-12-15).
            with tempfile.NamedTemporaryFile(suffix=".pyc", delete=True) as tf:
                py_compile.compile(str(p), doraise=True, cfile=tf.name)
            steps.append("syntax:ok")
        except Exception as e:
            steps.append("syntax:fail:%s" % str(e)[:80])
            return _with_safe_alt(
                {"ok": False, "error": "문법검사 실패 — 잠그지 않았습니다", "file": key, "steps": steps},
                "python3 -m py_compile %s  # 문법 오류를 고친 뒤 core_lock.py relock %s" % (
                    shlex.quote(key), shlex.quote(key)))

    # 2.5) RTC-03 인라인 80줄+ 사전 점검 — 기본 경고만(재잠금은 진행), RTC03_PRECHECK_BLOCK=1 이면 막는다.
    rtc03_warn = []
    if p.suffix.lower() == ".html":
        if not rtc03_precheck_enabled():
            steps.append("rtc03_precheck:disabled")
        else:
            try:
                _r3 = rtc03_precheck(paths=[str(p)])
                if _r3.get("violations"):
                    rtc03_warn = _r3["violations"]
                    steps.append("rtc03_precheck:warn:" + ",".join(
                        "%s:%d>%d" % (v["file"], v["count"], v["baseline"]) for v in rtc03_warn[:3]))
                    if _r3.get("block"):
                        steps.append("rtc03_precheck:block")
                        return _with_safe_alt(
                            {"ok": False,
                             "error": "RTC03_PRECHECK_BLOCK: 인라인 80줄+ 블록이 기준선 초과 — 분리 후 재잠금",
                             "file": key, "steps": steps, "rtc03_warnings": rtc03_warn},
                            "python3 ~/.hermes/scripts/core_lock.py rtc03-precheck %s --json  # 초과 블록 확인 → 인라인 분리 후 relock" % shlex.quote(key))
                elif _r3.get("warnings"):
                    steps.append("rtc03_precheck:ok:" + ";".join(_r3["warnings"])[:80])
                else:
                    steps.append("rtc03_precheck:ok")
            except Exception as e:
                steps.append("rtc03_precheck:skip:%s" % str(e)[:40])

    # 3) 기준선 해시 갱신(대상 파일일 때만). 기준선 자체도 444 라 먼저 열어야 한다.
    base = baseline()
    if key in base:
        new_hash = sha(p)
        if base[key] != new_hash:
            mode = os.stat(BASELINE).st_mode & 0o777
            try:
                os.chmod(BASELINE, OPEN_MODE)
                base[key] = new_hash
                BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                steps.append("hash_updated")
            finally:
                os.chmod(BASELINE, mode)
        else:
            steps.append("hash_same")
    else:
        steps.append("hash_not_tracked")

    # 4) 잠근다.
    _lk_mode = _mode_keep_exec(p, LOCKED_MODE)
    os.chmod(p, _lk_mode)
    locked = not is_write_open(p)
    steps.append(("chmod:%o" % _lk_mode) if locked else "chmod:FAILED")

    # 261228 묶음G BASE-SHA-WARN: unlock 당시 sha256 ↔ relock 대상 sha256 불일치 경고(차단 없음 · 기본 ON(=1): CORE_LOCK_BASE_SHA_WARN_V1=0 일 때만 끔)
    _bsha_warn = None
    if base_sha_warn_enabled():
        try:
            _urec = open_records().get(key) or {}
            _ubase = str(_urec.get("sha256") or "")
            _rsha = sha(p)
            if _ubase and _ubase != _rsha:
                _bsha_warn = {"unlock_sha": _ubase[:12], "relock_sha": _rsha[:12]}
                steps.append("base_sha_warn:changed:%s>%s" % (_ubase[:12], _rsha[:12]))
            elif _ubase:
                steps.append("base_sha_same")
            else:
                steps.append("base_sha_unknown")
        except Exception as _bsha_e:
            steps.append("base_sha_skip:%s" % str(_bsha_e)[:40])

    _log({"action": "relock", "file": key, "who": who, "why": why or "자동 재잠금",
          "steps": steps, "sha256": sha(p)})
    if rw_split_enabled():
        _rel = release_reservation(p, who=("auto" if str(who or "").strip() == "auto" else who), why=why or "relock")
        if _rel.get("released"):
            steps.append("reservation_released:%s" % (_rel.get("holder") or ""))
    # 261226-T4: 공용 허브 파일(HUB_GUARD 대상)이면 재잠금된 현재 해시를 허브 기준선에도 수용한다.
    #  core_lock 정식 절차로 바뀐 정상 변경이 hub_guard_baseline 미갱신 때문에 policy-gate 를 막던 것 방지.
    if locked:
        try:
            _hg = _hub_guard_reconcile(key)
            if _hg:
                steps.append("hub_guard_accepted:" + _hg)
        except Exception as e:
            steps.append("hub_guard_skip:%s" % str(e)[:40])
    _res = {"ok": locked, "file": key, "steps": steps, "write_open": is_write_open(p),
            "rtc03_warnings": rtc03_warn}
    if _bsha_warn:
        _res["base_sha_warn"] = _bsha_warn
    # 261229 WC3_PRE_EDIT_HOOK: 재잠금 = 파일 경로 순차 잠금 해제(대기 1번 승격) — 예외 안전.
    try:
        _wpm_rel = _wc3_path_mutex_release(who, holders=file_holders(p, include_stale=False))
        if _wpm_rel is not None:
            _res["wc3_path_mutex_release"] = _wpm_rel
    except Exception:
        pass
    return _res


def due(apply_changes):
    """해제 시간이 지난 파일을 모아 재잠금한다. --apply 없으면 미리보기만."""
    recs = open_records()
    expired, pending = [], []
    for f, rec in recs.items():
        try:
            dl = datetime.datetime.fromisoformat(rec["deadline"])
        except Exception:
            expired.append((f, rec))
            continue
        (expired if now() >= dl else pending).append((f, rec))

    out = {"ok": True, "applied": bool(apply_changes),
           "expired": [{"file": f, "who": r.get("who"), "why": r.get("why"), "deadline": r.get("deadline")}
                       for f, r in expired],
           "pending": [{"file": f, "minutes_left": round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)}
                       for f, r in pending if r.get("deadline")],
           "results": []}
    if apply_changes:
        for f, r in expired:
            out["results"].append(relock(f, who="auto", why="해제 시간 만료(%s)" % r.get("who")))
    return out


def status():
    recs = open_records()
    rows = []
    for f, r in recs.items():
        left = None
        try:
            left = round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)
        except Exception:
            pass
        rows.append({"file": f, "who": r.get("who"), "why": r.get("why"),
                     "minutes_left": left, "write_open": is_write_open(f),
                     "expired": (left is not None and left <= 0)})
    out = {"ok": True, "open_count": len(rows), "open": rows}
    if rw_split_enabled():
        try:
            _lr = list_reservations()
            out["reservations_count"] = _lr.get("count", 0)
            out["reservations"] = _lr.get("reservations", [])
        except Exception:
            pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="핵심 파일 잠금 해제/재잠금 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("unlock", help="잠금 해제 + 사유 기록 + 자동 재잠금 예약")
    u.add_argument("file")
    u.add_argument("--who", default=os.environ.get("USER", "unknown"))
    u.add_argument("--why", required=True)
    u.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    u.add_argument("--force", action="store_true", help="다른 일꾼이 쥔 파일도 강제로 연다(기록에 남음)")

    r = sub.add_parser("relock", help="백업·문법검사·해시갱신·444 잠금")
    r.add_argument("file")
    r.add_argument("--who", default=None, help="기본: 활성 쓰기 점유자(없으면 manual)")
    r.add_argument("--why", default="")

    d = sub.add_parser("due", help="시간 지난 해제를 재잠금")
    d.add_argument("--apply", action="store_true")

    s = sub.add_parser("status", help="지금 열려 있는 파일")
    s.add_argument("--json", action="store_true")

    o = sub.add_parser("is-open", help="유효한 해제 기록이 있으면 rc=0")
    o.add_argument("file")

    rp = sub.add_parser("read-prep", help="읽기 준비: 쓰기·상태 변경 없이 지금 쓸 수 있는지만 본다(비차단)")
    rp.add_argument("file")
    rp.add_argument("--who", default="")
    rp.add_argument("--why", default="")
    rp.add_argument("--json", action="store_true")

    rs = sub.add_parser("reserve", help="쓰기 점유(state_reservation) 획득 — 충돌 시 상태 무변경 거부")
    rs.add_argument("file")
    rs.add_argument("--who", default=os.environ.get("USER", "unknown"))
    rs.add_argument("--why", required=True)
    rs.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)

    rr = sub.add_parser("release", help="쓰기 점유 해제(점유자 본인 또는 auto)")
    rr.add_argument("file")
    rr.add_argument("--who", default=os.environ.get("USER", "unknown"))
    rr.add_argument("--why", default="")

    rl = sub.add_parser("reservations", help="현재 쓰기 점유 목록(비차단)")
    rl.add_argument("--json", action="store_true")

    rc = sub.add_parser("rtc03-precheck", help="RTC-03 인라인 80줄+ 기준선 초과 사전 점검(기본 경고만)")
    rc.add_argument("files", nargs="*")
    rc.add_argument("--all", action="store_true", help="대시보드 전체 HTML 점검(파일 생략과 같음)")
    rc.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)

    if a.cmd == "unlock":
        res = unlock(a.file, a.who, a.why, a.minutes, force=a.force)
    elif a.cmd == "relock":
        _who = a.who
        if _who is None:
            _who = "manual"
            if rw_split_enabled():
                _rr = _active_reservation(_load_reservations().get("reservations") or {}, _norm(a.file))
                if _rr and _rr.get("who"):
                    _who = _rr.get("who")
        res = relock(a.file, _who, a.why)
    elif a.cmd == "due":
        res = due(a.apply)
    elif a.cmd == "status":
        res = status()
    elif a.cmd == "read-prep":
        res = read_prep(a.file, who=a.who, why=a.why)
    elif a.cmd == "reserve":
        res = reserve_write(a.file, a.who, a.why, a.minutes)
    elif a.cmd == "release":
        res = release_reservation(a.file, who=a.who, why=a.why)
    elif a.cmd == "reservations":
        res = list_reservations()
    elif a.cmd == "rtc03-precheck":
        res = rtc03_precheck(paths=(a.files or None))
    else:
        rec = valid_open(a.file)
        res = {"ok": True, "valid": bool(rec), "record": rec}

    print(json.dumps(res, ensure_ascii=False))
    if a.cmd == "is-open":
        return 0 if res.get("valid") else 1
    if a.cmd == "rtc03-precheck":
        return 1 if res.get("status") == "block" else 0
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
