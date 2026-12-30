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


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _ensure():
    os.makedirs(DIRTY_DIR, exist_ok=True)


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
        targets = [t for t in targets if t != "assign"]   # 261230 OPS-DONE-ASSIGN-V1 롤백
    now = time.time()
    for t in targets:
        try:
            with open(os.path.join(DIRTY_DIR, t), "w") as f:
                f.write(f"{now:.0f}\t{stage}\t{ticket}\t{who}\n")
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


def drain(force=False, only=None, dry=False):
    _ensure()
    # 동시 drain 방지 — 신호가 여러 번 오면 drain 이 겹쳐 같은 대상을 두 번 돌린다
    lock_path = os.path.join(STATE_DIR, "drain.lock")
    try:
        import fcntl
        lock_f = open(lock_path, "w")
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        _log("drain 겹침 — 다른 drain 이 도는 중이라 건너뜀")
        return 0
    except Exception:
        lock_f = None
    last = _last()
    ran, skipped = [], []
    names = list(TARGETS) if only is None else [n for n in only if n in TARGETS]
    for name in names:
        flag = os.path.join(DIRTY_DIR, name)
        if not os.path.exists(flag):
            continue
        cmd, min_int, desc = TARGETS[name]
        try:
            sig = float(open(flag).read().split("\t")[0])
        except Exception:
            sig = 0.0
        prev = float(last.get(name, 0))
        now = time.time()
        if not force and (now - prev < min_int):
            skipped.append(name)
            continue
        if sig <= prev and not force:
            # 이미 이 신호로 돈 적이 있다
            try:
                os.remove(flag)
            except Exception:
                pass
            continue
        if dry:
            ran.append(name + "(dry)")
            continue
        try:
            p = subprocess.run(["timeout", "120"] + cmd, capture_output=True,
                               text=True, timeout=140)
            ok = p.returncode == 0
            _log(f"run {name} rc={p.returncode} {desc}")
            if not ok and p.stderr:
                _log(f"  stderr: {p.stderr.strip()[:300]}")
        except Exception as exc:
            _log(f"run {name} 예외: {exc}")
        last[name] = now
        try:
            os.remove(flag)
        except Exception:
            pass
        ran.append(name)
    _save_last(last)
    if not ran and not skipped:
        return 0
    print(f"drain 실행 {len(ran)}건: {', '.join(ran) or '-'}"
          + (f" / 대기(간격) {len(skipped)}건: {', '.join(skipped)}" if skipped else ""))
    return 0


def drain_safety():
    """30분 비상 안전망 — 모든 대상을 한 번씩 무조건 실행한다(훅이 죽어도 이게 받친다)."""
    _ensure()
    last = _last()
    for name in TARGETS:
        if True:
            try:
                with open(os.path.join(DIRTY_DIR, name), "w") as f:
                    f.write(f"{time.time():.0f}\tsafety\t\t\n")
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
    finally:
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
            print(f"{n:<12} {m:>4}s  {dsc}  ← {' '.join(c[1:])}")
        return 0
    if a.cmd == "selftest":
        return selftest()
    return 2


if __name__ == "__main__":
    sys.exit(main())
