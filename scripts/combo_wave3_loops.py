#!/usr/bin/env python3
"""combo_wave3_loops.py — 3차 복리 조합 4대 폐루프 얇은 헬퍼 (261227-COMBO-101-150-4LOOPS).

새 데몬·서버·DB 0개. 기존 단일 진입점(work_core.py · n100_diag_snapshot.py)에 얹는 순수 함수 모음.

  · T04 생산성   : StageTimer + e2e_record() — E2E 단계(s) 시간 기록(jsonl) + 병목 Top1 1줄
                   (배선: work_core.py run → report["e2e"], 롤백 WAVE3_E2E_TIMER_V1=0)
  · T26 학습     : norm_error_line() / compress_log() — 로그·오류 정규화 압축(반복 패턴 TopN)
  · T39 학습     : append_success_lesson() — 성공 패턴을 lessons_work_core.md 에 1줄 환류
                   ('+' 줄 — 기존 '-' 실패교훈만 읽는 recent_failure_lesson 과 분리)
                   (배선: work_core.py stage_close → learn_from_report(), 롤백 WAVE3_LEARN_LESSON_V1=0)
  · T33 데이터   : snapshot_consistency() — 같은 시각 스냅샷 일관성(시각 일치·카운트 항등식·신선도)
                   (배선: n100_diag_snapshot.py build_snapshot → out["consistency"],
                    롤백 WAVE3_SNAPSHOT_CONSISTENCY_V1=0)
  · T44 협업/앱  : bundle_summary() — 실행 결과 + 완료기준 + 검증을 한 묶음 요약
                   (배선: work_core.py run/verify → report["bundle"], 롤백 WAVE3_BUNDLE_SUMMARY_V1=0)

공통 롤백: WAVE3_LOOPS_V1=0 → 위 4종 전부 즉시 OFF.
  · WASTE-GUARD : 중간 낭비 막기 3종 — repeat_read_warn(반복 읽기 10회 경보) ·
                   lock_wait_guard(잠금 대기 최대 2회·30초 상한 → 즉시 HOLD) ·
                   verify_budget_guard(검사 시간 VERIFY_BUDGET_SEC=120s·CPU 상한 경고)
                   (롤백 WAVE3_WASTE_GUARD_V1=0)
CLI: combo_wave3_loops.py --selftest
     combo_wave3_loops.py e2e-top1 [--limit N]
     combo_wave3_loops.py digest <로그파일|-> [--top N]
     combo_wave3_loops.py snapshot-check [--json]
     combo_wave3_loops.py bundle <work_core 영수증.json>
"""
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

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
STATE = HERMES / "state"
E2E_LOG = STATE / "wave3_e2e_stage_times.jsonl"
E2E_KEEP = 4000
LESSONS = STATE / "lessons_work_core.md"
CONSISTENCY_OUT = STATE / "wave3_snapshot_consistency.json"
DIGEST_OUT = STATE / "wave3_error_digest.json"
SNAP_FULL = STATE / "N100_진단스냅샷.json"
SNAP_SLIM = STATE / "N100_진단스냅샷_slim.json"
SNAP_BOARD = STATE / "N100_오늘의_상황판.md"
SNAP_RECEIPT = STATE / "N100_최근완료_영수증.md"
QUEUE = HERMES / "local_queue" / "백로그_큐"
SUCCESS_PREFIX = "+ "
SUCCESS_KEEP = 200
_OFF = ("0", "false", "off", "no")


def _warn_io(context: str, exc: Exception) -> None:
    # 선택 입력 부재(FileNotFoundError)는 정상 폴백이라 조용히 두고, 그 밖 실패는 stderr 1줄로 드러낸다 (270101-226).
    if isinstance(exc, FileNotFoundError):
        return
    print(f"[combo_wave3_loops] {context} failed: {exc}", file=sys.stderr)


def flag_on(name: str) -> bool:
    """기본 1(켬). WAVE3_LOOPS_V1=0 또는 해당 플래그=0/false/off/no 면 즉시 롤백."""
    if os.getenv("WAVE3_LOOPS_V1", "1").strip().lower() in _OFF:
        return False
    return os.getenv(name, "1").strip().lower() not in _OFF


def contract6_on(specific: str | None = None) -> bool:
    """261228 공통 계약 6가지 배선(④ 실패 출구 · ⑥ 실제 성과 영수증).
    롤백(1초): CONTRACT6_WIRE_V1=0 전체 · CONTRACT6_FAILURE_EXIT_V1=0 · CONTRACT6_PERF_RECEIPT_V1=0."""
    if os.getenv("CONTRACT6_WIRE_V1", "1").strip().lower() in _OFF:
        return False
    if os.getenv("WAVE3_LOOPS_V1", "1").strip().lower() in _OFF:
        return False
    return True if not specific else os.getenv(specific, "1").strip().lower() not in _OFF


def _cpu_snapshot():
    """현재 프로세스·자식 프로세스 CPU 시간(초)과 최대 메모리(KB). 실패 시 None."""
    try:
        import resource
        s = resource.getrusage(resource.RUSAGE_SELF)
        c = resource.getrusage(resource.RUSAGE_CHILDREN)
        return {"self_s": s.ru_utime + s.ru_stime, "child_s": c.ru_utime + c.ru_stime,
                "rss_peak_kb": int(s.ru_maxrss)}
    except Exception:
        return None


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


# ══════════════════════ 261228 WASTE-GUARD: 작업 중간 낭비 막기 3종 ══════════════════════
#  ① 반복 읽기/재호출 경보(repeat_read_warn · detect_repeat_reads) — 10회 초과 시 경고
#  ② 잠금 대기 상한(lock_wait_guard) — core_lock 충돌 시 최대 2회·30초만 확인 후 즉시 HOLD
#  ③ 검사 시간·CPU 상한(verify_budget_guard) — 단계 시간 VERIFY_BUDGET_SEC(120s)·CPU 상한 초과 경고
#  경고/차단은 모두 STATE/wave3_waste_guard_receipts.jsonl 에 영수증 1줄 + 쉬운 한글 1줄(line).
#  롤백(1초): WAVE3_WASTE_GUARD_V1=0 → 3종 전부 OFF(기존 동작 그대로). 새 DB·데몬·타이머 0.
WASTE_GUARD_FLAG = "WAVE3_WASTE_GUARD_V1"
WASTE_RECEIPT_KEEP = 2000
WASTE_GUARD_MAX_PRINT = 400
REPEAT_READ_THRESHOLD = 10
LOCK_WAIT_MAX_TRIES = 2
LOCK_WAIT_MAX_SEC = 30.0
VERIFY_BUDGET_SEC = 120.0
VERIFY_CPU_BUDGET_SEC = 120.0


def waste_guard_on(specific: str | None = None) -> bool:
    """261228 중간 낭비 막기 3종 스위치. 롤백(1초): WAVE3_WASTE_GUARD_V1=0 (WAVE3_LOOPS_V1=0 포함)."""
    if os.getenv("WAVE3_LOOPS_V1", "1").strip().lower() in _OFF:
        return False
    if os.getenv(WASTE_GUARD_FLAG, "1").strip().lower() in _OFF:
        return False
    return True if not specific else os.getenv(specific, "1").strip().lower() not in _OFF


def _wg_log_path() -> Path:
    """경고/차단 영수증 jsonl 경로(새 DB 0 — STATE 아래 jsonl 1개, 최대 2000줄 유지)."""
    return Path(STATE) / "wave3_waste_guard_receipts.jsonl"


def _wg_float_env(name: str, default: float) -> float:
    try:
        v = float(os.getenv(name, str(default)))
        return v if v > 0 else float(default)
    except Exception:
        return float(default)


def _wg_receipt(kind: str, code: str, detail: dict | None = None, ticket: str = "") -> dict:
    """낭비 경고(kind=warn)·차단(kind=block) 영수증 1건을 jsonl 에 남기고 그 기록을 돌려준다.
    stdout 은 쓰지 않는다(work_core JSON 출력 오염 방지) — 쉬운 한글 1줄은 rec['line']·호출자 반환값으로."""
    d = dict(detail or {})
    line = str(d.get("line") or "").strip() or "%s | %s" % (code, kind)
    rec = {"ts": _now_iso(), "kind": kind, "code": code,
           "ticket": str(ticket or d.get("ticket") or "-")[:80], "detail": d, "line": line[:WASTE_GUARD_MAX_PRINT]}
    try:
        _append_jsonl(_wg_log_path(), rec, keep=WASTE_RECEIPT_KEEP)
    except Exception:
        pass
    return rec


def repeat_read_warn(counts: dict | None, key: str, threshold: int = REPEAT_READ_THRESHOLD,
                     ticket: str = "", record: bool = True) -> dict:
    """① 같은 파일/작업 재호출 카운터 헬퍼 — counts[key] 를 +1 하고 threshold(기본 10) 초과 시 경고.
    counts 에 카운터 dict 를 넘기면 그 자리에서 갱신되고, 결과의 counts 로도 돌려준다."""
    if not waste_guard_on():
        return {"enabled": False, "warn": False, "code": "OFF", "key": str(key), "count": None,
                "threshold": int(threshold), "line": ""}
    c = counts if isinstance(counts, dict) else {}
    k = str(key or "?")
    thr = max(1, int(threshold))
    c[k] = int(c.get(k) or 0) + 1
    n = c[k]
    warn = n > thr
    out = {"enabled": True, "warn": warn, "code": ("WASTE_REPEAT_READ" if warn else "OK"),
           "key": k, "count": n, "threshold": thr, "counts": c}
    if warn:
        out["line"] = "반복 읽기 경고 | %s %d회(기준 %d회 초과) — 한 번 읽고 캐시하거나 재호출을 끊으세요" % (k, n, thr)
        if record and (n == thr + 1 or n % 10 == 0):
            out["receipt"] = _wg_receipt("warn", "WASTE_REPEAT_READ",
                                         {"key": k, "count": n, "threshold": thr, "ticket": ticket,
                                          "line": out["line"]}, ticket=ticket)
    else:
        out["line"] = "반복 읽기 확인 | %s %d/%d회" % (k, n, thr)
    return out


def detect_repeat_reads(report: dict, threshold: int = REPEAT_READ_THRESHOLD, ticket: str = "",
                        log_path=None, record: bool = True) -> dict:
    """① report 안의 파일 읽기 흔적(file_reads/reads/read_counts/checks target)과 최근 e2e 기록의
    같은 작업(티켓) 재호출 횟수를 세어 threshold(기본 10) 초과면 경고+영수증. 없으면 지어내지 않는다."""
    if not waste_guard_on():
        return {"enabled": False, "warn": False, "counts_top": [], "warnings": [], "warn_count": 0, "line": ""}
    r = report or {}
    thr = max(1, int(threshold))
    counts = {}

    def _bump(k):
        k = str(k or "").strip()
        if k:
            counts[k] = counts.get(k, 0) + 1

    # 1) 명시적 읽기 목록·카운터: report / intake / exec / prep
    for holder in (r, r.get("intake") or {}, r.get("exec") or {}, r.get("prep") or {}):
        if not isinstance(holder, dict):
            continue
        for key in ("file_reads", "reads", "read_files"):
            val = holder.get(key)
            if isinstance(val, list):
                for it in val:
                    if isinstance(it, dict):
                        _bump(it.get("path") or it.get("file") or it.get("key") or "")
                    else:
                        _bump(it)
            elif isinstance(val, dict):
                for k, v in val.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        counts[str(k)] = counts.get(str(k), 0) + int(v)
                    else:
                        _bump(k)
        rc = holder.get("read_counts")
        if isinstance(rc, dict):
            for k, v in rc.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    counts[str(k)] = counts.get(str(k), 0) + int(v)
    # 2) checks 안에 같은 target 이 반복된 흔적
    v = r.get("verify") if isinstance(r.get("verify"), dict) else {}
    checks = v.get("checks") if isinstance(v.get("checks"), list) else []
    for c in checks:
        if isinstance(c, dict):
            tgt = str(c.get("target") or "").strip()
            if tgt:
                _bump(tgt)
    # 3) 호출자가 repeat_read_warn 으로 모은 카운터(repeat_reads/read_counter)
    for key in ("repeat_reads", "read_counter", "waste_read_counts"):
        val = r.get(key)
        if isinstance(val, dict):
            for k, vv in val.items():
                if isinstance(vv, (int, float)) and not isinstance(vv, bool):
                    counts[str(k)] = max(counts.get(str(k), 0), int(vv))
    # 4) 최근 e2e 기록에서 같은 작업(티켓) 반복 재호출 흔적(이번 실행 포함)
    tid = str(ticket or r.get("ticket") or r.get("query") or "").strip()
    if tid:
        lp = Path(log_path) if log_path else E2E_LOG
        try:
            if lp.exists():
                n_task = 1
                for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]:
                    try:
                        d = json.loads(ln)
                    except Exception:
                        continue
                    if isinstance(d, dict) and str(d.get("ticket") or "").strip() == tid:
                        n_task += 1
                if n_task > 1:
                    counts["작업:" + tid] = max(counts.get("작업:" + tid, 0), n_task)
        except Exception:
            pass
    warnings = []
    for k, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if n > thr:
            line = "반복 읽기 경고 | %s %d회(기준 %d회 초과) — 한 번 읽고 캐시하거나 재호출을 끊으세요" % (k, n, thr)
            w = {"code": "WASTE_REPEAT_READ", "key": k, "count": n, "threshold": thr, "line": line}
            warnings.append(w)
            if record:
                _wg_receipt("warn", "WASTE_REPEAT_READ",
                            {"key": k, "count": n, "threshold": thr, "ticket": tid, "line": line}, ticket=tid)
            if len(warnings) >= 20:
                break
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
    out = {"enabled": True, "warn": bool(warnings), "threshold": thr,
           "counts_top": [{"key": k, "count": n} for k, n in top],
           "warnings": warnings, "warn_count": len(warnings)}
    out["line"] = (" · ".join(w["line"] for w in warnings)[:WASTE_GUARD_MAX_PRINT] if warnings
                   else ("반복 읽기 없음 (최다 %s %d회)" % (top[0][0], top[0][1]) if top else "반복 읽기 기록 없음"))
    return out


