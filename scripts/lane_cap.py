#!/usr/bin/env python3
"""lane_cap.py — 레인(작업자 동시 실행) 상한 · 부하 연동 자동 축소 (261221-49)
+ 무거운 작업 종류별 동시상한 + 동시작업 상한 하한 보정 + 부하 원인 기록 (261227-LOAD-CAP1).

261221-49: 레인별 동시 실행 상한을 정하고 load 구간에 따라 자동 축소한다.
- load <= FULL_MAX(기본 6, 정본 load_thresholds)   : 전원
- FULL_MAX < load <= HALF_MAX                      : 절반
- load > HALF_MAX                                  : 0개 (긴급 prio 0/1 몫만 남긴다)

261227-LOAD-CAP1 추가 (롤백 스위치 3개 — 각각 1줄로 이전 동작 복귀):
1) 하한 보정 LANE_CAP_FLOOR_V1(기본 1): 동시작업 상한(cap)은 지금 진행중인 수(active)보다
   낮아지지 않는다. active 를 주지 않으면 state/load_state.json 의
   resource_aimd_v1.active_leases 를 읽는다(읽기만). cap = max(계산값, min(total, active)).
   상한이 진행중 수 밑으로 떨어져 아무도 못 잡는 POOL_FULL 자기잠금을 막는다.
2) 무거운 작업 종류별 동시 실행 상한 HEAVY_KIND_CAP_V1(기본 1):
   full_grep=1 · secret_scan=1 · sync=2 · backup=1 · full_scan=1 (종류별 1~2, LANE_CAP_HEAVY_LIMITS 로 조정).
   heavy_acquire/heavy_slot 으로 슬롯을 예약한다(load_thresholds 슬롯 부품 재사용 + 종류별 flock).
   슬롯은 프로세스가 죽으면 pid 소멸로 자동 정리된다.
3) 부하 원인 프로세스 "이름" 기록: record_rootcause() 는 /proc 에서 CPU 상위 프로세스와
   주인 힌트를 읽어 state/load_rootcause_latest.json 에 기록만 한다(killed=[]).
   프로세스 종료는 주인 확인(owner_confirm_required) 없이 하지 않는다 — 이 모듈은 kill 하지 않는다.

설계 원칙
- 판정·기록만 한다(프로세스 시작/종료 없음). 슬롯 예약은 작은 상태 파일(flock)만 쓴다.
- 선점 입구 LOAD_GATE 보다 먼저 걸리므로 이 게이트가 통과시킨 티켓은 LOAD_GATE 통과의 부분집합이다.
- 부하가 내려가면 자동으로 다시 늘어난다.

쓰는 법
  import lane_cap
  c = lane_cap.cap(total=10)                 # {'load1':.., 'band':.., 'cap':.., 'cap_raw':.., 'floor':.., ...}
  lane_cap.allows(prio, load1=...)           # prio 0/1 은 off 구간에서도 통과
  with lane_cap.heavy_slot("sync", who="nas_mirror_sync") as s:   # s['ok'] False 면 이번 회차 건너뜀
      ...
  lane_cap.record_rootcause()                # load_rootcause_latest.json 갱신(종료 안 함)
  CLI: lane_cap.py [--selftest|--cap|--heavy-status|--record-rootcause|--two-lane]
"""
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

try:  # 20261221 갈래D: 임계값 정본 load_thresholds
    import load_thresholds as _lt
    FULL_MAX, HALF_MAX = _lt.LANE_FULL_MAX, _lt.LANE_HALF_MAX
except Exception:
    FULL_MAX = float(os.environ.get("LANE_CAP_FULL_MAX", "6"))
    HALF_MAX = float(os.environ.get("LANE_CAP_HALF_MAX", "10"))
BASE_TOTAL = int(os.environ.get("LANE_CAP_TOTAL", "6"))  # 코어 3개 기준 적정 동시성
MIN_HALF = 1
HOME = Path(os.path.expanduser("~"))


def _state_dir():
    return Path(os.environ.get("LANE_CAP_STATE_DIR") or (HOME / ".hermes" / "state"))


