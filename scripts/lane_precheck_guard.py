#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lane_precheck_guard.py — 과제1(P0) E001·R005 공회전 레인 실행 전 차단 가드.

지피티 급한 4종 패치 「과제 1」의 얇은 모듈(lane_precheck_v1.py)을 N100 실정본에 맞춰 배치한 것.
  1. 필수 티켓 문맥(ticket_id)이 없는 E001·R005 레시피는 실행 입구에서 차단(execute 호출 0).
  2. 문맥 없이 연속 3회 건너뛰면 3,600초(1시간) 동안 음소거(LANE_COOL_OFF).
  3. 음소거가 만료되면 하루 1번 probe(현재 문맥 유무 확인) 결과를 남기고 다시 시도 가능.
  4. LANE_PRECHECK_V1=0 → 1초 롤백(가드 없이 execute 그대로).

상태 파일은 free_consume_daily.json 이 아니라 별도 파일을 쓴다.
  (hermes_support_daily.py의 run_free_consume_line 이 그 파일을 통째로 다시 쓰며
   `version/updated_at/days` 만 남기므로, 거기에 키를 얹으면 다음 갱신에 지워진다.)
  경로: $LANE_PRECHECK_STATE_PATH 또는 ~/.hermes/state/lane_precheck_state.json
  형식: {"version": "LANE_PRECHECK_STATE_V1", "_lane_precheck_v1": {"E001": {...}, "R005": {...}}}

테스트:
  python3 lane_precheck_guard.py --self-test normal
  python3 lane_precheck_guard.py --self-test negative
  python3 lane_precheck_guard.py --self-test all
  python3 lane_precheck_guard.py --status
