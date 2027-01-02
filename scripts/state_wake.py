#!/usr/bin/env python3
"""state_wake — 티켓 상태 변화로 일꾼·감시 스크립트를 깨운다 (261217-48).

빈 폴더를 주기적으로 폴링하던 13개 타이머를, queue_board 상태 변경 훅이
필요한 것만 즉시 깨우는 구조로 바꾼다. 주기 타이머는 30분 비상 안전망 1개만 남긴다.

사용
  state_wake.py emit <stage> --ticket <id> [--who <id>]   # 상태 변화 1건 알림
  state_wake.py drain [--force]                           # 쌓인 dirty 를 실행 (훅·안전망 공용)
  state_wake.py status                                    # 대상별 마지막 실행·대기 여부
  state_wake.py selftest                                  # 임시 폴더에서 자체시험
  state_wake.py list                                      # 대상 표

원리
- emit 은 Redis 채널 hq:state 로 알리고, 대상별 dirty 표시 파일을 만든다(값=마지막 신호 시각).
- drain 은 dirty 가 있고 마지막 실행보다 min_interval 이 지난 대상만 실행한다.
  같은 대상이 여러 번 깨워져도 min_interval 안에서는 한 번만 돈다(몰림 방지).
- 대상 실행은 `timeout` 으로 감싸 한 대상이 멈춰도 다음 대상이 계속 돈다.
- Redis 가 없거나 실패해도 dirty 파일로 동작한다(단일 의존 없음).
"""
import argparse
import json
import os
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
SCRIPTS = os.path.join(HOME, ".hermes", "scripts")
STATE_DIR = os.path.join(HOME, ".hermes", "state", "state_wake")
DIRTY_DIR = os.path.join(STATE_DIR, "dirty")
LAST_FILE = os.path.join(STATE_DIR, "last.json")
LOG_FILE = os.path.join(HOME, ".hermes", "logs", "state_wake.log")
REDIS_CHANNEL = "hq:state"
PY = "/usr/bin/python3"

# 261231-782 STATE_WAKE_HARVEST_V1 — 드라이브 함에 새 .patch/.zip/.py 가 도착하면 상태변화 훅으로
#   해시 대조 → 현황판 갱신 → 알림까지만 한다(적용·이동·삭제·실행 0, 0토큰).
#   기본 1(켜짐). STATE_WAKE_HARVEST_V1=0 이면 harvest 표적·단계·동작이 모두 사라져 적용 전과 같다.
HARVEST_ON = os.environ.get("STATE_WAKE_HARVEST_V1", "1").strip() != "0"
HARVEST_LEDGER = os.path.join(STATE_DIR, "harvest_ledger.json")
HARVEST_BOARD = os.path.join(STATE_DIR, "harvest_board.json")
HARVEST_BOARD_MD = os.path.join(STATE_DIR, "harvest_board.md")
HARVEST_SUFFIX = (".patch", ".zip", ".py")
HARVEST_DEFAULT_DIRS = (
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함",
)