def floor_correction_enabled():
    """롤백: LANE_CAP_FLOOR_V1=0 → 하한 보정 없음(이전 cap 그대로)."""
    return os.environ.get("LANE_CAP_FLOOR_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def heavy_cap_enabled():
    """롤백: HEAVY_KIND_CAP_V1=0 → 무거운 작업 종류별 상한 없음."""
    return os.environ.get("HEAVY_KIND_CAP_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _load1(load1=None):
    if load1 is not None:
        return float(load1)
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return HALF_MAX + 1  # fail-open 금지: 못 읽으면 off 구간 (20261221 갈래D)


def band(load1=None):
    """부하 구간: full(<=FULL_MAX) / half(<=HALF_MAX) / off(>)"""
    l = _load1(load1)
    if l <= FULL_MAX:
        return "full"
    if l <= HALF_MAX:
        return "half"
    return "off"


def active_leases(state_dir=None):
    """지금 진행중인 작업 수(읽기만). state/load_state.json → resource_aimd_v1.active_leases. 없으면 None."""
    try:
        p = (Path(state_dir) if state_dir else _state_dir()) / "load_state.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        a = d.get("resource_aimd_v1") if isinstance(d, dict) else None
        vals = []
        if isinstance(a, dict):
            vals.append(a.get("active_leases"))
        if isinstance(d, dict):
            vals.append(d.get("active_leases"))
        for v in vals:
            if type(v) is int and v >= 0:
                return v
    except Exception:
        pass
    return None



# ═════════ 261231-789: 점유 계산 단일화 (임대 ∩ 진행중 ∩ 살아PID + 하트비트 3분 만료) ═════════
OCC_HEARTBEAT_SEC = 180.0


def occ_single_enabled():
    """롤백: LANE_OCC_SINGLE_V1=0 → 예전처럼 load_state 의 active_leases 값을 그대로 쓴다."""
    return os.environ.get("LANE_OCC_SINGLE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def occ_heartbeat_ttl():
    try:
        return float(os.environ.get("LANE_OCC_HEARTBEAT_SEC", OCC_HEARTBEAT_SEC))
    except Exception:
        return OCC_HEARTBEAT_SEC


def _occ_root(root=None):
    return Path(root) if root else Path(os.environ.get("LANE_OCC_ROOT") or (HOME / ".hermes" / "local_queue" / "백로그_큐"))


def _occ_pid_alive(pid):
    try:
        p = int(pid)
    except Exception:
        return False
    if p <= 0:
        return False
    try:
        os.kill(p, 0)
        return True
    except PermissionError:
        return True
    except Exception:
        return False


def _occ_file_leases(state_dir=None):
    """state/file_leases/*.json → {티켓 id: 기록}. 읽기만."""
    out = {}
    try:
        d = (Path(state_dir) if state_dir else _state_dir()) / "file_leases"
        for f in d.glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(r, dict):
                out[str(r.get("ticket") or f.stem)] = r
    except Exception:
        pass
    return out


def _occ_fm(text, key):
    for line in (text or "").splitlines()[:200]:
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip().strip('"').strip("'")
    return ""


def active_leases_single(root=None, now=None, state_dir=None):
    """점유 단일 계산 — 진행중 ∩ 임대(유효) ∩ 살아있는 PID, 하트비트 3분 넘으면 만료.

    반환: {"active": n, "progress": m, "expired": [...], "source": "lane_occ_single"}
    """
    now = float(now if now is not None else time.time())
    ttl = occ_heartbeat_ttl()
    base = _occ_root(root)
    leases = _occ_file_leases(state_dir)
    alive_fn = None
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from zr_modules import queue_ssot_view as _qsv
        files = _qsv.list_files("진행중", base)
        alive_fn = _qsv.lease_is_active
    except Exception:
        files = sorted((base / "진행중").glob("**/*.md"))
    active, expired, progress = 0, [], 0
    for p in files:
        progress += 1
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")
            mt = p.stat().st_mtime
        except OSError:
            continue
        holder = p.parent.name if p.parent.name != "진행중" else ""
        ok = bool(alive_fn(head, mtime=mt, now=now, holder=holder)) if alive_fn else True
        if ok:
            tid = _occ_fm(head, "id") or p.stem.split("_")[0]
            rec = leases.get(tid) or leases.get(p.stem)
            if rec is not None:
                hb = float(rec.get("ts") or 0)
                if (not _occ_pid_alive(rec.get("pid"))) or (hb and now - hb > ttl):
                    ok = False
        if ok:
            active += 1
        else:
            expired.append(p.name)
    return {"active": active, "progress": progress, "expired": expired[:20],
            "source": "lane_occ_single"}


def cap(total=None, load1=None, active=None):
    """지금 켜도 되는 레인 수. total 안에서 제한하고, 진행중(active) 밑으로는 내려가지 않는다."""
    l = _load1(load1)
    b = band(l)
    n = int(total) if total is not None else BASE_TOTAL
    n = max(0, n)
    if b == "full":
        raw = n
    elif b == "half":
        raw = max(MIN_HALF, n // 2) if n else 0
    else:
        raw = 0
    out = {"load1": round(l, 2), "band": b, "cap": raw, "cap_raw": raw, "total": n,
           "active": None, "floor": 0, "floor_applied": 0}
    if active is None and occ_single_enabled():
        try:
            _s = active_leases_single()
            out["active_leases"] = _s["active"]
            out["progress_files"] = _s["progress"]
            out["expired_leases"] = len(_s["expired"])
            out["active_leases_source"] = _s["source"]
            active = _s["active"]
        except Exception:
            out["active_leases_source"] = "error_fallback"
    if floor_correction_enabled():
        a = active
        if a is None:
            a = active_leases()
        try:
            a = int(a) if a is not None else None
        except (TypeError, ValueError):
            a = None
        if a is not None and a >= 0:
            out["active"] = a
            fl = min(a, n)  # total 을 넘겨 부풀리지 않는다
            out["floor"] = fl
            if fl > raw:
                out["cap"] = fl
                out["floor_applied"] = fl - raw
    return out


def allows(prio, load1=None, active=None, total=None):
    """이 우선순위 티켓을 지금 선점해도 되나. prio 0/1 은 off 구간에서도 통과."""
    try:
        p = int(prio)
    except Exception:
        p = 2
    if p <= 1:
        return True
    return band(load1) != "off"


def summary(total=None, load1=None):
    c = cap(total=total, load1=load1)
    s = "레인상한 %d/%d (부하 %.1f %s)" % (c["cap"], c["total"], c["load1"], c["band"])
    if c.get("floor_applied"):
        s += " · 하한보정 +%d (진행중 %d)" % (c["floor_applied"], c.get("active") or 0)
    return s


# ═════════════════════ 261227-LOAD-CAP1: 무거운 작업 종류별 동시 실행 상한 (종류별 1~2) ═════════════════════
HEAVY_KIND_LIMITS = {
    "full_grep": 1,    # 전체 폴더 grep/rg 스캔
    "secret_scan": 1,  # gitleaks 비밀검사
    "sync": 2,         # rclone/rsync/syncthing 동기화
    "backup": 1,       # restic/tar/zip 백업
    "full_scan": 1,    # find / du 전체 폴더 스캔·전체 색인
}
HEAVY_KIND_PATTERNS = (
    ("secret_scan", ("gitleaks", "trufflehog", "secret_scan")),
    ("sync", ("rclone", "rsync", "syncthing", "nas_mirror_sync", "drive_box_0token_sync", "gemini_box_sync")),
    ("backup", ("restic", "borg", "tar ", "zip ", "backup_operating")),
    ("full_grep", ("grep -r", "grep -rln", "grep -rn", "rg ", "fast_grep", "locate_code")),
    ("full_scan", ("find /", "du -sh", "fast_nas_index", "nightly_full_qa", "full_scan")),
)
HEAVY_KIND_ALIASES = {"grep": "full_grep", "gitleaks": "secret_scan", "rclone": "sync",
                      "rsync": "sync", "index": "full_scan", "scan": "full_scan"}


def heavy_kind_of(job_or_cmd):
    """명령·작업 이름에서 무거운 작업 종류를 찾는다. 모르면 ''."""
    blob = " " + str(job_or_cmd or "").lower() + " "
    for kind, keys in HEAVY_KIND_PATTERNS:
        if any(k in blob for k in keys):
            return kind
    return ""


def normalize_heavy_kind(kind):
    k = str(kind or "").strip().lower().replace("-", "_").replace(" ", "_")
    if k in HEAVY_KIND_LIMITS:
        return k
    k = HEAVY_KIND_ALIASES.get(k, k)
    if k in HEAVY_KIND_LIMITS:
        return k
    return heavy_kind_of(k) or k


def heavy_limits():
    """기본 종류별 상한 + LANE_CAP_HEAVY_LIMITS="sync=1,full_grep=2" 덮어쓰기(1~2 로 자른다)."""
    lim = dict(HEAVY_KIND_LIMITS)
    for part in os.environ.get("LANE_CAP_HEAVY_LIMITS", "").split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = normalize_heavy_kind(k)
        try:
            lim[k] = max(1, min(2, int(v.strip())))
        except ValueError:
            continue
    return lim


def heavy_limit(kind):
    k = normalize_heavy_kind(kind)
    return int(heavy_limits().get(k, 1))


def _slot_mod():
    try:
        import load_thresholds as _m  # 슬롯 부품 재사용(_slot_count/acquire_slot/release_slot)
        return _m
    except Exception:
        return None


def heavy_running(kind):
    k = normalize_heavy_kind(kind)
    m = _slot_mod()
    if m is None:
        return 0
    try:
        return int(m._slot_count(k))
    except Exception:
        return 0


def heavy_status():
    return {"enabled": heavy_cap_enabled(),
            "kinds": {k: {"limit": heavy_limit(k), "running": heavy_running(k)} for k in HEAVY_KIND_LIMITS}}


def heavy_allows(kind, running=None, limit=None):
    if not heavy_cap_enabled():
        return True
    k = normalize_heavy_kind(kind)
    lim = int(limit) if limit else heavy_limit(k)
    r = heavy_running(k) if running is None else int(running)
    return r < lim


def heavy_acquire(kind, who="", limit=None, wait_sec=0.0, poll_s=0.5):
    """무거운 작업 종류별 슬롯 1개 예약. {'ok','kind','limit','running','slot','reason'} 반환.
    해제는 heavy_release(kind, slot) — 또는 프로세스 종료 시 pid 소멸로 자동 정리(다음 _slot_count)."""
    k = normalize_heavy_kind(kind)
    if not heavy_cap_enabled():
        return {"ok": True, "kind": k, "skipped": True, "reason": "HEAVY_KIND_CAP_V1=0", "slot": ""}
    lim = max(1, min(2, int(limit))) if limit else heavy_limit(k)
    m = _slot_mod()
    if m is None:
        return {"ok": True, "kind": k, "skipped": True, "reason": "load_thresholds_missing", "slot": ""}
    deadline = time.time() + max(0.0, float(wait_sec or 0.0))
    res = {"ok": False, "kind": k, "limit": lim, "running": None, "slot": "", "reason": "not_tried"}
    while True:
        try:
            import fcntl
            sd = m._slot_dir(k)
            sd.mkdir(parents=True, exist_ok=True)
            gfh = open(sd / "_acquire.lock", "a+")
            try:
                fcntl.flock(gfh.fileno(), fcntl.LOCK_EX)
                active = int(m._slot_count(k))
                if active < lim:
                    sp = m.acquire_slot(k, cap=None, tag=(who or "lane_cap"))
                    if sp:
                        res = {"ok": True, "kind": k, "limit": lim, "running": active,
                               "slot": str(sp), "reason": "ok", "who": who}
                    else:
                        res = {"ok": False, "kind": k, "limit": lim, "running": active,
                               "slot": "", "reason": "slot_write_failed"}
                else:
                    res = {"ok": False, "kind": k, "limit": lim, "running": active, "slot": "",
                           "reason": "heavy_kind_cap:%d/%d" % (active, lim)}
            finally:
                try:
                    fcntl.flock(gfh.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
                gfh.close()
        except Exception as exc:
            res = {"ok": False, "kind": k, "limit": lim, "slot": "",
                   "reason": "heavy_cap_error:" + type(exc).__name__}
        if res.get("ok") or time.time() >= deadline:
            return res
        time.sleep(poll_s)


def heavy_release(kind, slot=None):
    k = normalize_heavy_kind(kind)
    m = _slot_mod()
    if m is None:
        return False
    try:
        if slot:
            return bool(m.release_slot(k, slot_path=str(slot)))
        return bool(m.release_slot(k, pid=os.getpid()))
    except Exception:
        return False


class heavy_slot:
    """with lane_cap.heavy_slot("sync", who="nas_mirror_sync") as s: if s['ok']: ..."""

    def __init__(self, kind, who="", limit=None, wait_sec=0.0):
        self.kind = kind
        self.who = who
        self.limit = limit
        self.wait_sec = wait_sec
        self.res = None

    def __enter__(self):
        self.res = heavy_acquire(self.kind, who=self.who, limit=self.limit, wait_sec=self.wait_sec)
        return self.res

    def __exit__(self, *exc):
        if self.res and self.res.get("slot"):
            heavy_release(self.kind, self.res["slot"])
        return False


# ═════════════════════ 261227-LOAD-CAP1: 부하 원인 프로세스 이름 기록 (종료 금지) ═════════════════════
_ROOTCAUSE_HINTS = (
    ("secret_scan", ("gitleaks", "trufflehog", "secret_scan")),
    ("sync", ("rclone", "rsync", "syncthing")),
    ("backup", ("restic", "borg", "tar ", "zip ")),
    ("full_grep", ("grep -r", "grep -rln", "grep -rn", "fast_grep")),
    ("full_scan", ("find /", "du -sh", "rg ", "rglob", "fast_nas_index")),
    ("chrome_qa", ("chrome-headless", "chromium", "playwright")),
    ("dashboard", ("dashboard/server.py",)),
    ("worker", ("hermes_backlog_worker", "lane_runner", "ticket_wake", "agent_wake_run")),
)


def _boot_time():
    try:
        with open("/proc/stat", encoding="utf-8") as fh:
            for ln in fh:
                if ln.startswith("btime "):
                    return float(ln.split()[1])
    except Exception:
        pass
    return 0.0


def _mem_total_kb():
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for ln in fh:
                if ln.startswith("MemTotal:"):
                    return float(ln.split()[1])
    except Exception:
        pass
    return 0.0


def _proc_owner(pid, ppid):
    """프로세스 주인 힌트(읽기만): environ 의 WORKER/TICKET, 부모 comm. 종료 판단은 하지 않는다."""
    hint = {"env_worker": "", "env_ticket": "", "ppid_comm": ""}
    try:
        for kv in Path("/proc/%d/environ" % int(pid)).read_bytes().split(b"\0"):
            if kv.startswith((b"WORKER_NAME=", b"HERMES_WORKER=", b"WORKER=")):
                hint["env_worker"] = kv.split(b"=", 1)[1].decode("utf-8", "ignore")[:60]
            elif kv.startswith((b"TICKET=", b"TICKET_ID=", b"HERMES_TICKET=")):
                hint["env_ticket"] = kv.split(b"=", 1)[1].decode("utf-8", "ignore")[:60]
    except Exception:
        pass
    if ppid:
        try:
            hint["ppid_comm"] = Path("/proc/%d/comm" % int(ppid)).read_text(encoding="utf-8", errors="ignore").strip()[:32]
        except Exception:
            pass
    return hint


def top_processes(n=5):
    """CPU 상위 n개 프로세스(이름·인자·부모·주인 힌트). /proc 만 읽는다 — 프로세스 시작/종료 없음."""
    clk = 100.0
    page_kb = 4.0
    try:
        clk = float(os.sysconf("SC_CLK_TCK"))
    except Exception:
        pass
    try:
        page_kb = float(os.sysconf("SC_PAGE_SIZE")) / 1024.0
    except Exception:
        pass
    btime = _boot_time()
    mem_kb = _mem_total_kb()
    now = time.time()
    me = os.getpid()
    rows = []
    try:
        names = os.listdir("/proc")
    except Exception:
        return rows
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == me:
            continue
        try:
            st = Path("/proc/%d/stat" % pid).read_text(encoding="utf-8", errors="ignore")
            rp = st.rfind(")")
            comm = st[st.find("(") + 1:rp]
            if comm == "ps":
                continue
            rest = st[rp + 2:].split()
            state = rest[0]
            ppid = int(rest[1])
            utime = float(rest[11])
            stime = float(rest[12])
            starttime = float(rest[19])
            rss_pages = float(rest[21])
            elapsed = (now - (btime + starttime / clk)) if btime else 0.0
            if elapsed < 0.05:
                elapsed = 0.05
            pcpu = round(((utime + stime) / clk) / elapsed * 100.0, 1)
            pmem = round(rss_pages * page_kb / mem_kb * 100.0, 1) if mem_kb else 0.0
            args = ""
            try:
                raw = Path("/proc/%d/cmdline" % pid).read_bytes()
                args = " ".join(raw.replace(b"\0", b" ").decode("utf-8", "ignore").split())[:180]
            except Exception:
                pass
            rows.append({"pid": pid, "ppid": ppid, "pcpu": pcpu, "pmem": pmem, "state": state,
                         "etimes": int(elapsed), "comm": comm[:32], "args": args,
                         "owner_hint": _proc_owner(pid, ppid)})
        except Exception:
            continue
    rows.sort(key=lambda r: (-r["pcpu"], r["pid"]))
    return rows[:n]


def record_rootcause(load1=None, load5=None, load15=None, n=5, state_dir=None,
                     source="lane_cap:record_rootcause"):
    """부하 원인 프로세스 '이름'을 state/load_rootcause_latest.json 에 기록한다.
    프로세스는 절대 종료하지 않는다(killed=[] · kill_policy=owner_confirm_required)."""
    sdir = Path(state_dir) if state_dir else _state_dir()
    try:  # 부하값은 정본 load_gate 원본값을 쓴다(직접 loadavg 읽기 금지 — bypass 감사 규칙)
        import load_gate as _lg_rc
        _a = _lg_rc.raw_loads()
        l1, l5, l15 = float(_a[0]), float(_a[1]), float(_a[2])
    except Exception:
        l1, l5, l15 = 0.0, 0.0, 0.0
    l1 = l1 if load1 is None else float(load1)
    l5 = l5 if load5 is None else float(load5)
    l15 = l15 if load15 is None else float(load15)
    top = top_processes(n=n)
    blob = " | ".join((p.get("comm", "") + " " + p.get("args", "")).lower() for p in top)
    hints = [name for name, keys in _ROOTCAUSE_HINTS if any(k in blob for k in keys)]
    doc = {
        "schema": "load_rootcause.v2",
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ts_epoch": round(time.time(), 1),
        "load1": round(l1, 2), "load5": round(l5, 2), "load15": round(l15, 2),
        "threshold": float(os.environ.get("LOAD_PROBE_THRESHOLD", "15.0") or 15.0),
        "top": top, "hints": hints, "killed": [], "would_kill": [],
        "kill_policy": "owner_confirm_required", "owner_confirm_required": True,
        "source": source,
        "top_line": ", ".join("%s(%d,%.1f%%)" % (p["comm"], p["pid"], p["pcpu"]) for p in top),
        "rootcause_guess": hints[0] if hints else "unknown",
        "heavy_kinds": {k: heavy_running(k) for k in HEAVY_KIND_LIMITS},
    }
    try:
        sdir.mkdir(parents=True, exist_ok=True)
        p = sdir / "load_rootcause_latest.json"
        tmp = p.with_suffix(".json.tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass
    return doc


# ═════════════════════ 261228 SLOT3 TWO_LANE_QUEUE_V1: 2차선(급행/중량 일) 판별 — 동시 실행 수는 load_gate 가 자동 ═════════════════════
#  · 작업 종류만 구분한다: 급행(light)=검증된 레시피·작은 검사·코드팩 조립·검수 / 중량(heavy)=전체 탐색·대형 분해·브라우저 QA·tier heavy.
#  · 동시 실행 수는 1~2칸 같은 고정값으로 하드코딩하지 않는다:
#    load_gate.admission 의 free_lanes(PSI/AIMD 예산 − 진행중 − 살아있는 레인)에서 출발해
#    cpu PSI(avg10) 와 실제 CPU idle% 로 압박 시 깎는다(예산 크면 여러 칸, 작으면 0).
#  · 급행 차선은 load_gate express_lanes(부하와 독립) — 예전과 같이 쭉쭉.
#  · 판별은 lane_cap(상한 부품) + load_gate(부하 정본) 기존 부품만 재사용한다(새 데몬·타이머 0).
#  · 롤백(1초): TWO_LANE_QUEUE_V1=0 → two_lane_enabled() False, 호출부는 예전 동작 그대로.
TWO_LANE_LIGHT_KW = ("검증된 레시피", "검증 레시피", "코드팩", "조립", "작은 검사", "소검사", "검수",
                     "확인", "점검", "조사", "목록", "요약", "문서", "기록", "정찰", "측정", "검토", "표기")
TWO_LANE_HEAVY_KW = ("전체 탐색", "전체탐색", "대형 분해", "파일 분해", "분해", "브라우저 qa", "브라우저qa",
                     "browser qa", "playwright", "전체 qa", "전체qa", "full_qa", "전체 검사", "전체검사",
                     "전체 재생성", "리팩", "마이그레이션", "일괄", "앱 전체", "전체앱", "큰 파일")


# ───────────── 261230 ADAPTIVE_SCHED_CANARY: 적응형 자원 배정 완성판 안전 연결(기본 0=종전 그대로) ─────────────
#  ADAPTIVE_SCHED_CANARY=1 일 때만 ① 6유형(rtype) 분류 ② cloud_wait 로컬 슬롯 미점유
#  ③ heavy_cpu/heavy_io 분리 상한 ④ aging 30분+ 우선권 이 켜진다.
#  롤백(1초): ADAPTIVE_SCHED_CANARY=0(기본) · ADAPTIVE_RESOURCE_SCHED_V1=0 · ENV=0
_ADAPTIVE_LC_MOD = None


def _adaptive_mod():
    """zr_modules.adaptive_sched_v1 (없으면 None)."""
    global _ADAPTIVE_LC_MOD
    if _ADAPTIVE_LC_MOD is not None:
        return _ADAPTIVE_LC_MOD or None
    try:
        try:
            from zr_modules import adaptive_sched_v1 as _m
        except Exception:
            import adaptive_sched_v1 as _m
        _ADAPTIVE_LC_MOD = _m
        return _m
    except Exception:
        _ADAPTIVE_LC_MOD = False
        return None


def adaptive_sched_enabled(env=None):
    _m = _adaptive_mod()
    if _m is None:
        return False
    try:
        return bool(_m.enabled(env))
    except Exception:
        return False


def adaptive_canary_on(env=None):
    _m = _adaptive_mod()
    if _m is None:
        return False
    try:
        return bool(_m.canary_enabled(env))
    except Exception:
        return False


def _adaptive_heavy_type(txt_or_meta, caps=None):
    """canary 연결이 켜진 판정에서 이 티켓의 6유형(heavy_cpu/heavy_io/cloud_wait/urgent) 또는 None."""
    if isinstance(caps, dict) and caps.get("adaptive_canary"):
        on = True
    else:
        on = adaptive_canary_on()
    if not on:
        return None
    _m = _adaptive_mod()
    if _m is None:
        return None
    try:
        rt = (_m.classify_ticket(_tl_meta(txt_or_meta)) or {}).get("type")
        if rt in ("heavy_cpu", "heavy_io", "cloud_wait", "urgent"):
            return rt
    except Exception:
        pass
    return None


def _adaptive_aging_priority(txt_or_meta):
    """canary=1: 무거운 대기 티켓이 30분+ 굶었으면 True(진행슬롯 1순위)."""
    if not adaptive_canary_on():
        return False
    _m = _adaptive_mod()
    if _m is None:
        return False
    try:
        tid = _tl_ticket_id(txt_or_meta)
        if not tid:
            return False
        r = _m.aging_promoted_for(tid)
        return bool(isinstance(r, dict) and r.get("promoted"))
    except Exception:
        return False


def _heavy_running_by_type():
    """진행중 heavy 티켓을 heavy_cpu/heavy_io 로 나눠 센다(canary=1 전용, 읽기 전용)."""
    _m = _adaptive_mod()
    if _m is None:
        return {}
    try:
        base = Path(_m._qroot())
    except Exception:
        base = HOME / ".hermes/local_queue/백로그_큐"
    d = base / "진행중"
    counts = {"heavy_cpu": 0, "heavy_io": 0}
    now = time.time()
    if not d.is_dir():
        return counts
    try:
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if ticket_lane(txt[:4000])["lane"] != "heavy":
                continue
            holder = p.parent.name if p.parent.name != "진행중" else ""
            if not _heavy_ticket_running_now(txt, p, now, holder=holder):
                continue
            rt = (_m.classify_ticket(_tl_meta(txt)) or {}).get("type")
            if rt in counts:
                counts[rt] += 1
    except OSError:
        pass
    return counts


def _adaptive_caps_extra(out):
    """canary=1 일 때만: 유형별 허용량(allow)으로 heavy_cpu/heavy_io 상한 분리 + cloud_wait 로컬 슬롯 제외."""
    if not adaptive_canary_on():
        return None
    _m = _adaptive_mod()
    if _m is None:
        return None
    try:
        st = _m._load_state()
        allow = st.get("allow") if isinstance(st.get("allow"), dict) else None
        if not allow:
            return None
        cache = st.get("queue_cache") if isinstance(st.get("queue_cache"), dict) else {}
        now = time.time()
        fresh = bool(cache) and 0 <= now - float(cache.get("ts") or 0) <= 120.0
        active = (cache.get("active") if fresh else None) or {}
        cw_active = int(active.get("cloud_wait") or 0)
        base = int(out.get("heavy_cap") or 0)
        extra = {
            "adaptive_canary": True,
            "heavy_cpu_cap": min(base, int(allow.get("heavy_cpu") or 0)),
            "heavy_io_cap": min(base, int(allow.get("heavy_io") or 0)),
            "cloud_wait_active": cw_active,
            "local_active_excl_cloud_wait": max(0, int(out.get("active_leases") or 0) - cw_active),
            "heavy_running_by_type": _heavy_running_by_type(),
        }
        if cw_active > 0 and out.get("free_lanes") is not None:
            extra["local_free_lanes"] = int(out.get("free_lanes") or 0) + cw_active
        return extra
    except Exception:
        return None


def two_lane_enabled(env=None):
    """롤백(1초): TWO_LANE_QUEUE_V1=0 → False(예전 동작)."""
    _env = env if env is not None else os.environ
    return str(_env.get("TWO_LANE_QUEUE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def two_lane_psi60_on(env=None):
    """261229 SLOT1: heavy_cap 압박 지표를 load_gate 정본과 같은 avg60(cpu_psi60) 우선으로 읽는다.
    순간 avg10 스파이크 하나로 중량 차선이 0으로 잠기던 것 방지. 롤백: TWO_LANE_PSI60_V1=0 → 종전 avg10."""
    _env = env if env is not None else os.environ
    return str(_env.get("TWO_LANE_PSI60_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def two_lane_standard_lane_on(env=None):
    """261229 SLOT1(261229-434): tier normal 은 중량도 급행도 아닌 일반(standard) 차선 — load_gate 예산만 따른다.
    롤백: TWO_LANE_STANDARD_LANE_V1=0 → 종전처럼 normal 을 default heavy 로 판정."""
    _env = env if env is not None else os.environ
    return str(_env.get("TWO_LANE_STANDARD_LANE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def two_lane_heavy_title_only_on(env=None):
    """261230 #365: tier normal 은 중량 낱말을 제목에서만 본다 — 본문의 '일괄 병합'·'Playwright 콘솔 오류 0' 같은
    검증 문구 하나로 경량 티켓이 heavy 차선으로 오분류되던 것 차단. tier heavy·size 큼·제목 중량 낱말은 그대로 heavy.
    롤백: TWO_LANE_HEAVY_TITLE_ONLY_V1=0 → 종전처럼 제목+본문 800자 검색."""
    _env = env if env is not None else os.environ
    return str(_env.get("TWO_LANE_HEAVY_TITLE_ONLY_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def heavy_running_live_on(env=None):
    """261229 SLOT1: heavy_running_count 는 임대가 살아있는(실제 진행 중) 중량 티켓만 센다.
    롤백: HEAVY_RUNNING_LIVE_V1=0 → 종전처럼 진행중 heavy 파일 전부."""
    _env = env if env is not None else os.environ
    return str(_env.get("HEAVY_RUNNING_LIVE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def heavy_progress_slot_on(env=None):
    """261229 SLOT1: 압박·예산으로 heavy_cap 이 막혀도(비-hard) 쿨다운당 1건 중량 진행 슬롯 허용(굶김 방지).
    롤백: HEAVY_PROGRESS_SLOT_V1=0 → 종전처럼 cap/running 만 본다."""
    _env = env if env is not None else os.environ
    return str(_env.get("HEAVY_PROGRESS_SLOT_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _heavy_progress_cooldown():
    try:
        return max(1.0, float(os.environ.get("HEAVY_PROGRESS_COOLDOWN_SEC", "300")))
    except Exception:
        return 300.0


def _heavy_progress_max_psi():
    """진행 슬롯 허용 상한 CPU PSI — 기본 75(load_gate 가 2레인을 유지하는 연화 구간). 그 위 하드 압박은 양보."""
    try:
        return float(os.environ.get("HEAVY_PROGRESS_MAX_PSI", "75"))
    except Exception:
        return 75.0


def _heavy_progress_path():
    return Path(os.environ.get("HEAVY_PROGRESS_SLOT_FILE") or
                str(Path.home() / ".hermes" / "state" / "heavy_lane_progress.json"))


def _heavy_progress_allow(ticket_id="", now_ts=None, consume=True, priority=False):
    """진행 슬롯 1건 허용 여부. consume=False 는 pick_next 처럼 '미리 보기'(상태를 쓰지 않는다).
    같은 티켓 id 의 15초 내 재확인(claim 입구 2회 검사)은 방금 허용을 재사용한다."""
    now = time.time() if now_ts is None else float(now_ts)
    cooldown = _heavy_progress_cooldown()
    same_op_sec = 15.0
    tid = str(ticket_id or "")
    p = _heavy_progress_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if not consume:
            try:
                d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            except Exception:
                d = {}
            if not isinstance(d, dict):
                d = {}
            last = float(d.get("last_grant_ts") or 0)
            if last > 0 and (now - last) < cooldown:
                if (now - last) < same_op_sec and tid and tid == str(d.get("ticket_id") or ""):
                    return True
                # 261230 canary: 직전 허용이 aging 이 아니면 30분+ 굶은 heavy 가 그 슬롯을 먼저 쓴다(1순위)
                if priority and not bool(d.get("aging")):
                    return True
                return False
            return True
        import fcntl
        with open(str(p) + ".lock", "a", encoding="utf-8") as _fhl:
            fcntl.flock(_fhl.fileno(), fcntl.LOCK_EX)
            try:
                d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            except Exception:
                d = {}
            if not isinstance(d, dict):
                d = {}
            last = float(d.get("last_grant_ts") or 0)
            age = now - last
            if last > 0 and age < same_op_sec and tid and tid == str(d.get("ticket_id") or ""):
                return True
            if last > 0 and age < cooldown:
                # 261230 canary aging 1순위: 직전 허용이 aging 이 아니면 30분+ 굶은 heavy 가 먼저 쓴다
                if not (priority and not bool(d.get("aging"))):
                    return False
            d.update({"last_grant_ts": now, "ticket_id": tid, "cooldown_sec": cooldown,
                      "reason": ("heavy_progress_slot_1_per_cooldown_aging" if priority
                                 else "heavy_progress_slot_1_per_cooldown"),
                      "aging": bool(priority),
                      "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
            tmp = str(p) + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as _fh:
                json.dump(d, _fh, ensure_ascii=False)
            os.replace(tmp, p)
            return True
    except Exception:
        return False


def _heavy_progress_eligible(caps):
    """진행 슬롯 자격: hard 차단 아님 · hold_heavy 아님 · 예산 > 0 · CPU PSI < 상한(연화 구간)."""
    if not isinstance(caps, dict) or not caps.get("enabled"):
        return False
    if caps.get("blocked") or caps.get("hold_heavy"):
        return False
    try:
        if int(caps.get("allowed_wip") or 0) <= 0:
            return False
    except Exception:
        return False
    psi = caps.get("cpu_psi")
    if psi is not None:
        try:
            if float(psi) >= _heavy_progress_max_psi():
                return False
        except Exception:
            pass
    return True


def _tl_ticket_id(txt_or_meta):
    try:
        return str(_tl_meta(txt_or_meta if txt_or_meta is not None else {}).get("id") or "")
    except Exception:
        return ""

def _tl_meta(txt_or_meta):
    """티켓 텍스트 또는 메타 dict → 메타 dict(+ _body 앞 800자)."""
    if isinstance(txt_or_meta, dict):
        return txt_or_meta
    txt = str(txt_or_meta or "")
    meta = {}
    m = re.match(r"^---\n(.*?)\n---", txt, re.S)
    if m:
        for ln in m.group(1).splitlines():
            if not ln or ln[0] in " #-\t" or ":" not in ln:
                continue
            k, v = ln.split(":", 1)
            k = k.strip()
            if k:
                meta[k] = v.strip().strip('"').strip("'")
        meta["_body"] = txt[m.end():m.end() + 800]
    else:
        meta["_body"] = txt[:800]
    if "title" not in meta:
        meta["title"] = ""
    return meta


def _ticket_lane_core(txt_or_meta):
    """티켓 1건 2차선(작업 종류) 판별 → {'lane': 'light'|'heavy', 'why': '...'}

    - tier: heavy → heavy (제목이 가벼워 보여도 중량 일로 본다)
    - size: 큼 · 중량 낱말(전체 탐색·대형 분해·브라우저 QA 등) → heavy
    - tier: light · size: 작음 · 급행 낱말(검증된 레시피·작은 검사·코드팩 조립·검수 등) → light
    - 판단 근거가 없으면 안전하게 heavy. 동시 실행 수 판단은 two_lane_caps(load_gate)가 한다.
    """
    meta = _tl_meta(txt_or_meta)
    tier = str(meta.get("tier") or "").strip().lower()
    size = str(meta.get("size") or "").strip()
    if tier == "heavy":
        return {"lane": "heavy", "why": "tier:heavy"}
    if size == "큼":
        return {"lane": "heavy", "why": "size:큼"}
    title_l = str(meta.get("title") or "").lower()
    blob = (title_l + " " + str(meta.get("_body") or "").lower())
    if tier != "light":
        # 261230 #365: tier normal 은 제목의 중량 낱말만 본다(본문 검증 문구 오탐 차단 · ENV=0 롤백).
        _hblob = title_l if (tier == "normal" and two_lane_heavy_title_only_on()) else blob
        for k in TWO_LANE_HEAVY_KW:
            if k in _hblob:
                return {"lane": "heavy", "why": "kw:" + k}
    if tier == "light":
        return {"lane": "light", "why": "tier:light"}
    if size == "작음":
        return {"lane": "light", "why": "size:작음"}
    for k in TWO_LANE_LIGHT_KW:
        if k in blob:
            return {"lane": "light", "why": "kw:" + k}
    # 261229 SLOT1(261229-434): tier normal 은 기본 heavy 가 아니라 standard(일반 차선: load_gate 예산만 따른다).
    if two_lane_standard_lane_on() and tier == "normal":
        return {"lane": "standard", "why": "tier:normal"}
    return {"lane": "heavy", "why": "default"}


def ticket_lane(txt_or_meta):
    """티켓 1건 2차선 판별(261228 SLOT3) + 261230 shadow 는 6유형 rtype 도 함께 싣는다(추가 키 — 기존 판정 무변경)."""
    r = _ticket_lane_core(txt_or_meta)
    if adaptive_sched_enabled():
        try:
            _m = _adaptive_mod()
            if _m is not None:
                r["rtype"] = _m.classify_ticket(_tl_meta(txt_or_meta))["type"]
        except Exception:
            pass
    return r


def _tl_load_gate(g=None, load1=None):
    """load_gate 정본 판정(읽기 전용, persist=False). 실패하면 None(→ 0칸, fail-closed)."""
    if isinstance(g, dict):
        return g
    try:
        import load_gate as _lg
        if load1 is not None:
            return _lg.check(persist=False, load1=load1)
        return _lg.check(persist=False)
    except Exception:
        return None


def _tl_psi_idle(g, cpu_idle=None):
    """load_gate 판정에서 cpu PSI · 실제 CPU idle% 를 읽는다(없으면 None).
    261229 SLOT1: load_gate 정본(PSI_TUNE)은 avg60(cpu_psi60)을 우선하므로 heavy_cap 도 같은 지표를 먼저 본다.
    롤백 TWO_LANE_PSI60_V1=0 → 종전 avg10."""
    psi = None
    idle = cpu_idle
    try:
        rs = g.get("resource_aimd_v1") if isinstance(g.get("resource_aimd_v1"), dict) else {}
        ps = g.get("aimd_psi_v1") if isinstance(g.get("aimd_psi_v1"), dict) else {}
        if two_lane_psi60_on() and ps.get("cpu_psi60") is not None:
            psi = float(ps.get("cpu_psi60"))
        else:
            for v in (ps.get("cpu_psi"), rs.get("cpu_psi")):
                if v is not None:
                    psi = float(v)
                    break
        if idle is None:
            ad = g.get("adaptive_lane_v1") if isinstance(g.get("adaptive_lane_v1"), dict) else {}
            busy = ad.get("cpu_busy_pct")
            if busy is not None:
                idle = max(0.0, 100.0 - float(busy))
    except Exception:
        pass
    return psi, idle


def two_lane_cpu_sample_on(env=None):
    _env = env if env is not None else os.environ
    return str(_env.get("TWO_LANE_CPU_SAMPLE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _tl_cpu_idle_sample():
    """실제 CPU 유휴%(/proc/stat 두 표본) — load_thresholds.cpu_idle_pct 부품(5초 캐시·실패 None)."""
    try:
        import load_thresholds as _lt
        v = _lt.cpu_idle_pct(0.15)
        return None if v is None else float(v)
    except Exception:
        return None


def two_lane_caps(g=None, load1=None, cpu_idle=None):
    """2차선 동시 실행 여유 — 고정 1~2칸 없이 load_gate 의 PSI·실제 CPU 여유로 자동 산정.

    반환 {'enabled','heavy_cap','light_cap','band','cpu_psi','cpu_idle','free_lanes','allowed_wip','active_leases','allow'}
      · heavy_cap: load_gate.admission 의 free_lanes(PSI/AIMD 예산 − 진행중 − 살아있는 레인)에서 출발
        - 차단(blocked/queue_open=false/allow=false) → 0
        - cpu PSI(avg10) >= 70 → 0 · 40~70 → 절반
        - 실제 cpu_idle < 5% → 최대 1칸 · 5~20% → 절반 · >=20% → 여유 칸 그대로
        - 그 외는 여유 칸 그대로 — 예산이 크면 여러 칸, 작으면 그만큼(고정값 없음)
      · light_cap: 급행 차선 = load_gate express_lanes(부하와 독립).
    """
    if not two_lane_enabled():
        return {"enabled": False, "heavy_cap": None, "light_cap": None, "band": None,
                "cpu_psi": None, "cpu_idle": None, "free_lanes": None,
                "allowed_wip": None, "active_leases": None, "allow": True}
    g = _tl_load_gate(g, load1)
    out = {"enabled": True, "heavy_cap": 0, "light_cap": 0, "band": None, "cpu_psi": None,
           "cpu_idle": None, "free_lanes": None, "allowed_wip": None, "active_leases": None,
           "allow": False, "blocked": False}
    if not isinstance(g, dict):
        return out
    out["band"] = str(g.get("band") or "?")
    out["hold_heavy"] = bool(g.get("hold_heavy"))  # 261229: load_gate AIMD 신규 heavy 보류
    try:
        out["light_cap"] = int(g.get("express_lanes") or 8)
    except Exception:
        out["light_cap"] = 8
    _free_hint = g.get("free_lanes")
    adm = None
    if not (type(_free_hint) is int and _free_hint >= 0):
        # 실 load_gate.check() 결과에는 free_lanes 가 없으므로 admission 부품 그대로 쓴다(살아있는 레인 포함).
        try:
            import load_gate as _lg
            if hasattr(_lg, "admission"):
                adm = _lg.admission(g)
        except Exception:
            adm = None
    if not isinstance(adm, dict):
        try:
            blocked = bool(g.get("blocked")) or g.get("allowed") is False or g.get("queue_open") is False
            wip = int(g.get("allowed_wip") or 0)
            ra = g.get("resource_aimd_v1") if isinstance(g.get("resource_aimd_v1"), dict) else {}
            act = int(ra.get("active_leases") or 0)
            live = int(g.get("live_lanes") or 0)
            free = 0 if blocked else max(0, wip - act - live)
            if type(_free_hint) is int and _free_hint >= 0:
                free = 0 if blocked else _free_hint
            adm = {"allow": (not blocked) and free > 0, "free_lanes": free,
                   "allowed_wip": wip, "active_leases": act, "blocked": blocked}
        except Exception:
            adm = {"allow": False, "free_lanes": 0, "blocked": True}
    out["allow"] = bool(adm.get("allow"))
    out["blocked"] = bool(adm.get("blocked"))
    try:
        out["free_lanes"] = int(adm.get("free_lanes") or 0)
    except Exception:
        out["free_lanes"] = 0
    out["allowed_wip"] = adm.get("allowed_wip")
    out["active_leases"] = adm.get("active_leases")
    psi, idle = _tl_psi_idle(g, cpu_idle)
    if idle is None and two_lane_cpu_sample_on():
        idle = _tl_cpu_idle_sample()
    out["cpu_psi"] = None if psi is None else round(float(psi), 2)
    out["cpu_idle"] = None if idle is None else round(float(idle), 1)
    if not out["allow"]:
        out["heavy_cap"] = 0
        return out
    cap = max(0, out["free_lanes"])
    if cap > 0 and out.get("hold_heavy"):
        cap = 0  # 261229: hold_heavy(PSI_HIGH_HOLD_2LANES·MEM_WARN_HOLD_HEAVY) → 신규 중량 0
    if cap > 0 and psi is not None:
        if psi >= 70.0:
            cap = 0
        elif psi >= 40.0:
            cap = cap // 2
    if cap > 0 and idle is not None:
        if idle < 5.0:
            cap = min(cap, 1)       # CPU 바닥이면 1칸까지만
        elif idle < 20.0:
            cap = cap // 2          # 절반
    out["heavy_cap"] = int(max(0, cap))
    _adp = _adaptive_caps_extra(out)
    if _adp:
        out.update(_adp)
    return out


def heavy_lane_cap(g=None, load1=None, cpu_idle=None):
    """무거운 일 차선 상한(동적) — two_lane_caps 와 같은 값. 고정 1~2칸 없음."""
    return two_lane_caps(g=g, load1=load1, cpu_idle=cpu_idle).get("heavy_cap")


def _heavy_ticket_running_now(txt, p, now_ts, holder=""):
    """261229 SLOT1: 진행중 heavy 티켓이 '실제로 살아있는지' — 막힘·사람대기·임대만료(ghost)는 빼고 센다.
    임대 정보가 아예 없는 옛/합성 티켓은 종전처럼 진행중으로 보고, 판정 불가 시에도 보수적으로 진행중으로 본다."""
    meta = _tl_meta(txt)
    if str(meta.get("blocked_reason") or "").strip():
        return False
    if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes"):
        return False
    try:  # 261230 OPS-COND-WAIT-NOSLOT-V1: 승인·조건 대기(decision_owner 등)도 중량 슬롯 비점유
        from zr_modules import queue_ssot_view as _qsv_cw
        if _qsv_cw.cond_wait_noslot_on() and _qsv_cw.is_condition_wait(meta):
            return False
    except Exception:
        pass
    has_lease = any(str(meta.get(k) or "").strip() for k in
                    ("leased_by", "claimed_by", "lease_until", "lease_token", "claimed_at"))
    if not has_lease:
        return True
    try:
        from zr_modules import queue_ssot_view as _qsv
        return bool(_qsv.lease_is_active(txt, mtime=p.stat().st_mtime, now=now_ts, holder=holder))
    except Exception:
        return True


def heavy_running_count(qroot=None, root=None):
    """진행중/ 폴더에서 2차선 'heavy' 티켓 수(읽기 전용).
    261229 SLOT1: 임대가 살아있는 중량 티켓만 센다(ghost·사람대기·막힘 제외).
    롤백 HEAVY_RUNNING_LIVE_V1=0 → 종전처럼 진행중 heavy 파일 전부."""
    base = Path(root or qroot) if (qroot or root) else (HOME / ".hermes/local_queue/백로그_큐")
    d = base / "진행중"
    n = 0
    if not d.is_dir():
        return 0
    _live = heavy_running_live_on()
    _now = time.time()
    try:
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if ticket_lane(txt[:4000])["lane"] != "heavy":
                continue
            if _live:
                _holder = p.parent.name if p.parent.name != "진행중" else ""
                if not _heavy_ticket_running_now(txt, p, _now, holder=_holder):
                    continue
            n += 1
    except OSError:
        return n
    return n


def _heavy_running_blocks(adp_rt, cap, running):
    """261230 ISS-E645: 비적응 heavy_cap 은 '남은 칸'(free_lanes)이라 진행 총수와 비교하지 않는다.
    적응형 canary 유형별 cap(총상한)일 때만 진행 수(running)와 비교해 막는다."""
    if not adp_rt or running is None:
        return False
    try:
        return int(running) >= int(cap)
    except (TypeError, ValueError):
        return False


def two_lane_verdict(txt_or_meta, g=None, load1=None, running_heavy=None, caps=None, cpu_idle=None):
    """2차선 판정 한 건: {'enabled','lane','why','allowed','cap','band','running_heavy','cpu_psi','cpu_idle','free_lanes'}"""
    if not two_lane_enabled():
        return {"enabled": False, "lane": "heavy", "why": "rollback:TWO_LANE_QUEUE_V1=0",
                "allowed": True, "cap": None, "band": None, "running_heavy": running_heavy}
    c = ticket_lane(txt_or_meta)
    if not (isinstance(caps, dict) and caps.get("enabled")):
        caps = two_lane_caps(g=g, load1=load1, cpu_idle=cpu_idle)
    band = caps.get("band")
    if c["lane"] == "light":
        return {"enabled": True, "lane": "light", "why": c["why"], "allowed": True,
                "cap": caps.get("light_cap"), "band": band, "running_heavy": running_heavy,
                "cpu_psi": caps.get("cpu_psi"), "cpu_idle": caps.get("cpu_idle"),
                "free_lanes": caps.get("free_lanes")}
    if c["lane"] == "standard":
        # 261229 SLOT1: 일반(normal) 차선 — 중량처럼 막지 않고 급행처럼 예산을 건너뛰지도 않는다(POOL_FULL 검사만 따른다).
        return {"enabled": True, "lane": "standard", "why": c["why"], "allowed": True,
                "cap": caps.get("free_lanes"), "band": band, "running_heavy": running_heavy,
                "cpu_psi": caps.get("cpu_psi"), "cpu_idle": caps.get("cpu_idle"),
                "free_lanes": caps.get("free_lanes")}
    cap = int(caps.get("heavy_cap") or 0)
    # 261230 ADAPTIVE_SCHED_CANARY: canary=1 일 때만 6유형으로 나눠 본다(기본 0 → _adp_rt None, 종전 그대로)
    _adp_rt = _adaptive_heavy_type(txt_or_meta, caps)
    if _adp_rt in ("cloud_wait", "urgent"):
        # cloud_wait(외부 AI 응답 대기)는 로컬 연산 슬롯을 쓰지 않는다 · urgent 는 언제나 통과
        return {"enabled": True, "lane": "heavy", "why": c["why"], "allowed": True, "cap": cap,
                "band": band, "running_heavy": running_heavy, "cpu_psi": caps.get("cpu_psi"),
                "cpu_idle": caps.get("cpu_idle"), "free_lanes": caps.get("free_lanes"),
                "rtype": _adp_rt, "progress_slot": False,
                "reason": ("cloud_wait_no_local_slot" if _adp_rt == "cloud_wait" else "urgent_always")}
    if _adp_rt:
        _kc = caps.get(_adp_rt + "_cap")
        if _kc is not None:
            cap = int(_kc)
        _rtr = (caps.get("heavy_running_by_type") or {}).get(_adp_rt)
        if _rtr is not None:
            running_heavy = _rtr
    # 261230 ISS-E645: 비적응 heavy_cap 은 '남은 칸'(free_lanes) — 진행 총수와 비교하지 않는다.
    allowed = cap > 0 and not _heavy_running_blocks(_adp_rt, cap, running_heavy)
    progress = False
    aging = False
    if (not allowed) and heavy_progress_slot_on() and _heavy_progress_eligible(caps):
        # 261229 SLOT1: 압박·예산으로 cap 이 막혀도 쿨다운당 1건만 진전 허용(여기서는 미리보기 — 실제 기록은 claim 입구가 한다).
        # 261230 canary: 30분+ 굶은 heavy 는 이 진행슬롯의 1순위다(priority=True).
        aging = _adaptive_aging_priority(txt_or_meta)
        progress = _heavy_progress_allow(_tl_ticket_id(txt_or_meta), consume=False, priority=aging)
        if progress:
            allowed = True
    out_v = {"enabled": True, "lane": "heavy", "why": c["why"], "allowed": allowed, "cap": cap,
             "band": band, "running_heavy": running_heavy, "cpu_psi": caps.get("cpu_psi"),
             "cpu_idle": caps.get("cpu_idle"), "free_lanes": caps.get("free_lanes"),
             "progress_slot": bool(progress)}
    if _adp_rt:
        out_v["rtype"] = _adp_rt
    if aging:
        out_v["aging_priority"] = True
    return out_v


def claim_lane_gate(txt_or_meta=None, running_heavy=None, g=None, load1=None, cpu_idle=None):
    """261229 SLOT3: 선점 입구(claim --id) 1건 차선 판정 — pick_next 와 같은 two_lane_caps 기준을 재사용.

    반환 {'enabled','lane','why','allow','heavy_cap','light_cap','running_heavy','hold_heavy','reason'}
      · TWO_LANE_QUEUE_V1=0 → enabled False, allow True(예전 동작)
      · light: express 차선 여유(light_cap > 0)면 통과 — heavy 풀이 POOL_FULL 이어도 급행은 통과
      · heavy: hold_heavy 또는 heavy_cap <= running_heavy 이면 보류(압박 시 양보)
    """
    if not two_lane_enabled():
        return {"enabled": False, "lane": "heavy", "why": "rollback", "allow": True,
                "heavy_cap": None, "light_cap": None, "running_heavy": running_heavy,
                "hold_heavy": False, "reason": "TWO_LANE_QUEUE_V1=0"}
    c = ticket_lane(txt_or_meta if txt_or_meta is not None else {})
    caps = two_lane_caps(g=g, load1=load1, cpu_idle=cpu_idle)
    lane = c["lane"]
    if lane == "light":
        cap = int(caps.get("light_cap") or 0)
        allow = cap > 0
        return {"enabled": True, "lane": "light", "why": c["why"], "allow": allow,
                "heavy_cap": caps.get("heavy_cap"), "light_cap": cap, "running_heavy": running_heavy,
                "hold_heavy": bool(caps.get("hold_heavy")),
                "reason": ("express_light:%d" % cap) if allow else "express_light_full"}
    if lane == "standard":
        # 261229 SLOT1: 일반(normal) 차선 — 중량 차선 게이트에서 막지 않는다. 예산은 이어지는 POOL_FULL 검사가 본다.
        return {"enabled": True, "lane": "standard", "why": c["why"], "allow": True,
                "heavy_cap": caps.get("heavy_cap"), "light_cap": caps.get("light_cap"),
                "running_heavy": running_heavy, "hold_heavy": bool(caps.get("hold_heavy")),
                "reason": "standard_pool_budget", "progress_slot": False}
    cap = int(caps.get("heavy_cap") or 0)
    rh = running_heavy
    # 261230 ADAPTIVE_SCHED_CANARY: canary=1 일 때만 6유형으로 나눠 본다(기본 0 → _adp_rt None, 종전 그대로)
    _adp_rt = _adaptive_heavy_type(txt_or_meta, caps)
    if _adp_rt in ("cloud_wait", "urgent"):
        return {"enabled": True, "lane": "heavy", "why": c["why"], "allow": True,
                "heavy_cap": cap, "light_cap": caps.get("light_cap"), "running_heavy": rh,
                "hold_heavy": bool(caps.get("hold_heavy")), "rtype": _adp_rt,
                "reason": ("cloud_wait_no_local_slot" if _adp_rt == "cloud_wait" else "urgent_always"),
                "progress_slot": False}
    if _adp_rt:
        _kc = caps.get(_adp_rt + "_cap")
        if _kc is not None:
            cap = int(_kc)
        _rtr = (caps.get("heavy_running_by_type") or {}).get(_adp_rt)
        if _rtr is not None:
            rh = _rtr
    # 261230 ISS-E645: 비적응 heavy_cap 은 '남은 칸' — 진행 총수와 비교하지 않는다.
    allow = cap > 0 and not _heavy_running_blocks(_adp_rt, cap, rh)
    if not allow:
        reason = "hold_heavy" if caps.get("hold_heavy") else ("heavy_cap=0(free=%s)" % (caps.get("free_lanes"),))
    elif _adp_rt:
        reason = "heavy_ok:cap=%d>running=%s" % (cap, rh)
    else:
        reason = "heavy_ok:free_cap=%d" % cap
    progress = False
    aging = False
    if (not allow) and heavy_progress_slot_on() and _heavy_progress_eligible(caps):
        # 261229 SLOT1: 압박·예산으로 막혀도 hard 차단이 아니면 쿨다운당 1건만 중량 진행 슬롯 허용(진행중 굶김 방지).
        # 261230 canary: 30분+ 굶은 heavy 는 이 진행슬롯의 1순위다(priority=True).
        aging = _adaptive_aging_priority(txt_or_meta)
        if _heavy_progress_allow(_tl_ticket_id(txt_or_meta), consume=True, priority=aging):
            allow = True
            progress = True
            reason = ("heavy_progress_slot_aging:1/%ds" % int(_heavy_progress_cooldown())) if aging \
                else ("heavy_progress_slot:1/%ds" % int(_heavy_progress_cooldown()))
    out_v = {"enabled": True, "lane": "heavy", "why": c["why"], "allow": allow,
             "heavy_cap": cap, "light_cap": caps.get("light_cap"), "running_heavy": rh,
             "hold_heavy": bool(caps.get("hold_heavy")), "reason": reason,
             "progress_slot": bool(progress)}
    if _adp_rt:
        out_v["rtype"] = _adp_rt
    if aging:
        out_v["aging_priority"] = True
    return out_v


def two_lane_snapshot(wait_dir=None, qroot=None, g=None, cpu_idle=None):
    """대기·진행중 티켓의 2차선 분포 + 동적 상한 한눈값(읽기 전용)."""
    if not two_lane_enabled():
        return {"enabled": False, "reason": "TWO_LANE_QUEUE_V1=0"}
    root = Path(qroot) if qroot else (HOME / ".hermes/local_queue/백로그_큐")
    wd = Path(wait_dir) if wait_dir else (root / "대기")
    caps = two_lane_caps(g=g, cpu_idle=cpu_idle)
    light_n = heavy_n = standard_n = 0
    heavy_ids = []
    try:
        for p in sorted(Path(wd).glob("*.md")):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                continue
            c = ticket_lane(txt)
            if c["lane"] == "light":
                light_n += 1
            elif c["lane"] == "standard":
                standard_n += 1
            else:
                heavy_n += 1
                heavy_ids.append(p.stem[:60])
    except OSError:
        pass
    hrun = heavy_running_count(qroot=root)
    cap = caps.get("heavy_cap")
    return {"enabled": True, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "band": caps.get("band"), "light": light_n, "standard": standard_n, "heavy": heavy_n,
            "heavy_running": hrun, "heavy_cap": cap, "light_cap": caps.get("light_cap"),
            "cpu_psi": caps.get("cpu_psi"), "cpu_idle": caps.get("cpu_idle"),
            "free_lanes": caps.get("free_lanes"), "allowed_wip": caps.get("allowed_wip"),
            "active_leases": caps.get("active_leases"),
            "heavy_allowed": bool(cap is not None and cap > 0),
            "heavy_sample": heavy_ids[:10]}


def selftest():
    """합성 시험: 하한 보정 · 종류별 1~2 상한 · 슬롯 예약/해제 · 원인 기록(종료 0건)."""
    import shutil
    import tempfile
    # 1) 하한 보정 (임계값은 정본 FULL_MAX/HALF_MAX 기준으로 합성)
    lo = max(0.0, FULL_MAX - 1.0)
    mid = (FULL_MAX + HALF_MAX) / 2.0
    hi = HALF_MAX + 1.0
    os.environ.pop("LANE_CAP_FLOOR_V1", None)
    c_full = cap(total=10, load1=lo, active=0)
    assert c_full["cap"] == 10 and c_full["band"] == "full", c_full
    c_half = cap(total=10, load1=mid, active=2)
    assert c_half["cap"] == 5 and c_half["band"] == "half", c_half
    c_floor = cap(total=10, load1=mid, active=9)
    assert c_floor["cap"] == 9 and c_floor["floor_applied"] == 4, c_floor  # 진행중 9 밑으로 안 내려감
    c_off = cap(total=10, load1=hi, active=3)
    assert c_off["band"] == "off" and c_off["cap"] == 3 and c_off["floor_applied"] == 3, c_off
    c_cap = cap(total=4, load1=hi, active=9)
    assert c_cap["cap"] == 4, c_cap  # total 위로 부풀지 않음
    os.environ["LANE_CAP_FLOOR_V1"] = "0"
    c_rb = cap(total=10, load1=mid, active=9)
    assert c_rb["cap"] == 5 and c_rb["floor_applied"] == 0, c_rb
    os.environ.pop("LANE_CAP_FLOOR_V1", None)
    assert allows(0, load1=hi) and allows(1, load1=hi) and not allows(2, load1=hi)
    assert allows(2, load1=mid) and allows(2, load1=lo)
    # 2) 종류별 상한 1~2
    assert heavy_kind_of("grep -rln foo /home/x") == "full_grep"
    assert heavy_kind_of("/usr/local/bin/rclone copy a b") == "sync"
    assert heavy_kind_of("gitleaks dir /tmp/x") == "secret_scan"
    assert heavy_limit("sync") == 2 and heavy_limit("secret_scan") == 1 and heavy_limit("full_grep") == 1
    os.environ["LANE_CAP_HEAVY_LIMITS"] = "sync=1,full_grep=3"
    assert heavy_limit("sync") == 1 and heavy_limit("full_grep") == 2  # 1~2 로 자름
    os.environ.pop("LANE_CAP_HEAVY_LIMITS", None)
    # 3) 슬롯 예약/해제 + 원인 기록
    td = tempfile.mkdtemp(prefix="lane_cap_selftest_")
    old = os.environ.get("ADAPTIVE_GUARD_DIR")
    os.environ["ADAPTIVE_GUARD_DIR"] = td
    try:
        a1 = heavy_acquire("secret_scan", who="selftest1")
        assert a1["ok"], a1
        a2 = heavy_acquire("secret_scan", who="selftest2")
        assert (not a2["ok"]) and a2["reason"].startswith("heavy_kind_cap"), a2
        assert heavy_release("secret_scan", a1["slot"])
        a3 = heavy_acquire("secret_scan", who="selftest3")
        assert a3["ok"], a3
        heavy_release("secret_scan", a3["slot"])
        s1 = heavy_acquire("sync", who="s1")
        s2 = heavy_acquire("sync", who="s2")
        s3 = heavy_acquire("sync", who="s3")
        assert s1["ok"] and s2["ok"] and not s3["ok"], (s1, s2, s3)
        heavy_release("sync", s1["slot"])
        heavy_release("sync", s2["slot"])
        with heavy_slot("full_grep", who="ctx") as hs:
            assert hs["ok"], hs
        doc = record_rootcause(load1=1.0, load5=2.0, load15=3.0, n=3, state_dir=td)
        assert doc["killed"] == [] and doc["kill_policy"] == "owner_confirm_required", doc
        assert (Path(td) / "load_rootcause_latest.json").exists()
    finally:
        if old is None:
            os.environ.pop("ADAPTIVE_GUARD_DIR", None)
        else:
            os.environ["ADAPTIVE_GUARD_DIR"] = old
        shutil.rmtree(td, ignore_errors=True)
    # 4) 261228 SLOT3 TWO_LANE_QUEUE_V1: 2차선 '작업 종류' 판별 + 동시 실행 수는 load_gate PSI·CPU 여유로 자동(고정 1~2칸 없음)
    _tl_old = os.environ.get("TWO_LANE_QUEUE_V1")
    _tl_env_keep = {k: os.environ.get(k) for k in ("TWO_LANE_PSI60_V1", "TWO_LANE_STANDARD_LANE_V1", "HEAVY_RUNNING_LIVE_V1",
                                                   "HEAVY_PROGRESS_SLOT_V1", "HEAVY_PROGRESS_SLOT_FILE", "HEAVY_PROGRESS_COOLDOWN_SEC",
                                                   "TWO_LANE_HEAVY_TITLE_ONLY_V1", "ADAPTIVE_SCHED_CANARY", "ADAPTIVE_HEAVY_CPU_CANARY_V1")}
    os.environ.pop("TWO_LANE_QUEUE_V1", None)
    os.environ["HEAVY_PROGRESS_SLOT_V1"] = "0"  # 아래 기존 cap/running 주장은 진행 슬롯 없이(종전 계약) 먼저 본다
    # 시험 격리: 이 블록은 canary 없는 기본 계약을 본다(실환경 canary=1 이 새어 들어와도 결과가 같도록).
    os.environ["ADAPTIVE_SCHED_CANARY"] = "0"
    os.environ["ADAPTIVE_HEAVY_CPU_CANARY_V1"] = "0"
    try:
        assert ticket_lane({"tier": "heavy", "title": "작은 검사 확인"})["lane"] == "heavy"
        assert ticket_lane({"title": "[P2] 코드팩 조립 검수"})["lane"] == "light"
        assert ticket_lane({"title": "검증된 레시피 적용"})["lane"] == "light"
        assert ticket_lane({"title": "대형 분해 큰 파일"})["lane"] == "heavy"
        assert ticket_lane({"title": "브라우저 QA 전체 탐색"})["lane"] == "heavy"
        assert ticket_lane({"tier": "light", "title": "앱 전체 QA"})["lane"] == "light"
        assert ticket_lane({"title": "딱히 분류 근거 없음"})["lane"] == "heavy"
        _g_idle = {"band": "NORMAL", "blocked": False, "allowed": True, "queue_open": True,
                   "express_lanes": 4, "allowed_wip": 20, "free_lanes": 6,
                   "resource_aimd_v1": {"active_leases": 14, "cpu_psi": 5.0, "budget": 20},
                   "aimd_psi_v1": {"cpu_psi": 5.0}}
        _g_press = dict(_g_idle)
        _g_press["resource_aimd_v1"] = {"active_leases": 14, "cpu_psi": 55.0, "budget": 20}
        _g_press["aimd_psi_v1"] = {"cpu_psi": 55.0, "cpu_psi60": 55.0}
        _g_over = dict(_g_idle)
        _g_over["resource_aimd_v1"] = {"active_leases": 14, "cpu_psi": 85.0, "budget": 20}
        _g_over["aimd_psi_v1"] = {"cpu_psi": 85.0, "cpu_psi60": 85.0}
        _g_blk = dict(_g_idle, blocked=True)
        assert two_lane_caps(g=_g_idle, cpu_idle=50.0)["heavy_cap"] == 6, "여유 칸 그대로 — 고정 1~2칸 없음"
        assert two_lane_caps(g=_g_idle, cpu_idle=15.0)["heavy_cap"] == 3, "CPU idle 5~20 → 절반"
        assert two_lane_caps(g=_g_idle, cpu_idle=4.0)["heavy_cap"] == 1, "CPU idle<5 → 최대 1칸"
        assert two_lane_caps(g=_g_idle, cpu_idle=30.0)["heavy_cap"] == 6, "CPU idle>=20 → 여유 칸 그대로"
        assert two_lane_caps(g=_g_press, cpu_idle=50.0)["heavy_cap"] == 3, "PSI 40~70 → 절반"
        assert two_lane_caps(g=_g_over, cpu_idle=50.0)["heavy_cap"] == 0, "PSI>=70 → 0"
        assert two_lane_caps(g=_g_blk, cpu_idle=50.0)["heavy_cap"] == 0
        assert two_lane_caps(g=dict(_g_idle, allowed_wip=14, free_lanes=0), cpu_idle=50.0)["heavy_cap"] == 0, "여유 0 → 0"
        assert two_lane_caps(g=dict(_g_idle, hold_heavy=True), cpu_idle=50.0)["heavy_cap"] == 0, "hold_heavy → 중량 0"
        _cg1 = claim_lane_gate({"title": "코드팩 조립"}, g=_g_blk)
        assert _cg1["allow"] is True and _cg1["lane"] == "light", _cg1
        # 261230 ISS-E645: heavy_cap 은 '남은 칸' — 진행 총수(running)와 비교하지 않는다(여유 2·진행 5 허용).
        _cg2 = claim_lane_gate({"tier": "heavy", "title": "전체 QA"}, g=_g_idle, cpu_idle=50.0, running_heavy=6)
        assert _cg2["allow"] is True, _cg2
        _cg3 = claim_lane_gate({"tier": "heavy", "title": "전체 QA"}, g=_g_idle, cpu_idle=50.0, running_heavy=5)
        assert _cg3["allow"] is True, _cg3
        _cg_free2 = claim_lane_gate({"tier": "heavy", "title": "전체 QA"},
                                    g=dict(_g_idle, allowed_wip=14, free_lanes=2), cpu_idle=50.0, running_heavy=5)
        assert _cg_free2["allow"] is True and _cg_free2["heavy_cap"] == 2, _cg_free2
        _cg_free0 = claim_lane_gate({"tier": "heavy", "title": "전체 QA"},
                                    g=dict(_g_idle, allowed_wip=14, free_lanes=0), cpu_idle=50.0, running_heavy=0)
        assert _cg_free0["allow"] is False, _cg_free0
        assert _heavy_running_blocks(None, 2, 5) is False
        assert _heavy_running_blocks("heavy_cpu", 2, 2) is True
        assert _heavy_running_blocks("heavy_cpu", 2, 1) is False
        _cg4 = claim_lane_gate({"tier": "heavy", "title": "전체 QA"}, g=dict(_g_idle, hold_heavy=True), cpu_idle=50.0, running_heavy=0)
        assert _cg4["allow"] is False and _cg4["reason"] == "hold_heavy", _cg4
        _c_idle = two_lane_caps(g=_g_idle, cpu_idle=50.0)
        assert two_lane_verdict({"title": "코드팩 조립"}, g=_g_blk, cpu_idle=5.0)["allowed"] is True
        assert two_lane_verdict({"tier": "heavy", "title": "전체 QA"}, g=_g_idle, cpu_idle=50.0,
                                running_heavy=6, caps=_c_idle)["allowed"] is True  # 261230 ISS-E645: 여유 칸 cap
        assert two_lane_verdict({"tier": "heavy", "title": "전체 QA"}, g=_g_idle, cpu_idle=50.0,
                                running_heavy=5, caps=_c_idle)["allowed"] is True
        os.environ["TWO_LANE_QUEUE_V1"] = "0"
        assert two_lane_enabled() is False
        assert two_lane_verdict({"tier": "heavy"}, g=_g_blk)["allowed"] is True
        assert two_lane_caps(g=_g_blk).get("heavy_cap") is None
        os.environ.pop("TWO_LANE_QUEUE_V1", None)
        os.environ.pop("HEAVY_PROGRESS_SLOT_V1", None)
        # 5) 261229 SLOT1: standard 차선 · PSI60 우선 · 살아있는 heavy 만 세기 · 진행 슬롯(쿨다운당 1건)
        assert ticket_lane({"tier": "normal", "title": "딱히 분류 근거 없음"})["lane"] == "standard"
        assert ticket_lane({"tier": "normal", "title": "전체 탐색 작업"})["lane"] == "heavy"
        assert ticket_lane({"tier": "normal", "title": "코드팩 조립 검수"})["lane"] == "light"
        # 261230 #365: tier normal 본문의 중량 낱말(일괄·playwright) 하나로 경량 티켓이 heavy 로 오분류되지 않는다.
        _n_body = {"tier": "normal", "title": "공부앱 초안", "_body": "검수 후 1회 일괄 병합 · Playwright 콘솔 오류 0"}
        assert ticket_lane(_n_body)["lane"] == "light", ticket_lane(_n_body)
        assert ticket_lane({"tier": "normal", "title": "브라우저 QA 전체 탐색", "_body": "확인"})["lane"] == "heavy"
        assert ticket_lane({"tier": "heavy", "title": "문서 정리", "_body": "요약"})["lane"] == "heavy"
        os.environ["TWO_LANE_HEAVY_TITLE_ONLY_V1"] = "0"
        assert ticket_lane(_n_body)["lane"] == "heavy" and ticket_lane(_n_body)["why"] in ("kw:일괄", "kw:playwright")
        os.environ.pop("TWO_LANE_HEAVY_TITLE_ONLY_V1", None)
        os.environ["TWO_LANE_STANDARD_LANE_V1"] = "0"
        assert ticket_lane({"tier": "normal", "title": "딱히 분류 근거 없음"})["lane"] == "heavy"
        os.environ.pop("TWO_LANE_STANDARD_LANE_V1", None)
        _cg_std = claim_lane_gate({"id": "S1", "tier": "normal", "title": "딱히 분류 근거 없음"}, g=_g_over, cpu_idle=50.0, running_heavy=5)
        assert _cg_std["lane"] == "standard" and _cg_std["allow"] is True, _cg_std
        _g_spike = dict(_g_idle)
        _g_spike["aimd_psi_v1"] = {"cpu_psi": 80.0, "cpu_psi60": 50.0}
        assert two_lane_caps(g=_g_spike, cpu_idle=50.0)["heavy_cap"] == 3, "avg10 스파이크 대신 avg60 우선"
        os.environ["TWO_LANE_PSI60_V1"] = "0"
        assert two_lane_caps(g=_g_spike, cpu_idle=50.0)["heavy_cap"] == 0
        os.environ.pop("TWO_LANE_PSI60_V1", None)
        _sp = tempfile.mkdtemp(prefix="lane_cap_slot_")
        os.environ["HEAVY_PROGRESS_SLOT_FILE"] = os.path.join(_sp, "hp.json")
        os.environ["HEAVY_PROGRESS_COOLDOWN_SEC"] = "300"
        _g_slot = dict(_g_idle, allowed_wip=14, free_lanes=0)  # 예산 꽉 참(free 0) · psi 5(연화) → cap 0 이지만 진행 슬롯 자격 있음
        try:
            _v0 = claim_lane_gate({"id": "T0", "tier": "heavy", "title": "전체 QA"}, g=_g_over, cpu_idle=50.0, running_heavy=5)
            assert _v0["allow"] is False, _v0  # PSI>=75 하드 압박은 양보(슬롯 없음)
            _v1 = claim_lane_gate({"id": "T1", "tier": "heavy", "title": "전체 QA"}, g=_g_slot, cpu_idle=50.0, running_heavy=5)
            assert _v1["allow"] is True and _v1["progress_slot"] is True and _v1["heavy_cap"] == 0, _v1
            _v2 = claim_lane_gate({"id": "T1", "tier": "heavy", "title": "전체 QA"}, g=_g_slot, cpu_idle=50.0, running_heavy=5)
            assert _v2["allow"] is True and _v2["progress_slot"] is True, _v2
            _v3 = claim_lane_gate({"id": "T2", "tier": "heavy", "title": "전체 QA"}, g=_g_slot, cpu_idle=50.0, running_heavy=5)
            assert _v3["allow"] is False, _v3
            _v4 = claim_lane_gate({"id": "T3", "tier": "heavy", "title": "전체 QA"}, g=dict(_g_slot, blocked=True), cpu_idle=50.0, running_heavy=5)
            assert _v4["allow"] is False, _v4
            _v5 = claim_lane_gate({"id": "T4", "tier": "heavy", "title": "전체 QA"}, g=dict(_g_slot, hold_heavy=True), cpu_idle=50.0, running_heavy=5)
            assert _v5["allow"] is False, _v5
            _v6 = claim_lane_gate({"id": "T5", "tier": "heavy", "title": "전체 QA"}, g=_g_press, cpu_idle=50.0, running_heavy=99)
            assert _v6["allow"] is True, _v6  # 261230 ISS-E645: 비적응 heavy_cap 3(여유 칸) → 진행 99 여도 허용
            assert two_lane_verdict({"id": "T7", "tier": "heavy", "title": "전체 QA"}, g=_g_slot, cpu_idle=50.0,
                                    running_heavy=5)["allowed"] is False, "쿨다운 중 peek 는 거부"
            os.environ["HEAVY_PROGRESS_SLOT_V1"] = "0"
            _v7 = claim_lane_gate({"id": "T6", "tier": "heavy", "title": "전체 QA"}, g=_g_slot, cpu_idle=50.0, running_heavy=5)
            assert _v7["allow"] is False, _v7
            os.environ.pop("HEAVY_PROGRESS_SLOT_V1", None)
        finally:
            os.environ.pop("HEAVY_PROGRESS_SLOT_FILE", None)
            os.environ.pop("HEAVY_PROGRESS_COOLDOWN_SEC", None)
            shutil.rmtree(_sp, ignore_errors=True)
        _q = Path(tempfile.mkdtemp(prefix="lane_cap_live_"))
        try:
            (_q / "진행중").mkdir(parents=True, exist_ok=True)
            (_q / "진행중" / "live.md").write_text('---\nid: "L1"\ntier: "heavy"\nclaimed_by: "w1"\nleased_by: "w1"\nlease_until: "2099-01-01T00:00:00+09:00"\ntitle: "전체 QA"\n---\n본문\n', encoding="utf-8")
            (_q / "진행중" / "ghost.md").write_text('---\nid: "L2"\ntier: "heavy"\nclaimed_by: "w2"\nleased_by: "w2"\nlease_until: "2020-01-01T00:00:00+09:00"\ntitle: "전체 QA"\n---\n본문\n', encoding="utf-8")
            (_q / "진행중" / "blocked.md").write_text('---\nid: "L3"\ntier: "heavy"\nclaimed_by: "w3"\nlease_until: "2099-01-01T00:00:00+09:00"\nblocked_reason: "x"\ntitle: "전체 QA"\n---\n본문\n', encoding="utf-8")
            assert heavy_running_count(qroot=str(_q)) == 1, heavy_running_count(qroot=str(_q))
            os.environ["HEAVY_RUNNING_LIVE_V1"] = "0"
            assert heavy_running_count(qroot=str(_q)) == 3
            os.environ.pop("HEAVY_RUNNING_LIVE_V1", None)
        finally:
            shutil.rmtree(_q, ignore_errors=True)
    finally:
        if _tl_old is None:
            os.environ.pop("TWO_LANE_QUEUE_V1", None)
        else:
            os.environ["TWO_LANE_QUEUE_V1"] = _tl_old
        for _k, _v in _tl_env_keep.items():
            if _v is None:
                os.environ.pop(_k, None)
            else:
                os.environ[_k] = _v
    # 261231-789 점유 단일화: 죽은 PID·3분 무신호 임대는 만료 → free 가 늘어난다
    with tempfile.TemporaryDirectory() as _rq:
        _qq = Path(_rq) / "queue"
        (_qq / "진행중").mkdir(parents=True)
        _sd2 = Path(_rq) / "state"
        (_sd2 / "file_leases").mkdir(parents=True)
        _now2 = time.time()
        (_qq / "진행중" / "dead.md").write_text('---\nid: "D1"\nclaimed_by: "w1"\nleased_by: "w1"\nlease_token: "w1:1:abc"\nlease_until: "2099-01-01T00:00:00+09:00"\n---\n본문\n', encoding="utf-8")
        (_qq / "진행중" / "alive.md").write_text('---\nid: "A1"\nclaimed_by: "w2"\nleased_by: "w2"\nlease_token: "w2:1:def"\nlease_until: "2099-01-01T00:00:00+09:00"\n---\n본문\n', encoding="utf-8")
        (_sd2 / "file_leases" / "D1.json").write_text(json.dumps({"ticket": "D1", "pid": 999999, "ts": _now2 - 600}), encoding="utf-8")
        (_sd2 / "file_leases" / "A1.json").write_text(json.dumps({"ticket": "A1", "pid": os.getpid(), "ts": _now2 - 5}), encoding="utf-8")
        _s1 = active_leases_single(root=_qq, now=_now2, state_dir=_sd2)
        assert _s1["active"] == 1 and _s1["progress"] == 2, _s1
        assert "dead.md" in _s1["expired"], _s1
        _s2 = active_leases_single(root=_qq, now=_now2 + 181, state_dir=_sd2)
        assert _s2["active"] == 0, _s2
        os.environ["LANE_OCC_SINGLE_V1"] = "0"
        _c0 = cap(total=6, load1=0.1)
        assert "active_leases_source" not in _c0, _c0
        os.environ.pop("LANE_OCC_SINGLE_V1", None)
        _c1 = cap(total=6, load1=0.1)
        assert _c1.get("active_leases_source") == "lane_occ_single" and "active_leases" in _c1, _c1
    print("LANE_CAP_SELFTEST PASS: floor(off/half/full·cap=total) · heavy_kind_cap(1~2) · slot · rootcause(no kill) · two_lane(작업종류 판별·load_gate PSI/CPU 동적 상한·standard·진행슬롯·롤백) · occ_single(임대∩진행중∩살아PID·하트비트3분만료)")
    return 0


def _main(argv):
    if "--selftest" in argv:
        return selftest()
    if "--record-rootcause" in argv:
        print(json.dumps(record_rootcause(), ensure_ascii=False, indent=1))
        return 0
    if "--heavy-status" in argv:
        print(json.dumps(heavy_status(), ensure_ascii=False, indent=1))
        return 0
    if "--two-lane" in argv:
        print(json.dumps(two_lane_snapshot(), ensure_ascii=False, indent=1))
        return 0
    if "--cap" in argv or not argv:
        print(json.dumps({"cap": cap(), "heavy": heavy_status()}, ensure_ascii=False, indent=1))
        return 0
    print("usage: lane_cap.py [--selftest|--cap|--heavy-status|--record-rootcause|--two-lane]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))


# ── 261230 ARCH-R1: Single Control Plane 배정 상한 통합 어댑터 ──
def cp_check_dispatch_gate(ticket_id: str, holder: str, lane: str = "default",
                           active_count: int = 0, lane_cap: int = 1,
                           target_paths=None, reserved_paths=None) -> dict:
    try:
        from zr_modules import control_plane_v1 as _cp_v1
        if not _cp_v1.control_plane_enabled():
            return {"allowed": active_count < max(1, int(lane_cap)), "bypassed": True, "reasons": []}
        return _cp_v1.get_control_plane().check_dispatch(
            ticket_id, holder, lane,
            active_count=active_count, lane_cap=lane_cap,
            target_paths=target_paths, reserved_paths=reserved_paths,
        )
    except Exception:
        return {"allowed": active_count < max(1, int(lane_cap)), "bypassed": True, "reasons": []}