번역: 0토큰 · 외부호출 0 · 삭제 0
"""
import fcntl
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

ENV = "LANE_PRECHECK_V1"
LANES = {"E001", "R005"}
LIMIT = 3
COOL_OFF = 3600
STATE_KEY = "_lane_precheck_v1"
STATE_VERSION = "LANE_PRECHECK_STATE_V1"
STATE_PATH = Path(os.environ.get(
    "LANE_PRECHECK_STATE_PATH",
    str(Path.home() / ".hermes" / "state" / "lane_precheck_state.json")
))


def _enabled():
    return os.getenv(ENV, "1").strip() != "0"


def _day(now):
    return datetime.fromtimestamp(now, ZoneInfo("Asia/Seoul")).date().isoformat()


def has_context(ctx):
    return (
        isinstance(ctx, dict)
        and isinstance(ctx.get("ticket_id"), str)
        and bool(ctx["ticket_id"].strip())
    )


def _update(path, fn):
    """상태 파일을 잠금 아래 원자적으로 갱신한다. 파일이 없으면 {}로 시작한다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")

    with open(lock_path, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)

        if path.exists() and path.stat().st_size > 0:
            with path.open(encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = {}

        if not isinstance(data, dict):
            raise ValueError("INVALID_STATE_SCHEMA")

        if "version" not in data:
            data["version"] = STATE_VERSION

        section = data.setdefault(STATE_KEY, {})
        if not isinstance(section, dict):
            raise ValueError("INVALID_STATE_SECTION")

        result = fn(section)

        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                try:
                    os.fchmod(f.fileno(), 0o644)
                except OSError:
                    pass
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return result


def _record(section, lane):
    return section.setdefault(lane, {
        "consecutive_skipped": 0,
        "muted_until": 0,
        "muted_reason": None,
        "last_probe_day": None,
        "last_probe_result": None,
    })


def _mark_skipped(rec, now, reason):
    if rec["muted_until"] > now:
        return
    rec["consecutive_skipped"] += 1
    if rec["consecutive_skipped"] >= LIMIT:
        rec["muted_until"] = now + COOL_OFF
        rec["muted_reason"] = reason


def _expire(rec, valid, now):
    if not rec["muted_until"]:
        return
    if rec["muted_until"] > now:
        return
    if rec["last_probe_day"] != _day(now):
        rec["last_probe_day"] = _day(now)
        rec["last_probe_result"] = "CONTEXT_READY" if valid else "WAITING_CONTEXT"
    rec["muted_until"] = 0
    rec["muted_reason"] = None
    rec["consecutive_skipped"] = 0


def _blocked(reason, rec=None):
    rec = rec or {}
    return {
        "status": "skipped",
        "executed": False,
        "reason": reason,
        "muted_until": rec.get("muted_until", 0),
        "muted_reason": rec.get("muted_reason"),
        "delete": 0,
    }


def daily_probe(context_by_lane, path=STATE_PATH, now=None, context_ok=has_context):
    """하루 1회 만료 프로브: 음소거가 끝난 레인 상태를 현재 문맥으로 갱신한다."""
    if not _enabled():
        return {"status": "disabled", "delete": 0}
    now = time.time() if now is None else now

    def mutate(section):
        for lane in LANES:
            rec = _record(section, lane)
            valid = context_ok((context_by_lane or {}).get(lane))
            _expire(rec, valid, now)
        return {"status": "ok", "delete": 0}

    return _update(path, mutate)


def run_lane(lane, context, execute, path=STATE_PATH, now=None,
             context_ok=has_context,
             is_skipped=lambda r: isinstance(r, dict) and r.get("status") == "skipped"):
    """레이널 실행 입구. 차단되면 execute를 부르지 않고 blocked dict를 돌려준다."""
    if not _enabled() or lane not in LANES:
        return execute(context)

    now = time.time() if now is None else now
    valid = context_ok(context)

    def precheck(section):
        rec = _record(section, lane)
        _expire(rec, valid, now)
        if rec["muted_until"] > now:
            return _blocked("LANE_COOL_OFF", rec)
        if not valid:
            _mark_skipped(rec, now, "MISSING_TICKET_CONTEXT")
            return _blocked("MISSING_TICKET_CONTEXT", rec)
        return None

    try:
        blocked = _update(path, precheck)
    except (OSError, ValueError, TypeError, KeyError):
        return _blocked("PRECHECK_STATE_UNAVAILABLE")

    if blocked is not None:
        return blocked

    # 상태 파일 잠금을 잡은 채 외부 호출하지 않는다.
    result = execute(context)

    def finish(section):
        rec = _record(section, lane)
        if is_skipped(result):
            _mark_skipped(rec, now, "RECIPE_RETURNED_SKIPPED")
        elif rec["muted_until"] <= now:
            rec["consecutive_skipped"] = 0

    # 이미 실행한 외부 호출을 상태 기록 실패 때문에 재실행하지 않는다.
    try:
        _update(path, finish)
    except (OSError, ValueError, TypeError, KeyError):
        import logging
        logging.exception("LANE_PRECHECK_STATE_WRITE_FAILED")

    return result


def status(path=STATE_PATH, now=None):
    now = time.time() if now is None else now
    p = Path(path)
    data = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    return {
        "enabled": _enabled(),
        "state_path": str(p),
        "now": now,
        "lanes": (data.get(STATE_KEY) or {}) if isinstance(data, dict) else {},
    }


def _selftest(case):
    import shutil
    if case in ("normal", "all"):
        p = Path(tempfile.mkdtemp(prefix="lane-precheck-normal-")) / "state.json"
        calls = []
        r = run_lane("E001", {"ticket_id": "TEST-001"},
                     lambda ctx: calls.append(ctx) or {"status": "done"}, path=p)
        assert r["status"] == "done", r
        assert len(calls) == 1
        shutil.rmtree(p.parent, ignore_errors=True)
        print("PASS valid_context=1 external_calls=1 delete=0")

    if case in ("negative", "all"):
        p = Path(tempfile.mkdtemp(prefix="lane-precheck-neg-")) / "state.json"
        calls = []

        def execute(ctx):
            calls.append(ctx)
            return {"status": "done"}

        r = None
        for now in (1000, 1001, 1002):
            r = run_lane("E001", None, execute, path=p, now=now)
            assert r["status"] == "skipped", r
        assert len(calls) == 0
        assert r["muted_until"] == 4602, r
        assert r["muted_reason"] == "MISSING_TICKET_CONTEXT"

        r = run_lane("E001", {"ticket_id": "TEST"}, execute, path=p, now=1003)
        assert r["reason"] == "LANE_COOL_OFF", r
        assert len(calls) == 0

        daily_probe({"E001": {"ticket_id": "TEST"}}, path=p, now=4603)
        s = json.loads(p.read_text())["_lane_precheck_v1"]["E001"]
        assert s["muted_until"] == 0
        assert s["last_probe_result"] == "CONTEXT_READY"
        assert s["last_probe_day"] == "1970-01-01"

        r = run_lane("E001", {"ticket_id": "TEST"}, execute, path=p, now=4604)
        assert len(calls) == 1
        assert r["status"] == "done"

        # 롤백 스위치: LANE_PRECHECK_V1=0 이면 상태 파일 없이 execute 그대로.
        os.environ[ENV] = "0"
        try:
            p2 = p.parent / "rollback_state.json"
            calls2 = []
            r2 = run_lane("E001", None, lambda ctx: calls2.append(ctx) or {"status": "done"}, path=p2)
            assert r2["status"] == "done" and len(calls2) == 1
            assert not p2.exists()
        finally:
            os.environ.pop(ENV, None)

        shutil.rmtree(p.parent, ignore_errors=True)
        print("PASS missing_context=3 external_calls_before_probe=0")
        print("PASS cool_off=3600 probe=PASS recovery=PASS delete=0")
        print("PASS rollback_flag_off=1 state_file_untouched=1")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) >= 2 and argv[0] == "--self-test":
        _selftest(argv[1])
        return 0
    if argv and argv[0] == "--status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    print("usage: lane_precheck_guard.py --self-test normal|negative|all | --status")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