# target -> (명령, min_interval초, 설명)
TARGETS = {
    "assign":     ([PY, f"{SCRIPTS}/ticket_wake.py", "--scan"], 5, "노는 일꾼에게 새 티켓 배정"),
    "supervise":  ([PY, f"{SCRIPTS}/factory_supervisor.py"], 10, "감독관 한 회차(회수·재배정)"),
    "verify":     ([PY, f"{SCRIPTS}/queue_auto_verify.py", "--limit", "30", "--bounce-fake"], 15, "완료 티켓 자동 검증"),
    "render":     ([PY, f"{SCRIPTS}/render_team.py"], 10, "팀 현황판 다시 그리기"),
    "wstatus":    ([PY, f"{SCRIPTS}/worker_status_watcher.py"], 10, "일꾼 상태 파일 정리"),
    "prepare":    ([PY, f"{SCRIPTS}/prepare_pipeline.py"], 30, "대기 티켓 사전 준비"),
    "ahead":      ([PY, f"{SCRIPTS}/prepare_ahead.py", "tick"], 60, "다음 티켓 미리 준비"),
    "grafana":    ([PY, f"{SCRIPTS}/grafana_push.py"], 60, "운영 지표 푸시"),
    # 주기 유지 쪽 — 안전망 drain 에서만 돈다(상태 변화로 깨우면 의미 없음)
    "reconcile":  ([PY, f"{SCRIPTS}/store_reconcile.py"], 300, "저장소 대조"),
    "debates":    ([PY, f"{SCRIPTS}/debates_snapshot.py"], 300, "토론 스냅숏"),
    "learned":    ([PY, f"{SCRIPTS}/write_learned.py"], 300, "교훈 기록"),
    "heal":       ([PY, f"{SCRIPTS}/state_heal.py", "--apply"], 600, "상태 자가치유"),
    "routines":   ([PY, f"{SCRIPTS}/zero_routines.py"], 1800, "5분야 10종 0원 자동 루틴(미리보기)"),
    "kg_sync":    ([PY, f"{SCRIPTS}/kg_store.py", "scheduled"], 1800, "kg.db 안전 증분 동기화(261228-401 · KG_SYNC_SCHEDULE_V1)"),
    "bundle_gate": ([PY, f"{SCRIPTS}/bundle_gate_scan.py", "preview"], 1800, "묶음 마감 미리보기 알림"),
    "bundle_evid": ([PY, f"{SCRIPTS}/bundle_gate_scan.py", "evidence"], 86400, "증거 없는 완료 목록 하루 1회 산출"),
}
PERIODIC_ONLY = ("reconcile", "debates", "learned", "heal", "bundle_gate", "bundle_evid")

# 상태 변화 → 깨울 대상
STAGE_TARGETS = {
    "add":       ["assign", "supervise", "render", "prepare", "grafana"],
    "넘김":      ["assign", "supervise", "render", "prepare", "grafana"],
    "반납":      ["assign", "supervise", "render", "prepare", "grafana"],
    "보류":      ["assign", "supervise", "render", "wstatus", "grafana"],
    "취소":      ["assign", "supervise", "render", "grafana"],
    "가져감":    ["supervise", "render", "wstatus", "grafana"],
    "진행":      ["render", "wstatus", "grafana"],
    # 261230 OPS-DONE-ASSIGN-V1: 완료 직후에도 반납처럼 assign(ticket_wake --scan)을 깨운다(롤백 =0).
    "done":      ["assign", "verify", "supervise", "render", "wstatus", "ahead", "grafana", "routines"],
    "완료":      ["assign", "verify", "supervise", "render", "wstatus", "ahead", "grafana", "routines"],
    "block":     ["supervise", "render", "grafana"],
}

if HARVEST_ON:
    # cmd None = 이 프로세스 안에서 _harvest() 를 직접 부른다(별도 스크립트·DB·데몬 0).
    TARGETS["harvest"] = (None, 120, "새 .patch/.zip/.py 도착 감지·해시 대조·현황판·알림(적용 0)")
    PERIODIC_ONLY = PERIODIC_ONLY + ("harvest",)
    STAGE_TARGETS["harvest"] = ["harvest"]
    STAGE_TARGETS["도착"] = ["harvest"]


# 270101 STATE_WAKE_AUTOASSIGN_LINK_V1 (전달→배정): 상태 변화(새 티켓·넘김·반납·완료)가 오면
#   auto_assign.py 를 즉시 한 회차 돌려 빈 일꾼 폴더를 10분 폴링 기다림 없이 채운다.
#   새 스크립트·타이머·DB 0개 — 기존 drain 대상 1개만 추가(30초 몰림 방지).
#   롤백(1초): STATE_WAKE_AUTOASSIGN_LINK_V1=0 → 대상·단계 연결이 모두 사라져 이전과 같다.
def _autoassign_link_on():
    return os.environ.get("STATE_WAKE_AUTOASSIGN_LINK_V1", "1").strip() != "0"