def verify_budget_guard(stages_ms: dict | None = None, total_ms=None, cpu_ms=None,
                        stage_name: str = "", budget_sec: float | None = None,
                        cpu_budget_sec: float | None = None, ticket: str = "",
                        record: bool = True) -> dict:
    """③ 검사 시간·CPU 상한 — 단일 단계가 VERIFY_BUDGET_SEC(기본 120s) 또는 CPU 가
    VERIFY_CPU_BUDGET_SEC(기본 120s)를 넘으면 WASTE_BUDGET_EXCEEDED 경고+영수증."""
    if not waste_guard_on():
        return {"enabled": False, "ok": True, "warn": False, "warnings": [], "warn_count": 0, "line": ""}
    b = float(budget_sec) if budget_sec is not None else _wg_float_env("VERIFY_BUDGET_SEC", VERIFY_BUDGET_SEC)
    cb = float(cpu_budget_sec) if cpu_budget_sec is not None else _wg_float_env("VERIFY_CPU_BUDGET_SEC", VERIFY_CPU_BUDGET_SEC)
    b_ms, cb_ms = b * 1000.0, cb * 1000.0
    warnings = []
    st = stages_ms if isinstance(stages_ms, dict) else {}
    for k, v in st.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) > b_ms:
            line = "검사 예산 초과 | 단계 %s %.1fs (예산 %.0fs)" % (k, float(v) / 1000.0, b)
            warnings.append({"code": "WASTE_BUDGET_EXCEEDED", "kind": "stage_time",
                             "stage": str(k), "ms": round(float(v), 1), "budget_sec": b, "line": line})
    if not warnings and not st and isinstance(total_ms, (int, float)) and not isinstance(total_ms, bool) \
            and float(total_ms) > b_ms:
        line = "검사 예산 초과 | %s %.1fs (예산 %.0fs)" % (stage_name or "전체", float(total_ms) / 1000.0, b)
        warnings.append({"code": "WASTE_BUDGET_EXCEEDED", "kind": "stage_time",
                         "stage": stage_name or "total", "ms": round(float(total_ms), 1),
                         "budget_sec": b, "line": line})
    if isinstance(cpu_ms, (int, float)) and not isinstance(cpu_ms, bool) and float(cpu_ms) > cb_ms:
        line = "검사 CPU 상한 초과 | CPU %.1fs (상한 %.0fs)" % (float(cpu_ms) / 1000.0, cb)
        warnings.append({"code": "WASTE_BUDGET_EXCEEDED", "kind": "cpu",
                         "ms": round(float(cpu_ms), 1), "cpu_budget_sec": cb, "line": line})
    for w in warnings:
        w["ticket"] = str(ticket or "-")
        if record:
            _wg_receipt("warn", "WASTE_BUDGET_EXCEEDED",
                        dict(w, budget_sec=b, cpu_budget_sec=cb), ticket=ticket)
    out = {"enabled": True, "ok": not warnings, "warn": bool(warnings),
           "code": ("WASTE_BUDGET_EXCEEDED" if warnings else "OK"),
           "budget_sec": b, "cpu_budget_sec": cb, "stage_name": stage_name,
           "warnings": warnings, "warn_count": len(warnings)}
    out["line"] = (" · ".join(w["line"] for w in warnings)[:WASTE_GUARD_MAX_PRINT] if warnings
                   else "검사 예산 OK (단계 %.0fs·CPU %.0fs 상한)" % (b, cb))
    return out


def _wg_core_lock_status(core_lock_script: str | None = None, timeout: float = 10.0) -> dict:
    """core_lock.py status --json 실측(비차단). 실패 시 available False."""
    import subprocess
    script = core_lock_script or str(Path(__file__).resolve().parent / "core_lock.py")
    if not os.path.isfile(script):
        return {"available": False, "open": [], "reservations": [], "error": "core_lock.py 없음"}
    try:
        cp = subprocess.run([sys.executable, script, "status", "--json"], capture_output=True,
                            text=True, timeout=timeout)
        j = json.loads(cp.stdout or "{}")
        op = j.get("open") or []
        rs = j.get("reservations") or []
        return {"available": True, "open": op, "reservations": rs,
                "open_count": int(j.get("open_count") or len(op))}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "open": [], "reservations": [], "error": str(e)[:120]}


def _wg_find_conflicts(status: dict, paths=None, worker: str = "") -> list:
    """core_lock open·reservation 중 대상 paths 와 겹치는 다른 일꾼 보유분만 골라낸다."""
    want = {}
    for p in (paths or []):
        ep = os.path.expanduser(str(p or "").strip())
        if ep:
            try:
                want[os.path.realpath(ep)] = str(p)
            except Exception:
                want[ep] = str(p)
    w = os.path.basename(str(worker or "").strip())
    out, seen = [], set()
    for rec in list((status or {}).get("open") or []) + list((status or {}).get("reservations") or []):
        if not isinstance(rec, dict):
            continue
        f = str(rec.get("file") or "")
        try:
            rf = os.path.realpath(f) if f else ""
        except Exception:
            rf = f
        if want and rf not in want:
            continue
        holder = os.path.basename(str(rec.get("who") or "").strip())
        if w and holder == w:
            continue
        key = (rf or f, holder)
        if key in seen:
            continue
        seen.add(key)
        out.append({"file": f or want.get(rf, ""), "who": rec.get("who") or "",
                    "why": str(rec.get("why") or "")[:120],
                    "minutes_left": rec.get("minutes_left")})
    return out


def lock_wait_guard(paths=None, max_tries: int = LOCK_WAIT_MAX_TRIES, max_sec: float = LOCK_WAIT_MAX_SEC,
                    worker: str = "", check_fn=None, sleep_fn=None, core_lock_script: str | None = None,
                    ticket: str = "", record: bool = True) -> dict:
    """② 잠금 대기 상한 — core_lock 보유 충돌 시 20회씩 폴링하지 않고 최대 2회(30초)만
    확인한 뒤 즉시 HOLD 반환. max_tries/max_sec 를 크게 넘겨도 2회·30초로 하드 상한한다.
    check_fn(없으면 core_lock.py status --json 실측) → status dict. sleep_fn 은 시험용 주입."""
    if not waste_guard_on():
        return {"enabled": False, "verdict": "READY", "hold": False, "tries": 0, "waited_s": 0.0,
                "conflicts": [], "code": "OFF", "warn": False, "line": ""}
    tries_max = min(max(1, int(max_tries)), LOCK_WAIT_MAX_TRIES)
    sec_max = min(max(0.0, float(max_sec)), LOCK_WAIT_MAX_SEC)
    slp = sleep_fn or time.sleep
    t0 = time.monotonic()
    deadline = t0 + sec_max
    tries = 0
    conflicts = []
    status = {}
    while tries < tries_max:
        tries += 1
        if check_fn is not None:
            try:
                status = check_fn() or {}
            except Exception as e:  # noqa: BLE001
                status = {"available": False, "open": [], "reservations": [], "error": str(e)[:120]}
        else:
            status = _wg_core_lock_status(core_lock_script)
        conflicts = _wg_find_conflicts(status, paths, worker=worker)
        if not conflicts:
            waited = round(time.monotonic() - t0, 2)
            return {"enabled": True, "verdict": "READY", "hold": False, "tries": tries,
                    "max_tries": tries_max, "waited_s": waited, "max_sec": sec_max,
                    "conflicts": [], "code": "OK", "warn": False,
                    "line": "잠금 대기 OK | 충돌 없음 (%d회 확인 · %.1fs)" % (tries, waited)}
        if tries >= tries_max:
            break
        remain = deadline - time.monotonic()
        if remain <= 0:
            break
        sleep_s = min(remain, sec_max / max(1, tries_max))
        if sleep_s > 0:
            slp(sleep_s)
        if time.monotonic() >= deadline:
            break
    waited = round(time.monotonic() - t0, 2)
    who = ", ".join(sorted({str(c.get("who") or "?") for c in conflicts}))[:80]
    blocked_file = conflicts[0].get("file") if conflicts else "-"
    line = "잠금 대기 상한 → HOLD | %s 보유 중 (%s) · %d회/%.1fs 만에 즉시 넘김" % (
        who or "다른 일꾼", blocked_file, tries, waited)
    out = {"enabled": True, "verdict": "HOLD", "hold": True, "tries": tries, "max_tries": tries_max,
           "waited_s": waited, "max_sec": sec_max, "conflicts": conflicts,
           "code": "WASTE_LOCK_WAIT_HOLD", "warn": True, "line": line[:WASTE_GUARD_MAX_PRINT],
           "next_action": "잠금 보유자가 끝난 뒤 같은 티켓으로 다시 호출하세요"}
    if record:
        out["receipt"] = _wg_receipt("block", "WASTE_LOCK_WAIT_HOLD",
                                     {"conflicts": conflicts[:5], "tries": tries, "waited_s": waited,
                                      "max_sec": sec_max, "ticket": ticket, "line": out["line"]}, ticket=ticket)
    return out


# ══════════════════════ T04 생산성: E2E 단계 시간 기록 + 병목 Top1 ══════════════════════
class StageTimer:
    """단계 이름마다 mark(name) 를 부르면 직전 mark 이후 경과 ms 를 기록한다."""

    def __init__(self):
        self._last = time.perf_counter()
        self.stages = {}
        self.cpu_start = _cpu_snapshot()  # 261228 CONTRACT6 ⑥: 시작 시점 CPU/WAL 기준선
        self.ticket = ""
        self.read_counts = {}   # 261228 WASTE-GUARD ① 같은 파일/작업 재호출 카운터
        self.mark_counts = {}   # 261228 WASTE-GUARD ① 같은 단계 반복 호출 카운터
        self.warnings = []      # 261228 WASTE-GUARD: mark 중 감지한 반복·예산 경고
        self.budget_warned = set()  # 261228 WASTE-GUARD ③: mark 단계에서 이미 예산 경고한 단계명

    def mark(self, name: str):
        now = time.perf_counter()
        ms = round((now - self._last) * 1000.0, 1)
        nm = str(name)
        self.stages[nm] = ms
        self._last = now
        if waste_guard_on():
            try:
                self.mark_counts[nm] = self.mark_counts.get(nm, 0) + 1
                rw = repeat_read_warn(self.read_counts, "단계:" + nm, ticket=self.ticket)
                if rw.get("warn"):
                    self.warnings.append({"code": "WASTE_REPEAT_READ", "kind": "stage_repeat",
                                          "key": rw.get("key"), "stage": nm, "count": rw.get("count"),
                                          "threshold": rw.get("threshold"), "line": rw.get("line")})
                b_ms = _wg_float_env("VERIFY_BUDGET_SEC", VERIFY_BUDGET_SEC) * 1000.0
                if ms > b_ms:
                    bg = verify_budget_guard({nm: ms}, ticket=self.ticket)
                    for w in bg.get("warnings") or []:
                        w["kind"] = "stage_time"
                        self.warnings.append(w)
                    self.budget_warned.add(nm)
                if len(self.warnings) > 20:
                    del self.warnings[:-20]
            except Exception:
                pass
        return ms

    def note_read(self, path: str, threshold: int = REPEAT_READ_THRESHOLD) -> dict:
        """① 같은 파일 읽기 신호를 세고 10회 초과 시 반복 읽기 경고(영수증 포함)."""
        return repeat_read_warn(self.read_counts, "파일:" + str(path), threshold=threshold, ticket=self.ticket)

    def budget_check(self) -> dict:
        """③ 지금까지 단계 시간·CPU 가 예산을 넘었는지 확인(영수증 포함)."""
        cpu_ms = None
        if isinstance(self.cpu_start, dict) and self.cpu_start.get("self_s") is not None:
            c1 = _cpu_snapshot()
            if c1:
                cpu_ms = round(max(0.0, (c1["self_s"] - self.cpu_start["self_s"])
                                  + (c1["child_s"] - self.cpu_start["child_s"])) * 1000.0, 1)
        return verify_budget_guard(self.stages, total_ms=self.total_ms(), cpu_ms=cpu_ms, ticket=self.ticket)

    def total_ms(self) -> float:
        return round(sum(v for v in self.stages.values() if isinstance(v, (int, float))), 1)


def bottleneck_top1(stages_ms: dict) -> dict:
    """단계 dict 에서 가장 오래 걸린 1단계 → {stage, ms, share_pct, line}."""
    items = [(str(k), float(v)) for k, v in (stages_ms or {}).items()
             if isinstance(v, (int, float)) and not isinstance(v, bool)]
    total = sum(v for _, v in items)
    if not items or total <= 0:
        return {"stage": "", "ms": 0.0, "share_pct": 0.0, "line": "병목 Top1: 기록 없음"}
    st, ms = max(items, key=lambda kv: kv[1])
    share = round(ms * 100.0 / total, 1)
    return {"stage": st, "ms": round(ms, 1), "share_pct": share,
            "line": "병목 Top1: %s %.2fs (%.1f%%)" % (st, ms / 1000.0, share)}


def _append_jsonl(path: Path, rec: dict, keep: int = E2E_KEEP) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if len(lines) > keep:
            _atomic_write_text(path, "\n".join(lines[-keep:]) + "\n")
    except Exception:
        pass