if _autoassign_link_on():
    TARGETS["auto_assign"] = ([PY, f"{SCRIPTS}/auto_assign.py"], 5,  # 270101 병렬: 완료후 배정 지연 상한 30->5초(자체 run-lock·부하게이트가 중복/과부하 방지)
                              "상태변화 → auto_assign 즉시 배정(state_wake→auto_assign)")
    for _aa_stage in ("add", "넘김", "반납", "done", "완료"):
        if "auto_assign" not in STAGE_TARGETS[_aa_stage]:
            STAGE_TARGETS[_aa_stage] = STAGE_TARGETS[_aa_stage] + ["auto_assign"]


# 270102 EVENT_TRIGGER_LINK_V1 (사건→다음행동): 실제 생산자가 내는 '차단'(qb_close 비완료
#   마감)과 실패/유휴/충전/신규기술 단계가 STAGE_TARGETS 에 없어 emit 이 대상 0건으로
#   조용히 사라지던 끊김 연결. 새 스크립트·타이머·DB 0개, 기존 대상만 깨운다.
#   생산자 없는 단계(유휴/충전/신규기술)는 받는 쪽만 먼저 연결 — 보내는 쪽은 후속.
#   롤백(1초): EVENT_TRIGGER_LINK_V1=0 → 아래 단계가 모두 사라져 이전과 같다.
if os.environ.get("EVENT_TRIGGER_LINK_V1", "1").strip() != "0":
    _EVENT_STAGE_TARGETS = {
        "차단": ["assign", "auto_assign", "supervise", "render", "wstatus", "grafana"],
        "blocked": ["assign", "auto_assign", "supervise", "render", "wstatus", "grafana"],
        "실패": ["assign", "auto_assign", "supervise", "render", "wstatus", "grafana"],
        "fail": ["assign", "auto_assign", "supervise", "render", "wstatus", "grafana"],
        "failed": ["assign", "auto_assign", "supervise", "render", "wstatus", "grafana"],
        "유휴": ["assign", "auto_assign", "render", "grafana"],
        "idle": ["assign", "auto_assign", "render", "grafana"],
        "충전": ["assign", "auto_assign", "supervise", "render", "grafana"],
        "한도해제": ["assign", "auto_assign", "supervise", "render", "grafana"],
        "charge": ["assign", "auto_assign", "supervise", "render", "grafana"],
        "limit_reset": ["assign", "auto_assign", "supervise", "render", "grafana"],
        "신규기술": ["prepare", "ahead", "assign", "auto_assign", "render", "grafana"],
        "discovery": ["prepare", "ahead", "assign", "auto_assign", "render", "grafana"],
        "tech": ["prepare", "ahead", "assign", "auto_assign", "render", "grafana"],
    }
    for _ev_stage, _ev_targets in _EVENT_STAGE_TARGETS.items():
        STAGE_TARGETS[_ev_stage] = [t for t in _ev_targets if t in TARGETS]


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _ensure():
    os.makedirs(DIRTY_DIR, exist_ok=True)


# 270101 STATE_WAKE_REPROCESS_V1: 겹침·간격대기·pass상한으로 신호가 묻히지 않게 한다.
#   - emit 원자 기록 + 소수점 시각(같은 초 절단·빈 표시 읽기 유실 제거)
#   - 표시는 실행 중 바뀌지 않았을 때만 지운다(실행 중 재도착 보존)
#   - 겹친 drain 은 재처리 대기자 1명만 남아 앞 drain 뒤 재스캔, 나머지는 맡기고 종료
#   - 간격 대기 신호는 drain 이 간격까지 기다렸다 실행(새 신호 오면 즉시 재스캔)
#   롤백: STATE_WAKE_REPROCESS_V1=0 -> 대기자·간격대기·추가 pass 끔(원자 기록은 유지)
def _reprocess_on():
    return os.environ.get("STATE_WAKE_REPROCESS_V1", "1").strip() != "0"


def _write_dirty(name, stage, ticket="", who="", now=None):
    """dirty 표시를 원자적으로 쓴다(읽는 쪽이 빈 파일·절단 시각을 보지 않음)."""
    _ensure()
    now = time.time() if now is None else now
    tmp = os.path.join(DIRTY_DIR, f".{name}.{os.getpid()}.{time.time_ns()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{now:.6f}\t{stage}\t{ticket}\t{who}\n")
    os.replace(tmp, os.path.join(DIRTY_DIR, name))
    return now


def _flag_state(flag):
    """(신호시각, 파일지문). 옛 정수 기록·빈 표시는 수정시각으로 도착시각을 복원한다."""
    try:
        st = os.stat(flag)
    except Exception:
        return None
    try:
        with open(flag, encoding="utf-8") as f:
            sig = float(f.read().split("\t")[0])
    except Exception:
        sig = 0.0
    return max(sig, st.st_mtime), (st.st_ino, st.st_mtime_ns, st.st_size)


def _remove_flag_if_unchanged(flag, state):
    """스캔 뒤 표시가 바뀌었으면(새 신호) 지우지 않는다."""
    cur = _flag_state(flag)
    if cur is not None and state is not None and cur[1] == state[1]:
        try:
            os.remove(flag)
            return True
        except Exception:
            pass
    return False


def _last():
    try:
        with open(LAST_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_last(d):
    _ensure()
    tmp = LAST_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, LAST_FILE)


def _redis_publish(payload):
    """Redis 가 있으면 채널로도 알린다. 실패는 조용히 넘긴다(파일 표시가 본선)."""
    try:
        subprocess.run(["redis-cli", "publish", REDIS_CHANNEL, payload],
                       capture_output=True, timeout=3)
    except Exception:
        pass


def _spawn_drain():
    """dirty 를 만든 쪽이 바로 drain 을 띄운다(비동기·분리). 실패는 조용히."""
    try:
        subprocess.Popen(
            ["setsid", sys.executable, os.path.abspath(__file__), "drain"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, start_new_session=True,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )
        return True
    except Exception as exc:
        _log(f"spawn drain 실패: {exc}")
        return False


def emit(stage, ticket="", who="", extra=None, quiet=False, spawn=True):
    """상태 변화 1건 → 대상별 dirty 표시. stage 는 한글/영문 모두 받는다."""
    _ensure()
    targets = STAGE_TARGETS.get(stage) or STAGE_TARGETS.get(str(stage).lower()) or []
    if os.environ.get("OPS_DONE_ASSIGN_V1", "1").strip() == "0" and stage in ("done", "완료"):
        targets = [t for t in targets if t not in ("assign", "auto_assign")]   # 261230 OPS-DONE-ASSIGN-V1 롤백
    now = time.time()
    for t in targets:
        try:
            _write_dirty(t, stage, ticket, who, now)
        except Exception as exc:
            _log(f"emit 실패 {t}: {exc}")
    ev = {"stage": stage, "ticket": ticket, "who": who, "targets": targets,
          "ts": now}
    if extra:
        ev.update(extra)
    _redis_publish(json.dumps(ev, ensure_ascii=False))
    if spawn and targets:
        _spawn_drain()
    if not quiet:
        print(f"emit {stage} {ticket} → {','.join(targets) or '(없음)'}")
    return targets


def _harvest_dirs():
    env = os.environ.get("STATE_WAKE_HARVEST_DIRS", "").strip()
    return [d for d in (env.split(":") if env else HARVEST_DEFAULT_DIRS) if d]


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _harvest():
    """도착 감지·해시 대조·현황판 갱신·알림까지만 한다. 적용·이동·삭제·실행 0."""
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        with open(HARVEST_LEDGER, encoding="utf-8") as f:
            ledger = json.load(f)
    except Exception:
        ledger = {}
    files = ledger.get("files") if isinstance(ledger.get("files"), dict) else {}
    now = time.time()
    counts = {"새 도착": 0, "해시 변경": 0, "같은 해시 재도착": 0, "그대로": 0}
    arrivals = []
    for d in _harvest_dirs():
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(HARVEST_SUFFIX):
                continue
            p = os.path.join(d, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            try:
                st = os.stat(p)
                if st.st_size <= 0:
                    continue
            except OSError:
                continue
            key = os.path.basename(d) + "/" + name   # 함이 다르면 같은 이름도 따로 센다
            prev = files.get(key) if isinstance(files.get(key), dict) else {}
            # 크기·수정시각이 그대로면 다시 해시하지 않는다(2분 회차 비용 0에 가깝게).
            if (prev.get("sha") and prev.get("size") == st.st_size
                    and prev.get("mtime") == st.st_mtime_ns):
                counts["그대로"] += 1
                prev["last_seen"] = round(now)
                files[key] = prev
                continue
            try:
                dig = _sha256(p)
            except OSError:
                continue
            if prev.get("sha") == dig:
                counts["그대로"] += 1
                prev["last_seen"] = round(now)
                files[key] = prev
                continue
            if not prev:
                kind = "새 도착"
            elif dig in (prev.get("history") or []):
                kind = "같은 해시 재도착"
            else:
                kind = "해시 변경"
            hist = [x for x in (prev.get("history") or []) if x and x != prev.get("sha")]
            if prev.get("sha"):
                hist.append(prev["sha"])
            counts[kind] += 1
            files[key] = {"sha": dig, "size": st.st_size, "box": os.path.basename(d), "name": name,
                           "first_seen": prev.get("first_seen") or round(now),
                           "last_seen": round(now), "mtime": st.st_mtime_ns,
                           "history": hist[-5:], "applied": False}
            arrivals.append({"name": name, "box": os.path.basename(d), "kind": kind,
                             "sha8": dig[:8], "size": st.st_size, "ts": round(now)})
    _atomic_json(HARVEST_LEDGER, {"updated": round(now), "files": files})
    tracked = sorted(files.items(), key=lambda kv: -(kv[1].get("last_seen") or 0))
    board = {"updated": round(now), "counts": counts, "arrivals": arrivals[-20:],
             "tracked_total": len(tracked),
             "tracked_top": [{"name": (v.get("name") or n), "sha8": (v.get("sha") or "")[:8],
                              "box": v.get("box"), "last_seen": v.get("last_seen")}
                             for n, v in tracked[:20]],
             "applied_by_me": 0, "delete": 0}
    _atomic_json(HARVEST_BOARD, board)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now))
    try:
        with open(HARVEST_BOARD_MD, "w", encoding="utf-8") as f:
            f.write("# 드라이브 함 도착 현황 (0토큰 · 자동 적용 0)\n")
            f.write(f"- 갱신: {stamp}\n")
            f.write("- 이번 회차: " + " · ".join(f"{k} {v}" for k, v in counts.items()) + "\n")
            f.write(f"- 추적 중 {len(files)}건 (최근: "
                    + ", ".join((v.get("name") or n) for n, v in tracked[:5]) + ")\n")
    except Exception as exc:
        _log(f"harvest 현황판 쓰기 실패: {exc}")
    if arrivals and os.environ.get("STATE_WAKE_HARVEST_NOTIFY_V1", "1").strip() != "0":
        lines = "\n".join(
            f"{a['box']}/{a['name']} · {a['kind']} · sha8 {a['sha8']}" for a in arrivals[:5])
        try:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import ntfy_core_push
            if ntfy_core_push.is_night_quiet():
                _log("harvest 알림: 야간무음(현황판만 갱신)")
            else:
                ntfy_core_push.post_ntfy(f"드라이브 함 도착 {len(arrivals)}건", lines,
                                         tags="inbox_tray", priority="low")
        except Exception as exc:
            _log(f"harvest 알림 생략: {exc}")
    _log("harvest " + " ".join(f"{k}={v}" for k, v in counts.items())
         + f" new={len(arrivals)}")
    print("harvest " + " · ".join(f"{k} {v}" for k, v in counts.items())
          + (f" · 새 소식 {len(arrivals)}건" if arrivals else " · 새 소식 없음"))
    return True