def e2e_record(report: dict, timer: StageTimer, ticket: str = "", receipt_path: str = "",
               log_path: str | Path | None = None) -> dict | None:
    """E2E 단계 시간을 jsonl 에 1줄 남기고, report 에 넣을 e2e 요약(dict)을 돌려준다."""
    if not flag_on("WAVE3_E2E_TIMER_V1") or timer is None:
        return None
    stages = dict(timer.stages)
    total = timer.total_ms()
    top = bottleneck_top1(stages)
    tid = str(ticket or report.get("ticket") or report.get("query") or "-").strip() or "-"
    rp = receipt_path or (report.get("close") or {}).get("saved") or ""
    lp = Path(log_path) if log_path else E2E_LOG
    # 261228 CONTRACT6 ⑥: 시간 + CPU + 토큰 + 실사용 + 오류 감소를 한 작업 단위 성과 영수증으로 묶는다(롤백 CONTRACT6_WIRE_V1=0).
    perf = None
    if contract6_on("CONTRACT6_PERF_RECEIPT_V1"):
        try:
            perf = perf_receipt(report, cpu_start=getattr(timer, "cpu_start", None), exclude_receipt=rp, total_ms=total)
        except Exception:
            perf = None
    # 261228 WASTE-GUARD: 반복 읽기·재호출 + 검사 시간·CPU 상한을 같은 e2e/perf 요약에 자동 기록(롤백 WAVE3_WASTE_GUARD_V1=0).
    wg = None
    if waste_guard_on():
        try:
            cpu_run_ms = None
            c0 = getattr(timer, "cpu_start", None)
            if isinstance(c0, dict) and c0.get("self_s") is not None:
                c1 = _cpu_snapshot()
                if c1:
                    cpu_run_ms = round(max(0.0, (c1["self_s"] - c0["self_s"])
                                      + (c1["child_s"] - c0["child_s"])) * 1000.0, 1)
            bg = verify_budget_guard({k: v for k, v in stages.items()
                                      if k not in (getattr(timer, "budget_warned", None) or set())},
                                     total_ms=(total if not stages else None), cpu_ms=cpu_run_ms, ticket=tid)
            rr = detect_repeat_reads(report, ticket=tid, log_path=lp)
            warns, seen = [], set()
            for w in list(bg.get("warnings") or []) + list(rr.get("warnings") or []) \
                    + list(getattr(timer, "warnings", None) or []):
                k = (w.get("code"), w.get("kind"), w.get("stage"), w.get("key"), w.get("line"))
                if k in seen:
                    continue
                seen.add(k)
                warns.append(w)
            wg = {"enabled": True, "warn": bool(warns), "warn_count": len(warns),
                  "codes": sorted({w.get("code") for w in warns if w.get("code")}) or ["OK"],
                  "counts_top": rr.get("counts_top") or [],
                  "warnings": warns[:20], "budget_sec": bg.get("budget_sec"),
                  "cpu_budget_sec": bg.get("cpu_budget_sec"),
                  "receipt_log": str(_wg_log_path()),
                  "line": (" · ".join(w.get("line") or "" for w in warns)[:WASTE_GUARD_MAX_PRINT] if warns
                           else (rr.get("line") or "낭비 경보 없음"))}
        except Exception:
            wg = None
    rec = {"ts": _now_iso(), "ticket": tid, "status": report.get("status"),
           "outcome": report.get("outcome"), "total_ms": total,
           "stages_ms": stages, "bottleneck_top1": top}
    if perf:
        rec["perf"] = perf
    if wg:
        rec["waste_guard"] = wg
        if perf is not None:
            perf["waste_guard"] = wg
    try:
        _append_jsonl(lp, rec)
    except Exception:
        pass
    e2e = {"total_ms": total, "stages_ms": stages, "bottleneck_top1": top,
           "line": "E2E %.2fs · %s" % (total / 1000.0, top["line"]),
           "log": str(lp)}
    if perf:
        e2e["perf"] = perf
        e2e["line"] = e2e["line"] + " · " + perf.get("line", "")
    if wg:
        e2e["waste_guard"] = wg
        if wg.get("warn"):
            e2e["line"] = e2e["line"] + " · " + wg.get("line", "")
    # 방금 저장된 영수증 JSON 에 e2e 를 덧붙인다(close 가 끝난 뒤 호출되므로).
    if rp and os.path.isfile(rp):
        try:
            with open(rp, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                d["e2e"] = e2e
                if perf:
                    d["perf"] = perf
                # 261229 STATS_LAYER_MIN_CONTRACT: 영수증에 최소 4필드(phase_ms·dup_reads·reclaim_waste_min·token_usage)를 붙인다.
                # 결측은 null 유지(0 치환 금지) · 롤백(1초): STATS_LAYER_V1=0.
                try:
                    if os.environ.get("STATS_LAYER_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
                        import stats_core as _sl_sc
                        _sl_sc.stats_layer_stamp(d)
                except Exception:
                    pass
                try:  # 261230 #5431-(1) NET_BENEFIT_V1: e2e·perf 시간 확정 뒤 순이익 1줄 갱신(기존 필드만) · 롤백 NET_BENEFIT_V1=0
                    if os.environ.get("NET_BENEFIT_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
                        import stats_core as _sl_sc
                        _nb = _sl_sc.net_benefit_fields(d)
                        if isinstance(_nb, dict):
                            d["net_benefit"] = _nb
                except Exception:
                    pass
                _atomic_write_text(rp, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        except Exception as _e:
            _warn_io("e2e_receipt_stamp", _e)
    return e2e


def read_e2e_records(log_path: str | Path | None = None, limit: int = 200):
    lp = Path(log_path) if log_path else E2E_LOG
    if not lp.exists():
        return []
    out = []
    try:
        lines = lp.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, limit):]
    except Exception:
        return []
    for ln in lines:
        try:
            d = json.loads(ln)
            if isinstance(d, dict) and isinstance(d.get("stages_ms"), dict):
                out.append(d)
        except Exception:
            continue
    return out


def aggregate_top1(limit: int = 200, log_path: str | Path | None = None) -> dict:
    """최근 E2E 기록들의 단계별 평균 → 병목 Top1."""
    recs = read_e2e_records(log_path, limit)
    if not recs:
        return {"records": 0, "avg_stages_ms": {}, "avg_total_ms": 0.0,
                "bottleneck_top1": bottleneck_top1({}), "line": "E2E 기록 없음"}
    sums = {}
    for r in recs:
        for k, v in (r.get("stages_ms") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                sums[k] = sums.get(k, 0.0) + float(v)
    n = float(len(recs))
    avg = {k: round(v / n, 1) for k, v in sums.items()}
    top = bottleneck_top1(avg)
    avg_total = round(sum(avg.values()), 1)
    return {"records": len(recs), "avg_stages_ms": avg, "avg_total_ms": avg_total,
            "bottleneck_top1": top,
            "line": "최근 %d건 평균 E2E %.2fs · %s" % (len(recs), avg_total / 1000.0, top["line"])}


# ══════════════════════ T26·T39 학습: 오류 정규화 압축 + 성공패턴 1줄 ══════════════════════
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_NORM_RULES = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:[+-]\d{2}:?\d{2}|Z)?"), "<TS>"),
    (re.compile(r"\b\d{8}_\d{6}(?:_\d+)*\b"), "<TS>"),
    (re.compile(r"\b\d{2}:\d{2}:\d{2}\b"), "<TIME>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<UUID>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<HEX>"),
    (re.compile(r"\b[0-9a-fA-F]{10,}\b"), "<HEX>"),
    (re.compile(r"(?:/(?:tmp|home|var|run|proc|mnt)/)[^\s:'\"\])]+"), "<PATH>"),
    (re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|KB|MB|GB|B|s|%)\b"), "<N>"),
    (re.compile(r"\b\d+\b"), "<N>"),
]


def norm_error_line(line: str, limit: int = 160) -> str:
    """로그 1줄 → 시각·해시·경로·숫자를 토큰으로 접어 같은 원인을 한 패턴으로 묶는다."""
    s = _ANSI_RE.sub("", str(line or "")).strip()
    if not s:
        return ""
    for pat, repl in _NORM_RULES:
        s = pat.sub(repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def compress_log(text: str, top_n: int = 5) -> dict:
    """여러 줄 로그 → 정규화 패턴 빈도 TopN 압축 요약."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    counts = {}
    for ln in lines:
        k = norm_error_line(ln)
        if not k:
            continue
        counts[k] = counts.get(k, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max(1, int(top_n))]
    top = [{"count": c, "pattern": p} for p, c in ranked]
    joined = " · ".join("%s×%d" % (p[:90], c) for p, c in ranked)
    lines_out = len(top)
    return {"lines_in": len(lines), "lines_unique": len(counts), "lines_out": lines_out,
            "top": top, "compressed": joined[:400],
            "one_line": "오류 %d종(원본 %d줄→%d줄): %s" % (len(counts), len(lines), lines_out, joined[:220] or "없음")}


def _squeeze(txt, limit: int = 600) -> str:
    """여러 줄(JSON 꼬리 등)을 한 줄로 접는다 — 줄 단위 빈도 압축이 뜻 있는 패턴이 되게."""
    s = _ANSI_RE.sub("", str(txt or "")).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s[-limit:] if len(s) > limit else s


def error_digest_from_report(report: dict, top_n: int = 3) -> dict | None:
    """work_core report 의 실패 검사(err/tail/reason)를 정규화 압축한 다이제스트."""
    v = (report or {}).get("verify") or {}
    chunks = []
    for c in (v.get("checks") or []):
        if c.get("ok"):
            continue
        tool = c.get("tool") or "?"
        txt = c.get("err") or c.get("tail") or c.get("reason") or ""
        sq = _squeeze(txt)
        chunks.append("[%s] %s" % (tool, sq or c.get("reason") or "failed"))
    reason = v.get("reason") or (report or {}).get("reason") or ""
    if reason:
        chunks.append("[reason] %s" % reason)
    if not chunks:
        return None
    return compress_log("\n".join(chunks), top_n=top_n)


def _tool_counts(checks) -> str:
    cnt = {}
    for c in (checks or []):
        t = str(c.get("tool") or "?")
        cnt[t] = cnt.get(t, 0) + 1
    return ", ".join("%s×%d" % (k, cnt[k]) for k in sorted(cnt))


def _success_lesson_line(report: dict) -> str:
    v = (report or {}).get("verify") or {}
    checks = v.get("checks") or []
    total = len(checks)
    passed = sum(1 for c in checks if c.get("ok"))
    target = ""
    for c in checks:
        if c.get("target"):
            target = os.path.basename(str(c.get("target")))
            break
    ticket = str((report or {}).get("ticket") or (report or {}).get("query") or "-").strip() or "-"
    status = str((report or {}).get("outcome") or (report or {}).get("status") or "DONE")
    line = "+ [%s] %s | %s | 성공패턴: 검증 %d/%d OK (%s)" % (
        _stamp(), ticket, status, passed, total, _tool_counts(checks) or "-")
    if target:
        line += " · target=%s" % target
    return line[:260]


def _trim_success_lines(path: Path, keep: int = SUCCESS_KEEP) -> None:
    try:
        if path.stat().st_size < 48 * 1024:
            return
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        succ = [i for i, ln in enumerate(lines) if ln.startswith(SUCCESS_PREFIX)]
        if len(succ) <= keep:
            return
        drop = set(succ[:len(succ) - keep])
        kept = [ln for i, ln in enumerate(lines) if i not in drop]
        _atomic_write_text(path, "\n".join(kept) + "\n")
    except Exception:
        pass


def append_success_lesson(report: dict, lessons_path: str | Path | None = None) -> dict:
    """검증 통과(DONE) 건 → lessons_work_core.md 에 '+' 1줄 환류(같은 날 같은 티켓 1회만)."""
    if not flag_on("WAVE3_LEARN_LESSON_V1"):
        return {"written": False, "reason": "flag_off"}
    v = (report or {}).get("verify") or {}
    if not v.get("ok"):
        return {"written": False, "reason": "not_success"}
    lp = Path(lessons_path) if lessons_path else LESSONS
    line = _success_lesson_line(report)
    ticket = str((report or {}).get("ticket") or (report or {}).get("query") or "-")
    day = _stamp()[:10]
    try:
        if lp.exists():
            tail = lp.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
            for ln in tail:
                if ln.startswith(SUCCESS_PREFIX) and ("[%s" % day) in ln and ticket in ln:
                    return {"written": False, "reason": "dedup", "line": ln[:200]}
    except Exception:
        pass
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        with lp.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        _trim_success_lines(lp)
        return {"written": True, "file": str(lp), "line": line}
    except Exception as e:  # noqa: BLE001
        return {"written": False, "reason": "write_error:%s" % str(e)[:60]}




def _strict_verified(report: dict) -> bool:
    """정본 승격 자격(strict): verify.ok is True(skipped 제외) + checks 비어있지 않고 전부 ok True
    + rc 가 있으면 정확히 int 0 (bool/str/'0' 불허)."""
    r = report if isinstance(report, dict) else {}
    v = r.get("verify") if isinstance(r.get("verify"), dict) else {}
    if v.get("ok") is not True or v.get("skipped"):
        return False
    checks = v.get("checks") or []
    if not checks:
        return False
    for c in checks:
        if not isinstance(c, dict) or c.get("ok") is not True:
            return False
        if c.get("rc") is not None and not (type(c.get("rc")) is int and c.get("rc") == 0):
            return False
    for holder in (r, v):
        if holder.get("rc") is not None and not (type(holder.get("rc")) is int and holder.get("rc") == 0):
            return False
    return True


def _record_better_way_and_impact(report: dict, lessons_path: str | Path | None = None) -> dict | None:
    """work_core close 복리 훅: 다음 회차에 더 좋은 방법 1줄 누적 + 부품 사용 로그.

    WAVE3_VERIFIED_ONLY_V1(기본 1): strict 검증 통과(_strict_verified) 건만 정본 승격
      (lessons_work_core.md BETTER_WAY 줄 · parts_usage_scores.json 성공 점수).
      미검증/실패 건은 정본에 섞지 않고 후보로 분리: lessons_work_core_candidates.md ·
      parts_usage_candidates.json · parts_usage_log.jsonl(verified=false, promoted=false).
    롤백 WAVE3_VERIFIED_ONLY_V1=0 → 기존처럼 전부 정본 승격(기존 동작과 동일).
    """
    if not flag_on("WAVE3_BETTER_WAY_V1"):
        return None
    r = report or {}
    gate_on = os.getenv("WAVE3_VERIFIED_ONLY_V1", "1").strip().lower() not in _OFF
    v = r.get("verify") or {}
    verified = _strict_verified(r) if gate_on else True
    tid = str(r.get("ticket") or r.get("query") or "unknown")[:60]
    tips = []
    # Explicit better-way hints from worker/report
    for k in ("better_way", "next_tip", "improvement"):
        val = r.get(k)
        if val and isinstance(val, str) and len(val.strip()) >= 6:
            tips.append(val.strip()[:120])
    # Auto-derived practical tips (0-won)
    elapsed_ms = r.get("elapsed_ms") or v.get("elapsed_ms")
    if isinstance(elapsed_ms, (int, float)) and elapsed_ms >= 15000:
        tips.append(f"느린 실행({elapsed_ms/1000:.1f}s) — 다음엔 대상 스코프 축소/로컬 미러·캐시 우선")
    if not v.get("ok") and r.get("status"):
        tips.append(f"상태={r.get('status')} — 완료 전 impact_check·py_compile 선검증 권장")
    tgt = str(r.get("artifact_path") or v.get("target") or "").strip()
    if tgt and any(x in tgt for x in ("queue_board.py", "zr_queue.py", "work_core.py", "core_kit.py")):
        tips.append(f"코어 파일({os.path.basename(tgt)}) 변경 — 변경 전 core_lock·영향도(dependents) 확인")

    res = {"tips_count": 0, "usage_logged": False, "verified": bool(verified),
           "promoted": bool(verified), "gate": "strict" if gate_on else "off", "candidate": False}
    if tips:
        lp = Path(lessons_path) if lessons_path else (STATE / "lessons_work_core.md")
        target_lp = lp if verified else (lp.parent / "lessons_work_core_candidates.md")
        prefix = (f"- [BETTER_WAY {tid}] " if verified else f"~ [BETTER_WAY_CANDIDATE {tid}] ")
        try:
            target_lp.parent.mkdir(parents=True, exist_ok=True)
            existing = target_lp.read_text(encoding="utf-8", errors="ignore") if target_lp.exists() else ""
            new_lines = []
            for t in dict.fromkeys(tips):
                line = prefix + t
                if line not in existing:
                    new_lines.append(line)
            if new_lines:
                with open(target_lp, "a", encoding="utf-8") as fh:
                    fh.write("\n".join(new_lines) + "\n")
                if verified:
                    res["tips_count"] = len(new_lines)
                else:
                    res["candidate_tips_count"] = len(new_lines)
                    res["candidate"] = True
                    res["candidate_file"] = str(target_lp)
        except Exception as _e:
            _warn_io("lessons_append", _e)
    # Append lightweight component usage log (0-won) — 항상 기록하되 verified/promoted 로 정본과 구분
    if tgt:
        try:
            ul = STATE / "parts_usage_log.jsonl"
            ul.parent.mkdir(parents=True, exist_ok=True)
            rec = {"ts": _now_iso(), "ticket": tid, "target": os.path.basename(tgt),
                   "ok": bool(v.get("ok")), "status": r.get("status") or "",
                   "verified": bool(verified), "promoted": bool(verified)}
            with open(ul, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            res["usage_logged"] = True
            if verified:
                # 정본 성공 점수(parts_usage_scores.json)는 strict 검증 통과 건만 올린다.
                sp = STATE / "parts_usage_scores.json"
                if sp.exists() and tgt.endswith(".py"):
                    sdata = json.loads(sp.read_text(encoding="utf-8"))
                    scores = sdata.setdefault("scores", {})
                    key = f"script:{os.path.basename(tgt)}"
                    ent = scores.setdefault(key, {"uses": 0, "tickets": [], "last": ""})
                    ent["uses"] = int(ent.get("uses") or 0) + 1
                    tks = ent.setdefault("tickets", [])
                    if tid and tid not in tks:
                        tks.append(tid)
                        if len(tks) > 10:
                            del tks[:-10]
                    ent["last"] = _now_iso()
                    stmp = sp.with_suffix(".json.tmp")
                    stmp.write_text(json.dumps(sdata, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                    os.replace(stmp, sp)
                    res["score_updated"] = key
            elif tgt.endswith(".py"):
                # 미검증/실패 건은 정본 점수와 분리된 후보 장부에만 센다.
                cp = STATE / "parts_usage_candidates.json"
                try:
                    cdata = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
                    if not isinstance(cdata, dict):
                        cdata = {}
                    cscores = cdata.setdefault("scores", {})
                    key = f"script:{os.path.basename(tgt)}"
                    ent = cscores.setdefault(key, {"unverified_uses": 0, "tickets": [], "last": ""})
                    ent["unverified_uses"] = int(ent.get("unverified_uses") or 0) + 1
                    tks = ent.setdefault("tickets", [])
                    if tid and tid not in tks:
                        tks.append(tid)
                        if len(tks) > 10:
                            del tks[:-10]
                    ent["last"] = _now_iso()
                    ctmp = cp.with_suffix(".json.tmp")
                    ctmp.write_text(json.dumps(cdata, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                    os.replace(ctmp, cp)
                    res["candidate_recorded"] = key
                except Exception:
                    pass
        except Exception as _e:
            _warn_io("parts_usage_log", _e)
    return res


def learn_from_report(report: dict, lessons_path: str | Path | None = None,
                      digest_path: str | Path | None = None) -> dict | None:
    """work_core close 훅: 성공 → 성공패턴 1줄 환류, 실패 → 오류 정규화 압축 다이제스트."""
    if not flag_on("WAVE3_LEARN_LESSON_V1"):
        return None
    v = (report or {}).get("verify") or {}
    out = {"ok": True}
    if v.get("ok"):
        out["success_lesson"] = append_success_lesson(report, lessons_path=lessons_path)
        out["better_way"] = _record_better_way_and_impact(report, lessons_path=lessons_path)
        return out
    dig = error_digest_from_report(report)
    if dig:
        dp = Path(digest_path) if digest_path else DIGEST_OUT
        try:
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_text(json.dumps({"ts": _now_iso(),
                                      "ticket": (report or {}).get("ticket") or (report or {}).get("query"),
                                      "lines_in": dig["lines_in"], "lines_unique": dig["lines_unique"],
                                      "top": dig["top"], "one_line": dig["one_line"]},
                                     ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        out["error_digest"] = {"lines_in": dig["lines_in"], "lines_unique": dig["lines_unique"],
                               "one_line": dig["one_line"]}
    out["better_way"] = _record_better_way_and_impact(report, lessons_path=lessons_path)
    return out


# ══════════════════════ T33 데이터: 동일 시각 스냅샷 일관성 체크 ══════════════════════
def _load_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def _parse_iso(s):
    try:
        return datetime.datetime.fromisoformat(str(s))
    except Exception:
        return None


def snapshot_consistency(full_path=None, slim_path=None, board_path=None, receipt_path=None,
                         queue_root=None, max_age_s: float = 300.0, now=None,
                         out_path=None) -> dict:
    """같은 시각 스냅샷 일관성: 시각 일치(full·slim·board·receipt·mtime) + 카운트 항등식 + 신선도."""
    full_p = Path(full_path) if full_path else SNAP_FULL
    slim_p = Path(slim_path) if slim_path else SNAP_SLIM
    board_p = Path(board_path) if board_path else SNAP_BOARD
    receipt_p = Path(receipt_path) if receipt_path else SNAP_RECEIPT
    qroot = Path(queue_root) if queue_root else QUEUE
    nowdt = now or datetime.datetime.now().astimezone()
    mism = []
    full = _load_json(full_p)
    if not isinstance(full, dict):
        out = {"ok": False, "reason": "snapshot_missing", "mismatches": ["snapshot_missing"],
               "line": "스냅샷 일관성 실패: snapshot_missing", "checked_at": nowdt.isoformat(timespec="seconds")}
        return out
    gen = full.get("generated_at")
    gdt = _parse_iso(gen)
    age_s = None
    if gdt is None:
        mism.append("generated_at_missing")
    else:
        if gdt.tzinfo is None:
            gdt = gdt.replace(tzinfo=nowdt.tzinfo)
        age_s = round((nowdt - gdt).total_seconds(), 1)
        if age_s > max_age_s:
            mism.append("stale:%ss>%ss" % (age_s, max_age_s))
    # 1) 같은 시각 — 슬림·상황판·영수증 머리가 full.generated_at 과 같은가
    slim = _load_json(slim_p)
    if isinstance(slim, dict) and slim.get("generated_at") != gen:
        mism.append("slim_generated_at:%s" % slim.get("generated_at"))
    for p, label in ((board_p, "board"), (receipt_p, "receipt")):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:400]
            if gen and gen not in head:
                mism.append("%s_generated_at_mismatch" % label)
        except Exception:
            mism.append("%s_missing" % label)
    # 2) 파일 mtime 도 같은 시각(±120s)
    for p, label in ((full_p, "full"), (slim_p, "slim")):
        try:
            mt = datetime.datetime.fromtimestamp(p.stat().st_mtime).astimezone()
            if gdt is not None and abs((mt - gdt).total_seconds()) > 120:
                mism.append("%s_mtime_diff:%ss" % (label, round(abs((mt - gdt).total_seconds()), 1)))
        except OSError:
            if label == "full":
                mism.append("full_stat_failed")
    # 3) 카운트 항등식 — 진행중 == in_progress_count == len(in_progress), 폴더 md 수 == queue_counts
    qc = ((full.get("queue_counts") or {}).get("data") or {})
    if flag_on("CONSISTENCY_QC_GUARD_V1"):  # 261228: queue_counts 조회 실패·4필드 누락 시 'ok=True/총 0건' 오탐 차단 (=0 롤백)
        _qcr = full.get("queue_counts") if isinstance(full.get("queue_counts"), dict) else {}
        if _qcr.get("ok") is not True or not isinstance(_qcr.get("data"), dict) or any((not isinstance(qc.get(_k), int) or isinstance(qc.get(_k), bool)) for _k in ("대기", "진행중", "보류", "완료")):
            mism.append("queue_counts_unavailable")
    inprog = full.get("in_progress") or []
    if isinstance(qc.get("진행중"), int) and qc.get("진행중") != full.get("in_progress_count"):
        mism.append("진행중:%s!=in_progress_count:%s" % (qc.get("진행중"), full.get("in_progress_count")))
    if full.get("in_progress_count") != len(inprog):
        mism.append("in_progress_count:%s!=len:%s" % (full.get("in_progress_count"), len(inprog)))
    # 261229 STRUCT5YR-1 CONSISTENCY_QC_CANON_V1(기본 1 · =0 롤백): 비교 기준도 정본 counts 로 —
    #   상황판 queue_counts 가 canonical_queue_view 로 바뀐 뒤 raw os.walk 와 비교하면 거짓 불일치(완료 3928≠3919)가 난다.
    #   같은 규칙(사본 1장·아카이브 제외)으로 센 값과 비교한다. 지정 queue_root(셀프테스트 임시 폴더)는 같은 규칙을 그 뿌리에 적용.
    folder_counts = {}
    _cc = None
    if flag_on("CONSISTENCY_QC_CANON_V1"):
        try:
            _zr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
            if _zr not in sys.path:
                sys.path.insert(0, _zr)
            import queue_ssot_view as _qsv
            if qroot.resolve() == Path(getattr(_qsv, "ROOT", "")).resolve():
                _cv = _qsv.canonical_queue_view(with_valid_done=False)   # counts 만 — 빠르게
                _c = (_cv or {}).get("counts") if isinstance(_cv, dict) and not (_cv or {}).get("error") and not (_cv or {}).get("missing") else None
            else:
                _c = _qsv.read_counts(root=qroot)
                if not isinstance(_c, dict) or _c.get("error") or _c.get("missing"):
                    _c = None
            if isinstance(_c, dict):
                _cc = {k: _c.get(k) for k in ("대기", "진행중", "보류", "완료")}
                if any((not isinstance(v, int) or isinstance(v, bool)) for v in _cc.values()):
                    _cc = None
        except Exception:
            _cc = None
    for folder in ("대기", "진행중", "보류", "완료"):
        if _cc is not None:
            n = _cc[folder]
        else:
            d = qroot / folder
            n = 0
            if d.is_dir():
                for _r, _ds, fs in os.walk(d):
                    n += sum(1 for f in fs if f.endswith(".md"))
        folder_counts[folder] = n
        if isinstance(qc.get(folder), int) and qc.get(folder) != n:
            mism.append("%s:snap%s!=folder%s" % (folder, qc.get(folder), n))
    total = sum(v for v in qc.values() if isinstance(v, int))
    if isinstance(qc.get("진행중"), int) and isinstance(full.get("in_progress_count"), int) \
            and qc.get("진행중") != full.get("in_progress_count"):
        pass  # 위에서 이미 기록
    ok = not mism
    out = {"ok": ok, "generated_at": gen, "age_s": age_s, "mismatches": mism,
           "folder_counts": folder_counts, "queue_counts": qc, "total": total,
           "max_age_s": max_age_s, "checked_at": nowdt.isoformat(timespec="seconds"),
           "line": ("스냅샷 일관성 OK (age %ss · 총 %s건)" % (age_s, total)) if ok
           else ("스냅샷 불일치 %d건: %s" % (len(mism), "; ".join(mism)[:200]))}
    op = Path(out_path) if out_path else CONSISTENCY_OUT
    try:
        op.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(op, json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass
    return out


# ══════════════════════ T44 협업/앱: 실행 결과 + 완료기준 묶음 검증 요약 ══════════════════════
def bundle_summary(report: dict) -> dict | None:
    """work_core report(또는 영수증 json) → 실행·완료기준·검증·산출물 1줄 묶음 요약."""
    if not flag_on("WAVE3_BUNDLE_SUMMARY_V1"):
        return None
    r = report or {}
    v = r.get("verify") or {}
    checks = v.get("checks") or []
    total = len(checks)
    passed = sum(1 for c in checks if c.get("ok"))
    failed = sorted({str(c.get("tool") or "?") for c in checks if not c.get("ok")})
    prep = r.get("prep") or {}
    dc = prep.get("done_criteria") or {}
    if dc:
        if dc.get("already_resolved"):
            crit = "이미충족"
        elif dc.get("all_passed"):
            crit = "통과"
        elif dc.get("checkable"):
            crit = "미충족"
        elif dc.get("ticket_text_found"):
            crit = "기준없음"
        else:
            crit = "티켓없음"
    else:
        crit = "없음"
    ex = r.get("exec") or {}
    if ex.get("skipped"):
        exline = "건너뜀(%s)" % (ex.get("reason") or "skip")
    elif ex:
        exline = "%s/%s" % (ex.get("mode") or "-", ex.get("worker") or "-")
    else:
        exline = "없음"
    gate = next((c for c in checks if c.get("tool") == "done_check_gate"), None)
    gate_s = "통과" if gate and gate.get("ok") else ("불통과" if gate else "미지정")
    art = (gate or {}).get("artifact_path") or ""
    art_s = ""
    if art:
        try:
            art_s = " · 산출물 %s(%sB)" % (os.path.basename(art), os.path.getsize(art))
        except OSError:
            art_s = " · 산출물 %s(없음)" % os.path.basename(art)
    # 270102 오푸스 감사: 완료 기준 충족(통과/이미충족)까지 확인
    ok = bool(v.get("ok")) and not failed and gate_s != "불통과" and crit in ("통과", "이미충족")
    verdict = "PASS" if ok else ("BLOCKED" if (checks or v.get("reason")) else "EMPTY")
    ticket = str(r.get("ticket") or r.get("query") or "-")
    line = "[묶음검증] %s | %s | 검증 %d/%d%s | 완료기준 %s · rc게이트 %s | 실행 %s | 상태 %s / %s%s" % (
        ticket, verdict, passed, total,
        (" 실패:" + ",".join(failed)) if failed else "",
        crit, gate_s, exline, r.get("status") or "-", r.get("outcome") or "-", art_s)
    return {"verdict": verdict, "ticket": ticket, "checks_total": total, "checks_passed": passed,
            "failed_tools": failed, "done_criteria": crit, "done_check_gate": gate_s,
            "artifact": art, "exec": exline, "status": r.get("status"), "outcome": r.get("outcome"),
            "line": line[:420]}


# ══════════════════════ 261228 CONTRACT6: ④ 실패 출구 + ⑥ 실제 성과 영수증 ══════════════════════
#   새 DB·데몬 0. 기존 work_core 영수증·e2e jsonl·parts_usage_log 만 읽어서 한 작업 단위로 붙인다.
#   롤백(1초): CONTRACT6_WIRE_V1=0 전체 · CONTRACT6_FAILURE_EXIT_V1=0 · CONTRACT6_PERF_RECEIPT_V1=0.
_NEXT_ACTION_BY_TOOL = {
    "done_check_gate": "완료 주장 rc=0 + 비어 있지 않은 산출물 경로(--artifact)를 확인한 뒤 같은 티켓으로 verify 재실행",
    "recipe_result_check": "레시피 산출물(출력 또는 --artifact)이 비어 있지 않은지 확인 후 재실행",
    "artifact_check": "--artifact 경로의 파일이 실제로 존재하고 크기>0 인지 확인 후 재실행",
    "ui_dynamic_gate": "ui_dynamic_gate 위반(issues)을 고친 뒤 해당 UI 파일을 다시 verify",
    "ui_unmapped_fallback": "UI 파일 문법 오류(js/css/html)를 고친 뒤 다시 verify",
    "py_compile": "문법 오류(err)를 고친 뒤 다시 verify",
    "dir_py_compile": "디렉터리 안 문법 오류 파일(bad)부터 고친 뒤 다시 verify",
    "gitleaks": "노출된 비밀값 패턴을 제거·마스킹한 뒤 다시 verify",
    "db_quick_check": "DB 무결성 오류를 고친 뒤 다시 verify",
    "db_bug_scan": "DB 버그 스캔 실패 항목을 확인·수리 후 다시 verify",
    "refs_check": "UI 티켓의 REFS 근거(>=1)를 보강한 뒤 다시 verify",
    "mid_flow_touched_check": "최근 수정 파일 중 미검증 파일을 대상에 포함해 다시 verify",
}
_NEXT_ACTION_BY_REASON = {
    "missing_verify_target": "--target <검증 대상 파일> 또는 --touched 를 지정해 다시 verify",
    "missing_arg_hint": "--target/--artifact 누락을 채워 다시 verify",
    "skip_verify_blocked_in_enforce": "ENFORCE 에서는 --skip-verify 금지 — --target 을 지정해 실제 검증",
    "secret_input_detected": "입력에서 비밀값 패턴을 제거한 뒤 다시 호출",
    "no_applicable_checker": "대상 확장자에 맞는 검사가 없음 — 검증 가능한 파일 경로(.py/.html/.db 등) 지정",
    "design_only_worker_misassigned": "설계 전용 일꾼 대신 실행 일꾼을 배정해 다시 호출",
    "core_lock_conflict": "core_lock 보유자가 끝난 뒤 다시 호출",
}
_DEFAULT_NEXT_ACTION = "실패 검사 내역(checks)의 tail/err 를 확인해 원인을 고친 뒤 같은 티켓으로 다시 verify"


def _c6_verify_failed(verify: dict):
    checks = (verify or {}).get("checks") or []
    return [c for c in checks if isinstance(c, dict) and c.get("ok") is False]


def _c6_first_line(text, limit: int = 160) -> str:
    try:
        s = norm_error_line(str(text or ""), limit=limit)
    except Exception:
        s = str(text or "")
    s = " ".join(s.split())
    return s[:limit]


def failure_exit(report: dict) -> dict | None:
    """④ 실패 출구 — 실패 원인 · 다음 조치 · 재개 조건을 1개 구조체로 만들어 영수증에 자동 전달.
    성공(CANDIDATE_DONE)·HOLD(재개 무결성 대기)에는 붙이지 않는다. 실패가 아니면 None."""
    if not contract6_on("CONTRACT6_FAILURE_EXIT_V1"):
        return None
    r = report or {}
    v = r.get("verify") or {}
    outcome = str(r.get("outcome") or "").strip()
    status = str(r.get("status") or "").strip()
    if v.get("ok") is True or outcome == "CANDIDATE_DONE" or outcome == "HOLD" or r.get("hold"):
        return None
    is_fail = (outcome in ("FAIL", "NEED_AI", "BLOCKED_VERIFY")
               or status in ("BLOCKED_VERIFY", "BLOCKED_SECRET_INPUT")
               or bool(v and not v.get("ok") and not v.get("skipped")))
    if not is_fail:
        return None
    ticket = str(r.get("ticket") or r.get("query") or "-").strip() or "-"
    failed = _c6_verify_failed(v)
    failed_tools = sorted({str(c.get("tool") or "?") for c in failed})
    reason = str(v.get("reason") or r.get("reason") or "").strip()
    if not reason:
        reason = ("checks_failed:" + ",".join(failed_tools)) if failed_tools else "unknown"
    detail = ""
    if failed:
        first = failed[0]
        for k in ("err", "detail", "result", "tail"):
            val = first.get(k)
            if isinstance(val, str) and val.strip():
                lines = [ln for ln in val.strip().splitlines() if ln.strip()]
                detail = _c6_first_line(lines[-1] if lines else val)
                break
    first_tool = str(failed[0].get("tool") or "") if failed else ""
    next_action = (_NEXT_ACTION_BY_TOOL.get(first_tool) or _NEXT_ACTION_BY_REASON.get(reason)
                   or _NEXT_ACTION_BY_REASON.get(reason.split(":", 1)[0]) or _DEFAULT_NEXT_ACTION)
    input_rev = str(r.get("input_rev") or "").strip()
    resume_condition = ("같은 ticket=%s 로 재호출: 입력 그대로면 RESUME_OK(커밋된 prep/exec 생략 · verify부터 재개), "
                        "대상 파일을 고쳐 input_rev 가 바뀌면 FRESH(처음부터 재검증)" % ticket)
    cause = {"failed_tools": failed_tools, "reason": reason, "detail": detail,
             "mode": v.get("mode") or r.get("mode") or ""}
    # 261228 PROJ3-ZERO-DIAG-FAILURE-V1: 실패출구에 0원 진단 매처(zero_token_diag_matcher) 원인·처방 부착(관찰 전용·판정 불변). 롤백: ZERO_DIAG_FAILURE_V1=0
    try:
        if os.getenv("ZERO_DIAG_FAILURE_V1", "1").strip().lower() not in _OFF:
            import sys as _zdm_sys
            _zdm_dir = os.path.dirname(os.path.abspath(__file__))
            if _zdm_dir not in _zdm_sys.path:
                _zdm_sys.path.insert(0, _zdm_dir)
            import zero_token_diag_matcher as _zdm_mod
            _zdm_r = _zdm_mod.diagnose((reason or "") + " " + (detail or "")) or {}
            if _zdm_r.get("matched"):
                cause["zero_diag"] = {k: _zdm_r.get(k) for k in ("cause", "fix_hint", "rollback_env", "confidence", "source")}
    except Exception:
        pass
    line = "실패출구 | 원인=%s%s | 다음조치=%s | 재개조건=%s" % (
        reason, ("(" + ",".join(failed_tools) + ")") if failed_tools else "", next_action, resume_condition)
    return {"ticket": ticket, "outcome": outcome or "FAIL", "status": status or "BLOCKED_VERIFY",
            "cause": cause, "next_action": next_action, "resume_condition": resume_condition,
            "input_rev": input_rev or None,
            "input_short": (input_rev.split(":", 1)[-1][:12] if input_rev else None),
            "delivered": ["receipt", "next_intake.prior_failure_exit"],
            "line": line[:600]}


def _c6_token_call_evidence(report: dict):
    """영수증에서 검증된 모델 호출 수·수집 완전성 근거를 읽는다(없으면 None).

    261230 TOKEN_STATE_CONTRACT_V1: ticket_token_attribution 은 complete=True·expected_calls(int) 일 때만
    MEASURED 를 돌려준다. 영수증에 work_core 소비 meter(coverage_complete=True·model_calls int) ·
    v11_consumption(allow_close·new_model_calls) · token_call_evidence{expected_calls,complete} 근거가
    있을 때만 넘긴다. 없으면 종전처럼 티켓만 넘겨 UNKNOWN 유지(0 치환 금지). 롤백: TOKEN_STATE_CONTRACT_V1=0.
    """
    r = report if isinstance(report, dict) else {}
    cons = r.get("consumption") if isinstance(r.get("consumption"), dict) else {}
    meter = cons.get("meter") if isinstance(cons.get("meter"), dict) else {}
    # 261230 P0-2 TOKEN_EVIDENCE_CONFLICT_V1: 근거 후보를 모두 모아 서로 다른 호출 수를 말하면
    #   어느 것도 믿지 않는다(EXACT 승격 금지 → UNKNOWN 유지). 롤백(1초): =0 → 첫 출처만 쓰는 종전 동작.
    _conf_on = os.getenv("TOKEN_EVIDENCE_CONFLICT_V1", "1").strip().lower() not in _OFF
    cand = []
    mc = meter.get("model_calls")
    if meter.get("coverage_complete") is True and type(mc) is int and mc >= 0:
        cand.append({"expected_calls": mc, "complete": True, "source": "consumption.meter"})
    v11 = r.get("v11_consumption")
    if isinstance(v11, dict) and v11.get("allow_close") is True:
        nm = v11.get("new_model_calls")
        if type(nm) is int and nm >= 0 and str(v11.get("class") or "").upper() in (
                "EXECUTED_NO_MODEL", "REUSED_NO_NEW_MODEL", "EXECUTED_MODEL_CALLS", "REUSED_MODEL_CALLS"):
            cand.append({"expected_calls": nm, "complete": True, "source": "v11_consumption"})
    ev = r.get("token_call_evidence")
    if isinstance(ev, dict):
        exp = ev.get("expected_calls")
        if ev.get("complete") is True and type(exp) is int and exp >= 0:
            cand.append({"expected_calls": exp, "complete": True, "source": "token_call_evidence"})
    # 261230-178: 생산자(워커/러너)가 남긴 호출 근거 sidecar(state/token_call_evidence/<ticket>.json).
    #   실제로 만든 모델 호출 수·완전성이 확인될 때만(expected_calls>0·complete=True) 쓴다.
    #   롤백(1초): TOKEN_PRODUCER_EVIDENCE_V1=0 → 이 조회를 하지 않는다(기존 동작 그대로).
    if os.getenv("TOKEN_PRODUCER_EVIDENCE_V1", "1").strip().lower() not in _OFF:
        try:
            _ptk = str(r.get("ticket") or r.get("query") or "").strip()
            if _ptk and _ptk != "-":
                import skill_usage_recorder as _sur_prod
                _pe = _sur_prod.load_token_call_evidence(_ptk)
                if isinstance(_pe, dict):
                    cand.append({"expected_calls": int(_pe["expected_calls"]), "complete": True,
                                 "source": "producer:" + str(_pe.get("source") or "worker")})
        except Exception:
            pass
    if _conf_on:
        if len({c["expected_calls"] for c in cand}) > 1:
            return None
        if meter and meter.get("coverage_complete") is False and cand:
            return None
    return cand[0] if cand else None


def _c6_extract_tokens(report: dict):
    """영수증 안에 기록된 토큰 수(있으면). 없으면 가짜 0 대신 None(미기록)으로 남긴다.

    261228 P10: 영수증에 토큰 수가 없으면 티켓 ID 귀속(llm-usage.jsonl row['ticket'])으로 보강한다.
    측정 근거가 불완전하면 state=UNKNOWN · used=None (0 아님). 롤백: C2_TOKENS_ATTRIB_V1=0.
    """
    found = None
    keys = {"tokens_used", "token_count", "total_tokens", "llm_tokens", "usage_tokens", "tokens"}

    def walk(o, depth=0):
        nonlocal found
        if found is not None or depth > 4:
            return
        if isinstance(o, dict):
            for k, val in o.items():
                if str(k).lower() in keys and isinstance(val, (int, float)) and not isinstance(val, bool):
                    found = int(val)
                    return
                walk(val, depth + 1)
        elif isinstance(o, list):
            for it in o[:20]:
                walk(it, depth + 1)

    walk(report or {})
    ticket = str((report or {}).get("ticket") or (report or {}).get("query") or "").strip()
    out = {"used": found, "source": "report" if found is not None else "unrecorded"}
    if ticket and ticket != "-":
        out["ticket"] = ticket
        out["ticket_id"] = ticket
    if found is None and ticket and ticket != "-" and os.getenv("C2_TOKENS_ATTRIB_V1", "1").strip().lower() not in _OFF:
        try:
            import skill_usage_recorder as _sur_tok
            _ev = None
            if os.getenv("TOKEN_STATE_CONTRACT_V1", "1").strip().lower() not in _OFF:
                _ev = _c6_token_call_evidence(report)
            if _ev:
                att = _sur_tok.ticket_token_attribution(ticket, expected_calls=_ev["expected_calls"], complete=True)
            else:
                att = _sur_tok.ticket_token_attribution(ticket)
            if _ev and isinstance(att, dict):
                att["call_evidence"] = _ev
                # 261230-178: 생산자 근거를 영수증 자체에도 남긴다(token_call_evidence).
                #   MEASURED(기대=실측 호출수·완전성 확인)일 때만 consumption.meter 도 찍는다(coverage_complete·model_calls).
                #   0 위장 금지: expected_calls>0 만 sidecar 에서 온다.
                if str(_ev.get("source") or "").startswith("producer:") and isinstance(report, dict):
                    try:
                        _exp = int(_ev.get("expected_calls"))
                        report.setdefault("token_call_evidence", {
                            "expected_calls": _exp, "complete": True, "source": _ev.get("source")})
                        if str(att.get("state") or "").upper() == "MEASURED":
                            _cons = report.get("consumption") if isinstance(report.get("consumption"), dict) else {}
                            if not isinstance(_cons.get("meter"), dict):
                                _cons["meter"] = {"coverage_complete": True, "model_calls": _exp,
                                                  "source": _ev.get("source")}
                                report["consumption"] = _cons
                    except Exception:
                        pass
            out["attribution"] = att
            out["state"] = att.get("state") or "UNKNOWN"
            if out["state"] == "MEASURED" and isinstance(att.get("tokens"), int):
                out["used"] = att["tokens"]
                out["source"] = "usage_ticket_attribution"
        except Exception:
            pass
    if "state" not in out:
        out["state"] = "MEASURED" if found is not None else "UNKNOWN"
    return out


def _c6_ticket_parts(ticket: str) -> dict:
    """parts_usage_log.jsonl 최근 300줄에서 이 티켓의 부품 실사용(검증·승격) 건수."""
    out = {"records": 0, "verified": 0, "promoted": 0}
    if not ticket:
        return out
    p = Path(STATE) / "parts_usage_log.jsonl"
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
    except Exception:
        return out
    for ln in lines:
        try:
            d = json.loads(ln)
        except Exception:
            continue
        if isinstance(d, dict) and str(d.get("ticket") or "").strip() == ticket:
            out["records"] += 1
            if d.get("verified"):
                out["verified"] += 1
            if d.get("promoted"):
                out["promoted"] += 1
    return out


def _c6_prev_failed_checks(ticket: str, exclude_receipt: str = ""):
    """이 티켓의 직전 영수증이 남긴 실패 검사 수(오류 감소 비교용). 없으면 None."""
    if not ticket:
        return None
    base = Path(STATE) / "work_core_runs"
    try:
        names = sorted((n for n in os.listdir(base) if n.startswith("run_") and n.endswith(".json")), reverse=True)[:60]
    except Exception:
        return None
    ex = os.path.realpath(exclude_receipt) if exclude_receipt else ""
    for n in names:
        p = base / n
        try:
            if ex and os.path.realpath(str(p)) == ex:
                continue
            d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        if isinstance(d, dict) and str(d.get("ticket") or "").strip() == ticket:
            return len(_c6_verify_failed(d.get("verify") or {}))
    return None


def perf_receipt(report: dict, cpu_start: dict | None = None, exclude_receipt: str = "", total_ms=None) -> dict | None:
    """⑥ 실제 성과 영수증 — 시간·CPU·토큰·실사용·오류 감소를 한 작업 단위 구조체로.
    측정 못 한 값은 지어내지 않고 None/미기록으로 남긴다."""
    if not contract6_on("CONTRACT6_PERF_RECEIPT_V1"):
        return None
    r = report or {}
    ticket = str(r.get("ticket") or r.get("query") or "-").strip() or "-"
    v = r.get("verify") or {}
    checks = v.get("checks") or []
    failed_now = len(_c6_verify_failed(v))
    total_checks = len(checks)
    prev_failed = _c6_prev_failed_checks(ticket, exclude_receipt)
    cpu_ms = child_cpu_ms = rss_peak_kb = None
    if cpu_start:
        now = _cpu_snapshot()
        if now and cpu_start.get("self_s") is not None:
            cpu_ms = round(max(0.0, now["self_s"] - cpu_start["self_s"]) * 1000.0, 1)
            child_cpu_ms = round(max(0.0, now["child_s"] - cpu_start["child_s"]) * 1000.0, 1)
            rss_peak_kb = now.get("rss_peak_kb")
    tokens = _c6_extract_tokens(r)
    prep = r.get("prep") or {}
    ex = r.get("exec") or {}
    if ex.get("skipped"):
        use_mode = "skipped:" + str(ex.get("reason") or "skip")
    elif ex:
        use_mode = "slot_opened:" + str(ex.get("worker") or "-")
    elif r.get("intake"):
        use_mode = "no_exec"
    else:
        use_mode = "verify_only"
    slot_saved = bool(r.get("slot_saved") or (prep.get("recipe_prepass") or {}).get("slot_saved")
                      or (prep.get("done_criteria") or {}).get("slot_saved"))
    zero_token = bool((r.get("intake") or {}).get("zero_token"))
    parts = _c6_ticket_parts(ticket)
    art = str(r.get("artifact_path") or "").strip()
    art_bytes = None
    if art:
        try:
            art_bytes = os.path.getsize(os.path.expanduser(art))
        except OSError:
            art_bytes = None
    imm = v.get("immunity_recheck") or {}
    imm_resolved = len(imm.get("resolved") or []) if isinstance(imm.get("resolved"), list) else 0
    reduced = (prev_failed - failed_now) if isinstance(prev_failed, int) else None
    perf = {
        "ticket": ticket,
        "time_ms": total_ms,
        "cpu_ms": cpu_ms, "child_cpu_ms": child_cpu_ms, "rss_peak_kb": rss_peak_kb,
        "tokens": tokens,
        "actual_use": {"mode": use_mode, "slot_saved": slot_saved, "zero_token": zero_token,
                       "parts_records": parts["records"], "parts_verified": parts["verified"],
                       "parts_promoted": parts["promoted"], "artifact_bytes": art_bytes},
        "errors": {"checks_total": total_checks, "checks_failed": failed_now,
                   "prev_checks_failed": prev_failed, "reduced_by": reduced,
                   "immunity_resolved": imm_resolved},
        "measured": {"time": total_ms is not None, "cpu": cpu_ms is not None,
                     "tokens": tokens["used"] is not None, "actual_use": True, "errors": True},
    }
    # 261228 WASTE-GUARD ①: perf 요약에도 같은 파일/작업 반복 읽기 징후를 자동 기록(영수증은 e2e_record 쪽 1회).
    if waste_guard_on():
        try:
            rr0 = detect_repeat_reads(r, ticket=ticket, record=False)
            if rr0.get("warn") or rr0.get("counts_top"):
                perf["waste_guard"] = {"warn": bool(rr0.get("warn")),
                                       "counts_top": rr0.get("counts_top") or [],
                                       "line": rr0.get("line") or ""}
        except Exception:
            pass
    tok_s = (str(tokens["used"]) if tokens["used"] is not None else "미기록")
    cpu_s = ("CPU %.2fs%s" % (cpu_ms / 1000.0, ("+자식 %.2fs" % (child_cpu_ms / 1000.0)) if child_cpu_ms else "")
             if cpu_ms is not None else "CPU 미측정")
    err_s = ("오류 %d/%d%s" % (failed_now, total_checks,
                               (" (직전 %d→%d)" % (prev_failed, failed_now)) if isinstance(prev_failed, int) else ""))
    use_s = "%s%s%s" % (use_mode, " · 슬롯절약" if slot_saved else "",
                         (" · 부품 %d" % parts["records"]) if parts["records"] else "")
    t_s = ("%.2fs · " % (total_ms / 1000.0)) if isinstance(total_ms, (int, float)) else ""
    perf["line"] = ("성과 | %s%s · 토큰 %s · 실사용 %s · %s" % (t_s, cpu_s, tok_s, use_s, err_s))[:420]
    return perf


def selftest_contract6() -> dict:
    """④ 실패 출구·⑥ 성과 영수증 격리 시험 — 임시 STATE 로 실제 영수증 모양을 넣어 확인."""
    global STATE
    tmp = Path(tempfile.mkdtemp(prefix="contract6_selftest_", dir=str((HERMES / "tmp")) if (HERMES / "tmp").is_dir() else None))
    orig_state = STATE
    checks = {}
    try:
        STATE = tmp / "state"
        (STATE / "work_core_runs").mkdir(parents=True, exist_ok=True)
        # 1) 실패 출구 — ui_dynamic_gate 실패 영수증
        rep_fail = {"ticket": "C6-FAIL-1", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
                    "input_rev": "sha256:abcdef0123456789",
                    "verify": {"ok": False, "mode": "ENFORCE", "checks": [
                        {"tool": "done_check_gate", "ok": True, "rc": 0},
                        {"tool": "ui_dynamic_gate", "ok": False, "hard_block": True,
                         "tail": "{\"violations\": 1, \"issues\": [\"overflow\"]}"}]}}
        fe = failure_exit(rep_fail)
        checks["failure_exit"] = {"ok": bool(fe and fe["cause"]["failed_tools"] == ["ui_dynamic_gate"]
                                             and "ui_dynamic_gate" in fe["next_action"]
                                             and "RESUME_OK" in fe["resume_condition"]
                                             and fe["ticket"] == "C6-FAIL-1" and "실패출구" in fe["line"]),
                                 "line": (fe or {}).get("line", "")}
        # 2) 성공·HOLD 영수증에는 실패 출구 없음
        rep_ok = dict(rep_fail, status="READY_TO_CLOSE", outcome="CANDIDATE_DONE",
                      verify={"ok": True, "checks": [{"tool": "py_compile", "ok": True}]})
        rep_hold = dict(rep_fail, outcome="HOLD", hold=True)
        checks["no_failure_exit_on_success_hold"] = {"ok": failure_exit(rep_ok) is None and failure_exit(rep_hold) is None}
        # 3) 성과 영수증 — 시간·CPU·토큰·실사용·오류 감소(직전 영수증 2건 실패 → 지금 0건)
        (STATE / "work_core_runs" / "run_20261228_000001_000_1.json").write_text(json.dumps(
            {"ticket": "C6-PERF-1", "outcome": "FAIL", "verify": {"ok": False, "checks": [
                {"tool": "gitleaks", "ok": False}, {"tool": "py_compile", "ok": False}]}}, ensure_ascii=False), encoding="utf-8")
        (STATE / "parts_usage_log.jsonl").write_text(json.dumps(
            {"ts": "2026-12-28T01:00:00+09:00", "ticket": "C6-PERF-1", "target": "x.py", "ok": True,
             "status": "READY_TO_CLOSE", "verified": True, "promoted": True}, ensure_ascii=False) + "\n", encoding="utf-8")
        c0 = _cpu_snapshot()
        time.sleep(0.01)
        rep_perf = {"ticket": "C6-PERF-1", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                    "intake": {"zero_token": True}, "exec": {"skipped": True, "reason": "zero_token_recipe_done"},
                    "slot_saved": True, "artifact_path": "",
                    "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True}]}}
        pf = perf_receipt(rep_perf, cpu_start=c0, exclude_receipt="", total_ms=1234.5)
        checks["perf_receipt"] = {"ok": bool(pf and pf["tokens"]["used"] is None and pf["tokens"]["source"] == "unrecorded"
                                           and pf["actual_use"]["slot_saved"] is True and pf["actual_use"]["zero_token"] is True
                                           and pf["actual_use"]["parts_promoted"] == 1
                                           and pf["errors"]["prev_checks_failed"] == 2 and pf["errors"]["checks_failed"] == 0
                                           and pf["errors"]["reduced_by"] == 2 and pf["cpu_ms"] is not None
                                           and pf["time_ms"] == 1234.5 and "성과 |" in pf["line"]),
                                 "line": (pf or {}).get("line", ""),
                                 "errors": (pf or {}).get("errors")}
        # 4) 토큰이 영수증에 있으면 그대로 집계
        pf2 = perf_receipt(dict(rep_perf, tokens_used=1234), cpu_start=None)
        checks["perf_tokens_reported"] = {"ok": bool(pf2 and pf2["tokens"]["used"] == 1234 and pf2["tokens"]["source"] == "report")}
        # 5) 롤백 스위치: CONTRACT6_WIRE_V1=0 → 둘 다 None
        old = os.environ.get("CONTRACT6_WIRE_V1")
        os.environ["CONTRACT6_WIRE_V1"] = "0"
        try:
            checks["rollback"] = {"ok": failure_exit(rep_fail) is None and perf_receipt(rep_perf) is None}
        finally:
            if old is None:
                os.environ.pop("CONTRACT6_WIRE_V1", None)
            else:
                os.environ["CONTRACT6_WIRE_V1"] = old
        return {"ok": all(c["ok"] for c in checks.values()), "tmp": str(tmp), "checks": checks}
    finally:
        STATE = orig_state


def selftest_waste_guard() -> dict:
    """261228 중간 낭비 막기 3종 격리 시험 — ① 반복 읽기 ② 잠금 대기 상한 ③ 검사 시간·CPU 상한 + 롤백."""
    global STATE
    tmp = Path(tempfile.mkdtemp(prefix="waste_guard_selftest_", dir=str((HERMES / "tmp")) if (HERMES / "tmp").is_dir() else None))
    orig_state = STATE
    saved_env = {k: os.environ.get(k) for k in (WASTE_GUARD_FLAG, "VERIFY_BUDGET_SEC", "VERIFY_CPU_BUDGET_SEC")}
    checks = {}
    try:
        for k in saved_env:
            os.environ.pop(k, None)
        STATE = tmp / "state"
        STATE.mkdir(parents=True, exist_ok=True)
        logp = _wg_log_path()

        # 1) repeat_read_warn 카운터 헬퍼 — 10회까지 조용, 11회째 경고+영수증
        cnt = {}
        r10 = {}
        for _ in range(10):
            r10 = repeat_read_warn(cnt, "/x/same.py", ticket="WG-1")
        r11 = repeat_read_warn(cnt, "/x/same.py", ticket="WG-1")
        checks["repeat_counter"] = {"ok": bool(r10.get("warn") is False and r10.get("count") == 10
                                              and r11.get("warn") is True and r11.get("count") == 11
                                              and r11.get("code") == "WASTE_REPEAT_READ"
                                              and "반복 읽기 경고" in r11.get("line", "")),
                                    "count10": r10.get("count"), "count11": r11.get("count"),
                                    "line": r11.get("line", "")}

        # 2) StageTimer — 같은 단계 11회 mark → 반복 재호출 경고 누적
        st_rep = StageTimer()
        for _ in range(11):
            st_rep.mark("verify")
        checks["stage_repeat"] = {"ok": bool(any(w.get("code") == "WASTE_REPEAT_READ" for w in st_rep.warnings)
                                              and st_rep.mark_counts.get("verify") == 11),
                                  "last_warning": st_rep.warnings[-1:]}

        # 3) e2e_record — 같은 파일 12회 읽기 + 같은 작업(티켓) 12회 재호출 흔적을 e2e/perf 에 자동 기록
        e2e_log = tmp / "e2e.jsonl"
        prior = [json.dumps({"ts": "2026-12-28T00:00:00+09:00", "ticket": "WG-REP-1",
                             "stages_ms": {"verify": 1.0}, "total_ms": 1.0}, ensure_ascii=False)
                 for _ in range(11)]
        e2e_log.write_text("\n".join(prior) + "\n", encoding="utf-8")
        st_ok = StageTimer()
        time.sleep(0.01)
        st_ok.mark("intake")
        rep_rep = {"ticket": "WG-REP-1", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                   "file_reads": ["/x/same.py"] * 12,
                   "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True}]}}
        e2e_rep = e2e_record(rep_rep, st_ok, ticket="WG-REP-1", log_path=e2e_log)
        wg_rep = (e2e_rep or {}).get("waste_guard") or {}
        keys_w = [str(w.get("key")) for w in wg_rep.get("warnings") or []]
        last_rec = json.loads(e2e_log.read_text(encoding="utf-8").splitlines()[-1])
        checks["e2e_repeat_detect"] = {"ok": bool(e2e_rep and wg_rep.get("warn") is True
                                                  and any("same.py" in k for k in keys_w)
                                                  and any("WG-REP-1" in k for k in keys_w)
                                                  and "반복 읽기 경고" in e2e_rep.get("line", "")
                                                  and last_rec.get("waste_guard", {}).get("warn") is True
                                                  and (last_rec.get("perf") or {}).get("waste_guard", {}).get("warn") is True),
                                        "keys": keys_w, "line": wg_rep.get("line", "")}

        # 4) verify_budget_guard — 단계 125s(예산 120s)·CPU 130s(상한 120s) 초과 경고+영수증, 정상은 OK
        b_ok = verify_budget_guard({"verify": 5000.0}, cpu_ms=3000.0, ticket="WG-BUD-0")
        b_time = verify_budget_guard({"verify": 125000.0}, cpu_ms=1000.0, ticket="WG-BUD-1")
        b_cpu = verify_budget_guard({"verify": 1000.0}, cpu_ms=130000.0, ticket="WG-BUD-2")
        ct = [w.get("kind") for w in b_time.get("warnings") or []]
        cc = [w.get("kind") for w in b_cpu.get("warnings") or []]
        checks["budget_guard"] = {"ok": bool(b_ok.get("ok") is True and b_time.get("ok") is False
                                             and b_time.get("code") == "WASTE_BUDGET_EXCEEDED"
                                             and "stage_time" in ct and "검사 예산 초과" in b_time.get("line", "")
                                             and b_cpu.get("ok") is False and "cpu" in cc
                                             and "CPU 상한 초과" in b_cpu.get("line", "")),
                                  "time_line": b_time.get("line", ""), "cpu_line": b_cpu.get("line", "")}

        # 5) e2e_record — 121s 짜리 단계가 있으면 WASTE_BUDGET_EXCEEDED 경고+영수증 자동 기록
        e2e_log2 = tmp / "e2e_budget.jsonl"
        st_bud = StageTimer()
        st_bud.stages = {"verify": 121000.0, "intake": 200.0}
        e2e_bud = e2e_record({"ticket": "WG-BUD-3", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                              "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True}]}},
                             st_bud, ticket="WG-BUD-3", log_path=e2e_log2)
        wg_bud = (e2e_bud or {}).get("waste_guard") or {}
        checks["e2e_budget_detect"] = {"ok": bool(wg_bud.get("warn") is True
                                                  and "WASTE_BUDGET_EXCEEDED" in (wg_bud.get("codes") or [])
                                                  and "검사 예산 초과" in e2e_bud.get("line", "")),
                                       "line": wg_bud.get("line", "")}

        # 5b) StageTimer.mark 자체도 단일 단계가 예산을 넘으면 WASTE_BUDGET_EXCEEDED 경고 기록
        os.environ["VERIFY_BUDGET_SEC"] = "0.001"
        st_mb = StageTimer()
        time.sleep(0.005)
        st_mb.mark("verify")
        os.environ.pop("VERIFY_BUDGET_SEC", None)
        checks["mark_budget_detect"] = {"ok": bool(any(w.get("code") == "WASTE_BUDGET_EXCEEDED"
                                                      and w.get("kind") == "stage_time" for w in st_mb.warnings)
                                               and "verify" in st_mb.budget_warned),
                                        "warnings": st_mb.warnings[-1:]}

        # 6) lock_wait_guard — 20회·999초를 요청해도 최대 2회·30초로 하드 상한 후 즉시 HOLD, 충돌 없으면 READY
        sleeps = []
        busy = {"available": True, "open": [{"file": "/x/protected.py", "who": "pickle_3", "why": "작업중"}],
                "reservations": []}
        lw_hold = lock_wait_guard(paths=["/x/protected.py"], max_tries=20, max_sec=999, worker="pickle_9",
                                  check_fn=lambda: busy, sleep_fn=lambda s: sleeps.append(round(s, 3)),
                                  ticket="WG-LOCK-1")
        calls = []
        free = {"available": True, "open": [{"file": "/x/other.py", "who": "pickle_3"}], "reservations": []}
        lw_ok = lock_wait_guard(paths=["/x/protected.py"], max_tries=2, max_sec=30, worker="pickle_9",
                                check_fn=lambda: (calls.append(1), free)[1], sleep_fn=lambda s: sleeps.append(99),
                                ticket="WG-LOCK-2")
        checks["lock_wait_guard"] = {"ok": bool(lw_hold.get("verdict") == "HOLD" and lw_hold.get("hold") is True
                                               and lw_hold.get("tries") == 2 and "HOLD" in lw_hold.get("line", "")
                                               and len(sleeps) == 1 and sleeps[0] <= 30.0
                                               and lw_ok.get("verdict") == "READY" and lw_ok.get("hold") is False
                                               and lw_ok.get("tries") == 1 and len(calls) == 1),
                                    "hold_line": lw_hold.get("line", ""), "tries": lw_hold.get("tries"),
                                    "sleeps": sleeps}

        # 7) 영수증 jsonl — 경고(warn)·차단(block) 모두 ts·code·쉬운 한글 line 1줄로 기록
        try:
            recs = [json.loads(ln) for ln in logp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        except Exception:
            recs = []
        codes = {r.get("code") for r in recs}
        checks["receipts"] = {"ok": bool(len(recs) >= 4
                                         and {"WASTE_REPEAT_READ", "WASTE_BUDGET_EXCEEDED", "WASTE_LOCK_WAIT_HOLD"} <= codes
                                         and all(r.get("line") and r.get("ts") and r.get("kind") in ("warn", "block") for r in recs)),
                              "count": len(recs), "codes": sorted(c for c in codes if c)}

        # 8) 롤백 WAVE3_WASTE_GUARD_V1=0 → 3종 전부 OFF(경고 0·영수증 0)
        before_n = len(recs)
        os.environ[WASTE_GUARD_FLAG] = "0"
        rb_cnt = repeat_read_warn({}, "/x/same.py", ticket="WG-RB")
        rb_bud = verify_budget_guard({"verify": 999000.0}, cpu_ms=999000.0, ticket="WG-RB")
        rb_lock = lock_wait_guard(paths=["/x/protected.py"], check_fn=lambda: busy, ticket="WG-RB")
        after_n = len([ln for ln in logp.read_text(encoding="utf-8").splitlines() if ln.strip()])
        checks["rollback"] = {"ok": bool(rb_cnt.get("enabled") is False and rb_cnt.get("warn") is False
                                         and rb_bud.get("enabled") is False and rb_bud.get("warnings") == []
                                         and rb_lock.get("enabled") is False and rb_lock.get("hold") is False
                                         and after_n == before_n)}
        return {"ok": all(c["ok"] for c in checks.values()), "tmp": str(tmp), "checks": checks}
    finally:
        STATE = orig_state
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ══════════════════════ 자체 시험(격리 임시폴더, 기존 state 무변경) ══════════════════════
def selftest_verified_only() -> dict:
    """WAVE3_VERIFIED_ONLY_V1 격리 시험: strict 통과만 정본 승격 · 미검증/실패는 후보 분리 · 롤백 시 기존 동작."""
    global STATE
    tmp = Path(tempfile.mkdtemp(prefix="wave3_verified_only_", dir=str((HERMES / "tmp")) if (HERMES / "tmp").is_dir() else None))
    orig_state = STATE
    orig_env = os.environ.get("WAVE3_VERIFIED_ONLY_V1")
    checks = {}
    try:
        os.environ.pop("WAVE3_VERIFIED_ONLY_V1", None)
        STATE = tmp / "state"
        STATE.mkdir(parents=True, exist_ok=True)
        les = tmp / "lessons_work_core.md"
        les.write_text("- [2026-12-27 15:34] OLD | BLOCKED_VERIFY\n", encoding="utf-8")
        sc = STATE / "parts_usage_scores.json"
        sc.write_text(json.dumps({"v": 1, "scores": {}}), encoding="utf-8")
        rep_ok = {"ticket": "VT-OK", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                  "artifact_path": "/x/tool_x.py", "better_way": "검증 통과 후 캐시 우선으로 빠르게",
                  "verify": {"ok": True, "checks": [
                      {"tool": "done_check_gate", "ok": True, "rc": 0},
                      {"tool": "py_compile", "ok": True, "rc": 0}]}}
        rep_bad = {"ticket": "VT-BAD", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
                   "artifact_path": "/x/tool_x.py", "better_way": "미검증 아이디어 메모",
                   "verify": {"ok": False, "reason": "checks_failed", "checks": [
                       {"tool": "done_check_gate", "ok": False, "rc": 1}]}}
        rep_rc_bad = {"ticket": "VT-RC", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                      "artifact_path": "/x/tool_x.py", "better_way": "ok True 인데 rc 가 1 인 이상 건",
                      "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True, "rc": 1}]}}
        rep_rc_bool = {"ticket": "VT-BOOL", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                       "artifact_path": "/x/tool_x.py", "better_way": "bool rc 이상 건",
                       "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True, "rc": True}]}}
        rep_skip = {"ticket": "VT-SKIP", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                    "artifact_path": "/x/tool_x.py", "better_way": "건너뛴 검증 건",
                    "verify": {"ok": True, "skipped": True, "checks": []}}
        rep_empty = {"ticket": "VT-EMPTY", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                     "artifact_path": "/x/tool_x.py", "better_way": "체크 0개 건",
                     "verify": {"ok": True, "checks": []}}
        # 1) strict 판정 경계
        assert _strict_verified(rep_ok) is True
        for bad in (rep_bad, rep_rc_bad, rep_rc_bool, rep_skip, rep_empty,
                    {"verify": {"ok": True, "rc": 1, "checks": [{"ok": True, "rc": 0}]}},
                    {"verify": {"ok": True, "rc": False, "checks": [{"ok": True, "rc": 0}]}}):
            assert _strict_verified(bad) is False, bad
        checks["strict_predicate"] = {"ok": True, "note": "ok True+checks 전부 ok+rc int 0만 통과(rc True/1·skipped·빈 checks 차단)"}
        # 2) 검증 통과 → 정본(lessons_work_core.md + parts_usage_scores.json) 승격
        r1 = _record_better_way_and_impact(rep_ok, lessons_path=les)
        txt1 = les.read_text(encoding="utf-8")
        s1 = json.loads(sc.read_text(encoding="utf-8"))
        ok1 = (r1.get("verified") is True and r1.get("promoted") is True
               and "- [BETTER_WAY VT-OK]" in txt1
               and s1["scores"]["script:tool_x.py"]["uses"] == 1)
        checks["verified_promoted"] = {"ok": ok1, "result": r1}
        # 3) 미검증/실패 → 정본 0, 후보로 분리
        r2 = _record_better_way_and_impact(rep_bad, lessons_path=les)
        txt2 = les.read_text(encoding="utf-8")
        cand = les.parent / "lessons_work_core_candidates.md"
        cand_txt = cand.read_text(encoding="utf-8") if cand.exists() else ""
        s2 = json.loads(sc.read_text(encoding="utf-8"))
        cpf = STATE / "parts_usage_candidates.json"
        cdata = json.loads(cpf.read_text(encoding="utf-8")) if cpf.exists() else {}
        logs = [json.loads(x) for x in (STATE / "parts_usage_log.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        ok2 = (r2.get("verified") is False and r2.get("promoted") is False and r2.get("candidate") is True
               and "VT-BAD" not in txt2
               and "BETTER_WAY_CANDIDATE VT-BAD" in cand_txt
               and s2["scores"]["script:tool_x.py"]["uses"] == 1
               and int((cdata.get("scores") or {}).get("script:tool_x.py", {}).get("unverified_uses") or 0) == 1
               and logs[0].get("verified") is True and logs[0].get("promoted") is True
               and logs[1].get("verified") is False and logs[1].get("promoted") is False)
        checks["unverified_blocked"] = {"ok": ok2, "result": r2,
                                        "canonical_has_bad": "VT-BAD" in txt2,
                                        "candidate_line": "BETTER_WAY_CANDIDATE VT-BAD" in cand_txt,
                                        "scores_uses": s2["scores"]["script:tool_x.py"]["uses"]}
        # 4) rc 이상(bool/1)·skipped·빈 checks 는 정본 승격 차단
        r3 = _record_better_way_and_impact(rep_rc_bad, lessons_path=les)
        r4 = _record_better_way_and_impact(rep_rc_bool, lessons_path=les)
        r5 = _record_better_way_and_impact(rep_skip, lessons_path=les)
        txt3 = les.read_text(encoding="utf-8")
        s3 = json.loads(sc.read_text(encoding="utf-8"))
        ok4 = (r3.get("verified") is False and r4.get("verified") is False and r5.get("verified") is False
               and "VT-RC" not in txt3 and "VT-BOOL" not in txt3 and "VT-SKIP" not in txt3
               and s3["scores"]["script:tool_x.py"]["uses"] == 1)
        checks["rc_edge_blocked"] = {"ok": ok4, "rc1": r3.get("verified"), "rc_bool": r4.get("verified"),
                                     "skipped": r5.get("verified")}
        # 5) 롤백 WAVE3_VERIFIED_ONLY_V1=0 → 기존처럼 전부 정본 승격
        os.environ["WAVE3_VERIFIED_ONLY_V1"] = "0"
        r6 = _record_better_way_and_impact(dict(rep_bad, ticket="VT-BAD-ROLLBACK"), lessons_path=les)
        txt4 = les.read_text(encoding="utf-8")
        s4 = json.loads(sc.read_text(encoding="utf-8"))
        ok6 = (r6.get("gate") == "off" and r6.get("verified") is True
               and "- [BETTER_WAY VT-BAD-ROLLBACK]" in txt4
               and s4["scores"]["script:tool_x.py"]["uses"] == 2)
        checks["rollback_off"] = {"ok": ok6, "gate": r6.get("gate"), "uses_after": s4["scores"]["script:tool_x.py"]["uses"]}
        allok = all(c["ok"] for c in checks.values())
        return {"ok": allok, "tmp": str(tmp), "checks": checks}
    finally:
        STATE = orig_state
        if orig_env is None:
            os.environ.pop("WAVE3_VERIFIED_ONLY_V1", None)
        else:
            os.environ["WAVE3_VERIFIED_ONLY_V1"] = orig_env


def selftest() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="wave3_selftest_", dir=str((HERMES / "tmp")) if (HERMES / "tmp").is_dir() else None))
    checks = {}
    # 1) T04 StageTimer + 병목 Top1 + jsonl 기록
    st = StageTimer()
    time.sleep(0.06)
    st.mark("intake")
    time.sleep(0.01)
    st.mark("verify")
    time.sleep(0.01)
    st.mark("close")
    e2e_log = tmp / "e2e.jsonl"
    e2e = e2e_record({"ticket": "SELFTEST-1", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE"},
                     st, log_path=e2e_log, receipt_path="")
    agg = aggregate_top1(log_path=e2e_log)
    checks["t04"] = {"ok": bool(e2e and e2e["bottleneck_top1"]["stage"] == "intake" and agg["records"] == 1
                                and e2e["bottleneck_top1"]["stage"] == "intake"),
                     "top": e2e["bottleneck_top1"], "stages_ms": st.stages, "line": e2e["line"]}
    # 2) T26 오류 정규화 압축
    log = "\n".join([
        "2026-12-27 21:05:08 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 12345",
        "2026-12-27 21:05:09 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 12346",
        "2026-12-27 21:06:11 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 99999",
        "File \"/home/fred9303/.hermes/scripts/x.py\", line 42",
        "File \"/home/fred9303/.hermes/scripts/y.py\", line 77",
        "0xdeadbeefdeadbeef gone",
    ])
    comp = compress_log(log, top_n=3)
    checks["t26"] = {"ok": comp["lines_in"] == 6 and comp["lines_unique"] == 3
                     and "TimeoutExpired" in comp["one_line"] and "<N>" in comp["one_line"],
                     "lines_unique": comp["lines_unique"], "one_line": comp["one_line"]}
    # 3) T39 성공패턴 1줄 환류(+중복 차단)
    les = tmp / "lessons_work_core.md"
    les.write_text("- [2026-12-27 15:34] OLD | BLOCKED_VERIFY (missing_verify_target)\n", encoding="utf-8")
    rep_ok = {"ticket": "SELFTEST-2", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
              "verify": {"ok": True, "checks": [
                  {"tool": "done_check_gate", "ok": True, "rc": 0, "artifact_path": ""},
                  {"tool": "py_compile", "ok": True, "target": "/x/combo_wave3_loops.py"},
                  {"tool": "gitleaks", "ok": True, "target": "/x/combo_wave3_loops.py"}]}}
    a1 = append_success_lesson(rep_ok, lessons_path=les)
    a2 = append_success_lesson(rep_ok, lessons_path=les)
    lines = les.read_text(encoding="utf-8").splitlines()
    checks["t39"] = {"ok": a1.get("written") is True and a2.get("written") is False
                     and a2.get("reason") == "dedup" and len(lines) == 2
                     and lines[1].startswith("+ ") and "성공패턴" in lines[1]
                     and "py_compile×1" in lines[1] and lines[0].startswith("- "),
                     "line": a1.get("line", ""), "dedup": a2.get("reason")}
    # 4) T33 스냅샷 일관성(정상 → 1건 훼손)
    qr = tmp / "queue"
    for folder, n in (("대기", 2), ("진행중", 1), ("보류", 0), ("완료", 3)):
        d = qr / folder
        d.mkdir(parents=True)
        for i in range(n):
            (d / ("t%d.md" % i)).write_text("x", encoding="utf-8")
    nowiso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    snap = {"generated_at": nowiso,
            "queue_counts": {"ok": True, "data": {"대기": 2, "진행중": 1, "보류": 0, "완료": 3}},
            "in_progress": [{"id": "t0"}], "in_progress_count": 1}
    sp = tmp / "snap.json"; slp = tmp / "snap_slim.json"
    bp = tmp / "board.md"; rcp = tmp / "receipt.md"
    sp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    slp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    bp.write_text("# board (%s)\n" % nowiso, encoding="utf-8")
    rcp.write_text("# receipt (%s)\n" % nowiso, encoding="utf-8")
    c_ok = snapshot_consistency(sp, slp, bp, rcp, qr, now=datetime.datetime.now().astimezone(), out_path=tmp / "cons.json")
    snap_bad = dict(snap, in_progress_count=9)
    sp.write_text(json.dumps(snap_bad, ensure_ascii=False), encoding="utf-8")
    c_bad = snapshot_consistency(sp, slp, bp, rcp, qr, now=datetime.datetime.now().astimezone(), out_path=tmp / "cons.json")
    checks["t33"] = {"ok": c_ok["ok"] is True and c_bad["ok"] is False
                     and any("in_progress_count" in m for m in c_bad["mismatches"]),
                     "ok_line": c_ok["line"], "bad_mismatches": c_bad["mismatches"]}
    # 5) T44 묶음 검증 요약
    b_ok = bundle_summary(rep_ok)
    rep_bad = {"ticket": "SELFTEST-3", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
               "exec": {"mode": "ENFORCE", "worker": "free_worker_primary"},
               "prep": {"done_criteria": {"criteria_found": False, "checkable": False}},
               "verify": {"ok": False, "reason": "missing_verify_target", "checks": []}}
    b_bad = bundle_summary(rep_bad)
    checks["t44"] = {"ok": b_ok["verdict"] == "PASS" and b_bad["verdict"] == "BLOCKED"
                     and "검증 3/3" in b_ok["line"], "pass_line": b_ok["line"], "blocked_line": b_bad["line"]}
    vo = selftest_verified_only()
    checks["verified_only"] = {"ok": vo["ok"], "sub": {k: v["ok"] for k, v in vo["checks"].items()}}
    allok = all(c["ok"] for c in checks.values())
    return {"ok": allok, "tmp": str(tmp), "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="3차 복리 조합 4대 폐루프 헬퍼 (T04·T26·T33·T39·T44)")
    ap.add_argument("cmd", nargs="?", default="", help="e2e-top1 | digest | snapshot-check | bundle | selftest")
    ap.add_argument("arg", nargs="?", default="", help="digest/bundle 입력 파일")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--selftest-verified", action="store_true", help="WAVE3_VERIFIED_ONLY_V1 미검증 승격 차단 시험")
    ap.add_argument("--selftest-contract6", action="store_true", help="261228 공통 계약 6가지 실패출구·성과영수증 시험")
    ap.add_argument("--selftest-waste-guard", action="store_true", help="261228 중간 낭비 막기 3종(반복읽기·잠금대기·검사예산) 시험")
    args = ap.parse_args(argv)
    if args.selftest_waste_guard:
        rwg = selftest_waste_guard()
        print(json.dumps(rwg, ensure_ascii=False, indent=2))
        return 0 if rwg.get("ok") else 2
    if args.selftest_contract6:
        rc6 = selftest_contract6()
        print(json.dumps(rc6, ensure_ascii=False, indent=2))
        return 0 if rc6.get("ok") else 2
    if args.selftest_verified:
        rv = selftest_verified_only()
        print(json.dumps(rv, ensure_ascii=False, indent=2))
        return 0 if rv.get("ok") else 2
    cmd = "selftest" if args.selftest else args.cmd
    if cmd == "selftest":
        r = selftest()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r.get("ok") else 2
    if cmd == "e2e-top1":
        r = aggregate_top1(args.limit)
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(r["line"])
        return 0
    if cmd == "digest":
        src = args.arg or "-"
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8", errors="ignore")
        r = compress_log(text, top_n=args.top)
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else r["one_line"])
        return 0
    if cmd == "snapshot-check":
        r = snapshot_consistency()
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else r["line"])
        return 0 if r.get("ok") else 2
    if cmd == "bundle":
        d = json.loads(Path(args.arg).read_text(encoding="utf-8"))
        r = bundle_summary(d)
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else (r or {}).get("line", ""))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