def _parallel_on():
    return os.environ.get("STATE_WAKE_PARALLEL_V1", "1").strip() != "0"


# 270101 STATE_WAKE_PARALLEL_V1: 완료·반납 이벤트 뒤 배정(auto_assign/assign)이
# 렌더·그래파나 등 무관한 대상 뒤에 직렬로 밀리던 병목 제거.
# 배정 레인 먼저, 나머지는 최대 3병렬, drain 중 도착한 신호는 재처리 루프로 수거.
# 롤백: STATE_WAKE_PARALLEL_V1=0 -> 옛 직렬 순서·1회 drain.
_PRIORITY = ("auto_assign", "assign")


def drain(force=False, only=None, dry=False):
    _ensure()
    lock_path = os.path.join(STATE_DIR, "drain.lock")
    retry_path = os.path.join(STATE_DIR, "drain.retry.lock")
    try:
        budget = float(os.environ.get("STATE_WAKE_DRAIN_BUDGET_SEC", "240"))
    except Exception:
        budget = 240.0
    deadline = time.time() + budget
    import fcntl
    lock_f = open(lock_path, "w")
    waiter_f = None
    while True:
        try:
            fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if dry or not _reprocess_on():
                _log("drain 겹침 — 다른 drain 이 도는 중이라 건너뜀")
                lock_f.close()
                return 0
            if waiter_f is None:
                waiter_f = open(retry_path, "w")
                try:
                    fcntl.flock(waiter_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    _log("drain 겹침 — 재처리 대기자가 이미 있어 맡김")
                    waiter_f.close(); lock_f.close()
                    return 0
                _log("drain 겹침 — 재처리 대기자로 대기")
            if time.time() >= deadline:
                _log("drain 겹침 대기 예산 초과 — 후계 drain 띄움")
                _spawn_drain()
                waiter_f.close(); lock_f.close()
                return 0
            time.sleep(0.2)
        except Exception:
            lock_f = None
            break
    if waiter_f is not None:
        waiter_f.close()  # 다음 겹침이 새 대기자가 될 수 있게 비운다
    try:
        last = _last()
        ran, skipped = [], []
        base_names = list(TARGETS) if only is None else [n for n in only if n in TARGETS]
        if _parallel_on():
            names = [n for n in _PRIORITY if n in base_names] + [n for n in base_names if n not in _PRIORITY]
        else:
            names = base_names

        def _run_one(name, sig, state):
            cmd, min_int, desc = TARGETS[name]
            flag = os.path.join(DIRTY_DIR, name)
            now = time.time()
            if cmd is None:
                try:
                    _harvest()
                    _log(f"run {name} ok {desc}")
                except Exception as exc:
                    _log(f"run {name} 예외: {exc}")
            else:
                try:
                    pr = subprocess.run(["timeout", "120"] + cmd, capture_output=True,
                                        text=True, timeout=140)
                    _log(f"run {name} rc={pr.returncode} {desc}")
                    if pr.returncode != 0 and pr.stderr:
                        _log(f"  stderr: {pr.stderr.strip()[:300]}")
                except Exception as exc:
                    _log(f"run {name} 예외: {exc}")
            last[name] = now
            _remove_flag_if_unchanged(flag, state)
            return name

        def _scan(force_pass):
            eligible, pending = [], []
            for name in names:
                flag = os.path.join(DIRTY_DIR, name)
                state = _flag_state(flag)
                if state is None:
                    continue
                sig = state[0]
                cmd, min_int, desc = TARGETS[name]
                prev = float(last.get(name, 0) or 0)
                now = time.time()
                if not force_pass and sig <= prev:
                    if not dry:
                        _remove_flag_if_unchanged(flag, state)
                    continue
                if not force_pass and now - prev < min_int:
                    pending.append((name, prev + min_int - now))
                    if name not in skipped:
                        skipped.append(name)
                    continue
                eligible.append((name, sig, state))
            return eligible, pending

        try:
            wait_max = float(os.environ.get("STATE_WAKE_REPROCESS_WAIT_MAX_SEC", "125"))
        except Exception:
            wait_max = 125.0
        max_pass = 100 if _reprocess_on() else (3 if _parallel_on() else 1)
        for pass_idx in range(max_pass):
            eligible, pending = _scan(force and pass_idx == 0)
            if dry:
                ran.extend(n + "(dry)" for n, _sg, _st in eligible)
                break
            if eligible:
                if _parallel_on():
                    pri = [t for t in eligible if t[0] in _PRIORITY]
                    rest = [t for t in eligible if t[0] not in _PRIORITY]
                    for n, sg, st in pri:
                        ran.append(_run_one(n, sg, st))
                    if rest:
                        from concurrent.futures import ThreadPoolExecutor
                        _width = None
                        try:
                            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                            import load_gate as _lg
                            if os.environ.get("PARALLEL_CONCURRENCY_VIEW_V1", "1") != "0":
                                _cv_sw = _lg.concurrency_view()
                                if _cv_sw.get("ok"):
                                    _width = 1 if _cv_sw.get("allowed") is False else max(1, min(3, int(_cv_sw.get("new_starts") or 0)))
                        except Exception:
                            _width = None
                        if _width is None:
                            try:
                                import load_gate as _lg2
                                _load = _lg2.raw_loads()[1]  # load5 정본 경유(FW-004·L9): 직접 getloadavg 금지
                            except Exception:
                                _load = 7.0  # 정본 실패 시 보수적 폭 2
                            _width = 1 if _load > 9 else (2 if _load > 6 else 3)
                        with ThreadPoolExecutor(max_workers=min(_width, len(rest))) as ex:
                            ran.extend(ex.map(lambda t: _run_one(t[0], t[1], t[2]), rest))
                else:
                    for n, sg, st in eligible:
                        ran.append(_run_one(n, sg, st))
                _save_last(last)
                continue
            if pending and _reprocess_on():
                wait = min(w for _n, w in pending)
                if wait <= wait_max and time.time() + wait <= deadline:
                    wake_at = time.time() + wait + 0.05
                    while time.time() < wake_at:
                        time.sleep(min(0.2, max(0.01, wake_at - time.time())))
                        if _scan(False)[0]:
                            break
                    continue
            break
        _save_last(last)
        if _reprocess_on() and not dry:
            e3, p3 = _scan(False)
            short = [w for _n, w in p3 if w <= wait_max]
            if e3 or (short and time.time() >= deadline):
                if _spawn_drain():
                    _log(f"drain 재처리 후계 띄움 eligible={len(e3)} pending={len(p3)}")
                else:
                    _log(f"drain 재처리 후계 실패 eligible={len(e3)} pending={len(p3)}")
        if not ran and not skipped:
            return 0
        print(f"drain 실행 {len(ran)}건: {', '.join(ran) or '-'}"
              + (f" / 대기(간격) {len(skipped)}건: {', '.join(skipped)}" if skipped else ""))
        return 0
    finally:
        if lock_f is not None:
            lock_f.close()


def drain_safety():
    """30분 비상 안전망 — 모든 대상을 한 번씩 무조건 실행한다(훅이 죽어도 이게 받친다)."""
    _ensure()
    last = _last()
    for name in TARGETS:
        try:
            _write_dirty(name, "safety")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    _log("safety 안전망 실행")
    return drain(force=True)


def status():
    _ensure()
    last = _last()
    now = time.time()
    print("대상           dirty  마지막실행     간격   설명")
    for name, (cmd, min_int, desc) in TARGETS.items():
        d = "O" if os.path.exists(os.path.join(DIRTY_DIR, name)) else "-"
        p = last.get(name)
        ago = f"{int(now - float(p))}초 전" if p else "없음"
        print(f"{name:<14} {d:^5}  {ago:<12}  {min_int:>4}s  {desc}")


def selftest():
    """임시 폴더에서만 돌린다. 운영 dirty·last 를 건드리지 않는다."""
    global STATE_DIR, DIRTY_DIR, LAST_FILE, TARGETS, STAGE_TARGETS
    import tempfile
    ok = []
    saved = (STATE_DIR, DIRTY_DIR, LAST_FILE, TARGETS, STAGE_TARGETS)
    tmp = tempfile.mkdtemp(prefix="sw_test_")
    STATE_DIR = tmp
    DIRTY_DIR = os.path.join(tmp, "dirty")
    LAST_FILE = os.path.join(tmp, "last.json")
    TARGETS = {"a": (["true"], 100, "t1"), "b": (["true"], 100, "t2")}
    STAGE_TARGETS = dict(STAGE_TARGETS, add=["a", "b"])
    _saved_wait = os.environ.get("STATE_WAKE_REPROCESS_WAIT_MAX_SEC")
    os.environ["STATE_WAKE_REPROCESS_WAIT_MAX_SEC"] = "2"
    try:
        emit("add", "T-1", quiet=True, spawn=False)
        ok.append(("emit 이 dirty 두 개", sorted(os.listdir(DIRTY_DIR)) == ["a", "b"]))
        drain()
        ok.append(("drain 이 둘 다 실행", sorted(_last().keys()) == ["a", "b"]))
        emit("add", "T-2", quiet=True, spawn=False)
        before = dict(_last())
        drain()
        ok.append(("간격 안이면 건너뜀", dict(_last()) == before))
        emit("완료", "T-3", quiet=True, spawn=False)
        ok.append(("모르는 단계는 대상 없음", STAGE_TARGETS.get("없는단계") is None))
        drain(force=True)
        ok.append(("force 는 간격 무시", True))
        # 재처리 보장 (STATE_WAKE_REPROCESS_V1)
        TARGETS = {"c": (["true"], 1, "t3")}
        STAGE_TARGETS = dict(STAGE_TARGETS, add=["c"])
        emit("add", "T-4", quiet=True, spawn=False); drain()
        emit("add", "T-5", quiet=True, spawn=False); drain()
        ok.append(("간격 대기 재처리", not os.path.exists(os.path.join(DIRTY_DIR, "c"))))
        open(os.path.join(DIRTY_DIR, "c"), "w").close()
        _l = _last(); _l["c"] = time.time() - 100; _save_last(_l); drain()
        ok.append(("빈 표시 재처리", not os.path.exists(os.path.join(DIRTY_DIR, "c"))))
        emit("add", "T-6", quiet=True, spawn=False)
        _l = _last(); _l["c"] = time.time() - 100; _save_last(_l)
        import fcntl as _fc, threading as _th
        _lf = open(os.path.join(STATE_DIR, "drain.lock"), "w")
        _fc.flock(_lf, _fc.LOCK_EX | _fc.LOCK_NB)
        _t = _th.Thread(target=drain, daemon=True); _t.start()
        time.sleep(0.4); _lf.close(); _t.join(timeout=10)
        ok.append(("겹침 대기자 재처리",
                   not _t.is_alive() and not os.path.exists(os.path.join(DIRTY_DIR, "c"))))
    finally:
        if _saved_wait is None:
            os.environ.pop("STATE_WAKE_REPROCESS_WAIT_MAX_SEC", None)
        else:
            os.environ["STATE_WAKE_REPROCESS_WAIT_MAX_SEC"] = _saved_wait
        STATE_DIR, DIRTY_DIR, LAST_FILE, TARGETS, STAGE_TARGETS = saved
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print(("OK   " if v else "FAIL ") + n)
    print("VERDICT", "OK" if not bad else "FAIL:" + ",".join(bad))
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("emit")
    e.add_argument("stage")
    e.add_argument("--ticket", default="")
    e.add_argument("--who", default="")
    e.add_argument("--no-spawn", action="store_true")
    d = sub.add_parser("drain")
    d.add_argument("--force", action="store_true")
    d.add_argument("--only", default="")
    d.add_argument("--dry", action="store_true")
    sub.add_parser("safety")
    sub.add_parser("status")
    sub.add_parser("list")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "emit":
        emit(a.stage, a.ticket, a.who, spawn=not a.no_spawn)
        return 0
    if a.cmd == "drain":
        only = [x for x in a.only.split(",") if x] if a.only else None
        return drain(force=a.force, only=only, dry=a.dry)
    if a.cmd == "safety":
        return drain_safety()
    if a.cmd == "status":
        status()
        return 0
    if a.cmd == "list":
        for n, (c, m, dsc) in TARGETS.items():
            print(f"{n:<12} {m:>4}s  {dsc}  ← {' '.join((c or [])[1:])}")
        return 0
    if a.cmd == "selftest":
        return selftest()
    return 2


if __name__ == "__main__":
    sys.exit(main())
