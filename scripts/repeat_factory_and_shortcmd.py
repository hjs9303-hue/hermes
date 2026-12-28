#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""27+28번: 반복 작업 자동 공장 + 1인치 실행기 (0원 · 읽기 전용 · 순수 stdlib)

27번 — 지루한 반복 작업 자동 공장
  같은 수작업/명령 패턴이 3회 이상 반복되면 "자동 스크립트 후보(횟수·절약 시간·입출력)"를
  자동으로 감지해 추천한다.
  · detect_repeat_candidates(records, min_count=3)
      -> [{pattern, count, est_saved_sec_per_week, suggestion}, ...]  (절약 시간 내림차순)
  · 패턴 추출 두 갈래
      ① 영수증 cmd 정규화      : 스크립트 이름 + 하위명령 (예: "work_core.py verify")
      ② verify 검수 도구 묶음  : 검수세트:artifact_check+done_check_gate+...
  · 절약 시간 모델(결정적·정직한 추정)
      관측 평균 소요(perf.time_ms / e2e.total_ms) × 0.7(자동화 절감률) × 주간 환산 횟수
      - 주간 환산 = count × 7 / max(관측 창 일수, 1.0)   (창이 1일 미만이면 최소 1일)
      - 타임스탬프가 하나도 없으면 기록을 1주 관측으로 보고 환산하지 않는다(count 그대로).
      - 소요 기록이 없는 패턴은 기본 30초/회 가정.

28번 — 1인치 실행기
  자주 쓰는 점검·요약·검수 도구 9개를 한 단어 별명(alias)으로 실행한다.
  · resolve_shortcut(name) -> 안전한 읽기 전용 명령(절대경로 argv + command) 또는 UNKNOWN
      성적표 / 빈칸 / 시간지도 / 충돌 / 복구훈련 / 취소전파 / 권한확인 / 용어 / 결재3줄
  · validate_shortcuts(run=False) -> 9개 별명 전체를 실물 스크립트 존재 여부로 검증,
      --run 이면 실제로 한 번씩 실행해 rc·소요 ms·README 확인.

안전:
  · 순수 Python stdlib · 네트워크 0회 · LLM 0회 · delete=0 · 새 데몬/타이머/DB 0
  · 모든 별명 명령은 읽기 전용(dry-run / status / stdout 전용) — 쓰기 옵션(--out) 없음
  · 1초 롤백: REPEAT_SHORTCMD_V1=0 → 아무 파일도 읽지 않고 skipped JSON, rc=0
    (--selftest / --meta / --version 은 롤백 env 에서도 그대로 실행)

사용:
  python3 repeat_factory_and_shortcmd.py repeat   [--runs-dir DIR] [--days 7] [--min-count 3] [--top 5] [--out FILE]
  python3 repeat_factory_and_shortcmd.py shortcut <별명> [--run]
  python3 repeat_factory_and_shortcmd.py shortcuts [--run] [--timeout 60] [--out FILE]
  python3 repeat_factory_and_shortcmd.py status
  python3 repeat_factory_and_shortcmd.py --selftest
  python3 repeat_factory_and_shortcmd.py --meta
  REPEAT_SHORTCMD_V1=0 python3 repeat_factory_and_shortcmd.py repeat   # 롤백: skipped JSON, rc=0
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

VERSION = "1.0.0"
MODULE_NAME = "repeat_factory_and_shortcmd.py"
SCHEMA = "repeat_factory_shortcmd.v1"
ROLLBACK_ENV = "REPEAT_SHORTCMD_V1"
ROLLBACK_VALUE = "REPEAT_SHORTCMD_V1=0"

DEFAULT_HOME = Path.home() / ".hermes"
DEFAULT_STATE_DIR = DEFAULT_HOME / "state"
DEFAULT_RUNS_DIR = DEFAULT_STATE_DIR / "work_core_runs"
DEFAULT_SCRIPTS_DIR = DEFAULT_HOME / "scripts"

DEFAULT_MIN_COUNT = 3
DEFAULT_TOP = 5
DEFAULT_DAYS = 7
DEFAULT_OCCURRENCE_SEC = 30.0      # 소요 기록이 없을 때 1회 수작업 가정(초)
AUTOMATION_SAVE_RATIO = 0.7        # 자동 스크립트가 줄여 주는 비율
MAX_STDOUT_HEAD = 240

PATCH_META = {
    "module": MODULE_NAME,
    "version": VERSION,
    "schema": SCHEMA,
    "factory_items": ["27 반복 작업 자동 공장", "28 1인치 실행기"],
    "rollback_env": ROLLBACK_VALUE,
    "functions": ["detect_repeat_candidates", "resolve_shortcut", "validate_shortcuts"],
    "shortcut_count": 9,
    "stdlib_only": True,
    "network_calls": 0,
    "delete": 0,
    "new_daemon_timer_db": 0,
}

# 하위명령으로 쓸 만한 토큰(첫 위치 인자가 이 중 하나면 패턴에 붙인다)
_SUBCOMMANDS = {
    "run", "verify", "time-map", "compare", "status", "cascade", "cache-bench",
    "cache-parse", "resolve", "capsule", "aliases", "selftest", "check", "summary",
    "scan", "drill", "export", "replay", "list", "report",
}
_INTERPRETERS = {"python", "python3", "python3.12", "bash", "sh", "env"}

# ────────────────────────── 28번: 1단어 별명 표준 목록 ──────────────────────────
# 전부 읽기 전용(dry-run/status/stdout)만 실행한다. 쓰기 옵션(--out) 없음.
SHORTCUTS: Dict[str, Dict[str, Any]] = {
    "성적표": {
        "tool": "timer_hub_ops_checks.py",
        "args": ["--scorecard", "--dry-run", "--json"],
        "description": "7일 자연운영 자동 성적표(읽기 전용 dry-run JSON)",
    },
    "빈칸": {
        "tool": "map5_real_gap_scanner.py",
        "args": ["--dry-run", "--top", "5"],
        "description": "5지도 진짜 빈칸 탐지(파일 쓰지 않고 요약만)",
    },
    "시간지도": {
        "tool": "flow_time_and_effect.py",
        "args": ["time-map", "--hours", "24"],
        "description": "최근 24시간 단계별 소요시간 지도 · 느린 구간 Top3",
    },
    "충돌": {
        "tool": "freshness_and_conflict_scan.py",
        "args": ["--quiet"],
        "description": "정보 신선도 지도 + 지식 충돌 탐지(한 줄 JSON)",
    },
    "복구훈련": {
        "tool": "recovery_drill_sim.py",
        "args": ["--compact"],
        "description": "격리 복구 예행연습 + 최소 생존 모드(임시 폴더만 사용)",
    },
    "취소전파": {
        "tool": "cancel_propagate_and_cache.py",
        "args": ["cascade"],
        "description": "취소된 부모 티켓 → 무의미해진 자식 티켓 목록(읽기 전용 queue.db)",
    },
    "권한확인": {
        "tool": "autonomy_ladder_and_approval.py",
        "args": ["status"],
        "description": "자율 권한 4단 계단·고위험 2인 확인 상태(읽기 전용)",
    },
    "용어": {
        "tool": "glossary_and_repro_capsule.py",
        "args": ["status"],
        "description": "공식 용어 사전·역사 재현 캡슐 상태",
    },
    "결재3줄": {
        "tool": "boss_card_3line.py",
        "args": ["--json"],
        "description": "퇴근길 3줄 사장님 결재 카드(JSON)",
    },
}


def is_rolled_back() -> bool:
    """REPEAT_SHORTCMD_V1=0(false/off/no) 이면 True."""
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() in ("0", "false", "off", "no")


# ────────────────────────── 27번: 반복 패턴 감지 ──────────────────────────

def _clean_tokens(cmd: str) -> List[str]:
    try:
        return shlex.split(cmd, posix=True)
    except ValueError:
        return cmd.split()


def normalize_command(cmd: Any) -> Optional[str]:
    """명령 문자열 → 반복 패턴 이름(스크립트 이름 + 하위명령). 예: 'python3 work_core.py verify ...' → 'work_core.py verify'."""
    if not isinstance(cmd, str):
        return None
    text = cmd.strip()
    if not text:
        return None
    toks = _clean_tokens(text)
    idx = 0
    # 앞쪽 환경변수 대입(FOO=1) 건너뛰기
    while idx < len(toks) and "=" in toks[idx] and not toks[idx].startswith("-") and "/" not in toks[idx]:
        idx += 1
    if idx >= len(toks):
        return None
    first = os.path.basename(toks[idx])
    # 인터프리터면 다음 실행 스크립트로 넘어간다
    if first in _INTERPRETERS:
        idx += 1
        while idx < len(toks) and toks[idx].startswith("-"):
            idx += 1
        if idx >= len(toks):
            return first
        first = os.path.basename(toks[idx])
    sub: Optional[str] = None
    for t in toks[idx + 1:]:
        if t.startswith("-"):
            continue
        if t.lower() in _SUBCOMMANDS:
            sub = t.lower()
        break
    return ("%s %s" % (first, sub)) if sub else first


def _checkset_pattern(rec: Dict[str, Any]) -> Optional[str]:
    """영수증 verify.checks[].tool 묶음 → '검수세트: a+b+c' (순서 무관)."""
    verify = rec.get("verify")
    if not isinstance(verify, dict):
        return None
    checks = verify.get("checks")
    if not isinstance(checks, list) or not checks:
        return None
    tools: List[str] = []
    for c in checks:
        if isinstance(c, dict):
            t = c.get("tool")
            if isinstance(t, str) and t.strip() and t.strip() not in tools:
                tools.append(t.strip())
    if not tools:
        return None
    return "검수세트: " + "+".join(sorted(tools))


def _to_float(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def _duration_ms(rec: Dict[str, Any]) -> Optional[float]:
    """영수증에서 관측 소요(ms): e2e.total_ms → perf.time_ms → duration_ms/elapsed_ms."""
    e2e = rec.get("e2e")
    if isinstance(e2e, dict):
        v = _to_float(e2e.get("total_ms"))
        if v is not None and v > 0:
            return v
    perf = rec.get("perf")
    if isinstance(perf, dict):
        v = _to_float(perf.get("time_ms"))
        if v is not None and v > 0:
            return v
    for key in ("duration_ms", "elapsed_ms", "time_ms"):
        v = _to_float(rec.get(key))
        if v is not None and v > 0:
            return v
    return None


def _record_ts(rec: Dict[str, Any]) -> Optional[float]:
    """레코드 시각(epoch 초). _ts/ts/timestamp/started_at(숫자 또는 ISO)."""
    for key in ("_ts", "ts", "timestamp", "started_at"):
        v = rec.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            f = float(v)
            if f > 1e11:  # ms 로 온 경우
                f /= 1000.0
            return f
        if isinstance(v, str) and v.strip():
            s = v.strip().replace("Z", "+00:00")
            try:
                return datetime.fromisoformat(s).timestamp()
            except ValueError:
                continue
    return None


def _patterns_from_record(rec: Any) -> List[str]:
    """레코드 1건 → 패턴 목록(명시 pattern → 그대로, 없으면 cmd + 검수세트)."""
    if isinstance(rec, str):
        p = normalize_command(rec)
        return [p] if p else []
    if not isinstance(rec, dict):
        return []
    explicit = rec.get("pattern")
    if isinstance(explicit, str) and explicit.strip():
        return [explicit.strip()]
    out: List[str] = []
    p = normalize_command(rec.get("cmd"))
    if p:
        out.append(p)
    cs = _checkset_pattern(rec)
    if cs:
        out.append(cs)
    return out


def _shorten_checkset(pattern: str) -> str:
    body = pattern.split(": ", 1)[-1]
    tools = body.split("+")
    if len(tools) <= 3:
        return "+".join(tools)
    return "+".join(tools[:2]) + "+…(%d개)" % len(tools)


def _build_suggestion(pattern: str, count: int, est_sec: float) -> str:
    mins = max(1, int(round(est_sec / 60.0))) if est_sec > 0 else 0
    tail = " · 주 약 %d분 절약 예상" % mins if mins else ""
    if pattern.startswith("검수세트: "):
        label = _shorten_checkset(pattern)
        hint = "검수 묶음「%s」이(가) %d회 반복 → 한 단어 검수 별명으로 묶어 실행 (입력: 변경 파일 / 출력: 검수 결과)" % (label, count)
    elif pattern.endswith(" verify"):
        hint = "「%s」 명령이 %d회 반복 → 티켓·경로 인자를 자동으로 채우는 verify 래퍼 스크립트 후보 (입력: 티켓·변경파일 / 출력: 검수 영수증)" % (pattern, count)
    elif pattern.endswith(" run"):
        hint = "「%s」 명령이 %d회 반복 → stdlib 준비물 꾸러미 래퍼 후보 (입력: 티켓·대상 / 출력: 실행 영수증)" % (pattern, count)
    else:
        hint = "「%s」 패턴이 %d회 반복 → 자동 스크립트 후보 (입력: 반복 인자 / 출력: 결과 요약)" % (pattern, count)
    return hint + tail


def detect_repeat_candidates(records: Iterable[Any], min_count: int = DEFAULT_MIN_COUNT,
                             top: Optional[int] = None) -> List[Dict[str, Any]]:
    """반복 패턴 집계 → 자동 스크립트 후보 목록(절약 시간 내림차순).

    records: 영수증 dict(또는 명령 문자열) iterable.
             dict 는 cmd / verify.checks / perf.time_ms / e2e.total_ms / _ts 를 읽고,
             `pattern` 문자열이 있으면 그것을 패턴으로 쓴다.
    min_count: 이 횟수 이상 반복된 패턴만 후보(기본 3).
    반환: [{pattern, count, est_saved_sec_per_week, suggestion}, ...]
    """
    try:
        mc = int(min_count)
    except (TypeError, ValueError):
        mc = DEFAULT_MIN_COUNT
    if mc < 1:
        mc = 1

    buckets: Dict[str, Dict[str, Any]] = {}
    all_ts: List[float] = []
    for rec in records or []:
        if rec is None:
            continue
        pats = _patterns_from_record(rec)
        if not pats:
            continue
        dur = _duration_ms(rec) if isinstance(rec, dict) else None
        ts = _record_ts(rec) if isinstance(rec, dict) else None
        if ts is not None:
            all_ts.append(ts)
        for p in pats:
            b = buckets.setdefault(p, {"count": 0, "durs": []})
            b["count"] += 1
            if dur is not None:
                b["durs"].append(dur)

    # 관측 창(전체 레코드 타임스탬프 범위) → 주간 환산 배수
    factor = 1.0
    if len(all_ts) >= 2:
        span_days = (max(all_ts) - min(all_ts)) / 86400.0
        factor = 7.0 / max(span_days, 1.0)

    out: List[Dict[str, Any]] = []
    for pattern, b in buckets.items():
        count = b["count"]
        if count < mc:
            continue
        durs = b["durs"]
        avg_sec = (statistics.mean(durs) / 1000.0) if durs else DEFAULT_OCCURRENCE_SEC
        saved_per_occ = avg_sec * AUTOMATION_SAVE_RATIO
        est = round(count * factor * saved_per_occ, 1)
        out.append({
            "pattern": pattern,
            "count": count,
            "est_saved_sec_per_week": est,
            "suggestion": _build_suggestion(pattern, count, est),
        })
    out.sort(key=lambda x: (-x["est_saved_sec_per_week"], -x["count"], x["pattern"]))
    if isinstance(top, int) and top > 0:
        out = out[:top]
    return out


# ────────────────────────── 27번 보조: 영수증 읽기(읽기 전용) ──────────────────────────

_RUN_NAME_RE = re.compile(r"run_(\d{8})_(\d{6})")


def _filename_ts(name: str) -> Optional[float]:
    m = _RUN_NAME_RE.search(name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").timestamp()
    except ValueError:
        return None


def load_receipts(runs_dir: Optional[str] = None, days: float = DEFAULT_DAYS,
                  now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """work_core_runs/run_*.json 최근 N일 영수증을 읽는다(최상위만, _archive 제외 · 읽기 전용).

    반환: (records, meta). 각 record 에는 `_ts`(파일명 타임스탬프 우선, 없으면 mtime)가 붙는다.
    """
    base = Path(runs_dir) if runs_dir else DEFAULT_RUNS_DIR
    now_ts = float(now) if now is not None else time.time()
    cutoff = now_ts - float(days) * 86400.0
    meta: Dict[str, Any] = {
        "runs_dir": str(base),
        "exists": base.is_dir(),
        "days": days,
        "scanned": 0, "in_window": 0, "parsed": 0, "errors": 0,
        "archive_skipped": 0,
        "oldest_ts": None, "newest_ts": None,
    }
    records: List[Dict[str, Any]] = []
    if not base.is_dir():
        return records, meta
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return records, meta
    for fn in names:
        if not fn.startswith("run_") or not fn.endswith(".json"):
            continue
        meta["scanned"] += 1
        path = base / fn
        try:
            if not path.is_file():
                continue
            ts = _filename_ts(fn)
            if ts is None:
                ts = path.stat().st_mtime
            if ts < cutoff or ts > now_ts + 3600:
                continue
            meta["in_window"] += 1
            with path.open("r", encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                meta["errors"] += 1
                continue
            d["_ts"] = ts
            d["_file"] = fn
            records.append(d)
            meta["parsed"] += 1
        except (OSError, ValueError, json.JSONDecodeError):
            meta["errors"] += 1
    if meta["archive_skipped"]:
        pass
    ts_list = [r["_ts"] for r in records if isinstance(r.get("_ts"), (int, float))]
    if ts_list:
        meta["oldest_ts"] = min(ts_list)
        meta["newest_ts"] = max(ts_list)
    return records, meta


def build_repeat_report(runs_dir: Optional[str] = None, days: float = DEFAULT_DAYS,
                        min_count: int = DEFAULT_MIN_COUNT, top: int = DEFAULT_TOP,
                        now: Optional[float] = None) -> Dict[str, Any]:
    records, meta = load_receipts(runs_dir=runs_dir, days=days, now=now)
    cands = detect_repeat_candidates(records, min_count=min_count, top=top)
    span_days = None
    if meta.get("oldest_ts") and meta.get("newest_ts"):
        span_days = round((meta["newest_ts"] - meta["oldest_ts"]) / 86400.0, 3)
    return {
        "ok": True,
        "schema": SCHEMA,
        "kind": "repeat_candidates",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "runs_dir": meta["runs_dir"],
        "window": {"days": days, "receipts": meta["parsed"], "scanned": meta["scanned"],
                   "errors": meta["errors"], "span_days": span_days},
        "min_count": min_count,
        "top": top,
        "candidates": cands,
        "total_patterns_over_min": len(detect_repeat_candidates(records, min_count=min_count)),
    }


# ────────────────────────── 28번: 별명 해석 · 검증 ──────────────────────────

def resolve_shortcut(name: Any, scripts_dir: Optional[str] = None) -> Dict[str, Any]:
    """1단어 별명 → 안전한 읽기 전용 명령. 모르는 이름은 status=UNKNOWN.

    반환(OK): {status, alias, tool, description, read_only, command, argv}
    반환(UNKNOWN): {status, alias, tool: None, description: None, read_only: True, command: None, argv: [], reason}
    """
    alias = name.strip() if isinstance(name, str) else ""
    if not alias:
        return {"status": "UNKNOWN", "alias": "", "tool": None, "description": None,
                "read_only": True, "command": None, "argv": [], "reason": "빈 별명"}
    entry = SHORTCUTS.get(alias)
    if not entry:
        return {"status": "UNKNOWN", "alias": alias, "tool": None, "description": None,
                "read_only": True, "command": None, "argv": [],
                "reason": "등록되지 않은 별명"}
    base = Path(scripts_dir).expanduser() if scripts_dir else DEFAULT_SCRIPTS_DIR
    script_path = base / entry["tool"]
    argv = ["python3", str(script_path)] + list(entry["args"])
    return {
        "status": "OK",
        "alias": alias,
        "tool": entry["tool"],
        "description": entry["description"],
        "read_only": True,
        "command": " ".join(shlex.quote(a) for a in argv),
        "argv": argv,
    }


def _run_readonly(argv: List[str], timeout: float) -> Dict[str, Any]:
    cmd = list(argv)
    if cmd and cmd[0] == "python3":
        cmd[0] = sys.executable or "python3"
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        rc = p.returncode
        out = p.stdout or ""
        err = p.stderr or ""
    except subprocess.TimeoutExpired:
        rc = 124
        out = ""
        err = "timeout after %ss" % timeout
    except OSError as exc:
        rc = 127
        out = ""
        err = str(exc)
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    return {
        "rc": rc,
        "ok": rc == 0,
        "elapsed_ms": elapsed_ms,
        "stdout_head": out.strip()[:MAX_STDOUT_HEAD],
        "stderr_head": err.strip()[:MAX_STDOUT_HEAD],
    }


def validate_shortcuts(scripts_dir: Optional[str] = None, run: bool = False,
                       timeout: float = 60.0) -> Dict[str, Any]:
    """등록된 1단어 별명 9개 전부 검증. run=True 면 실제로 한 번씩 읽기 전용 실행."""
    base = Path(scripts_dir).expanduser() if scripts_dir else DEFAULT_SCRIPTS_DIR
    results: List[Dict[str, Any]] = []
    for alias in SHORTCUTS:
        r = resolve_shortcut(alias, scripts_dir=scripts_dir)
        item: Dict[str, Any] = {
            "alias": alias,
            "tool": r["tool"],
            "description": r["description"],
            "read_only": r["read_only"],
            "command": r["command"],
            "exists": False,
            "status": "TARGET_MISSING",
        }
        script_path = base / r["tool"]
        if script_path.is_file():
            item["exists"] = True
            item["status"] = "OK"
            if run:
                res = _run_readonly(r["argv"], timeout)
                item.update(res)
                item["status"] = "OK" if res["ok"] else "RUN_FAILED"
        results.append(item)
    ok_count = sum(1 for x in results if x["status"] == "OK")
    return {
        "ok": ok_count == len(results),
        "schema": SCHEMA,
        "kind": "shortcuts_validation",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "scripts_dir": str(base),
        "ran": bool(run),
        "total": len(results),
        "ok_count": ok_count,
        "missing": [x["alias"] for x in results if x["status"] == "TARGET_MISSING"],
        "failed": [x["alias"] for x in results if x["status"] == "RUN_FAILED"],
        "results": results,
    }


def status_report(scripts_dir: Optional[str] = None) -> Dict[str, Any]:
    base = Path(scripts_dir).expanduser() if scripts_dir else DEFAULT_SCRIPTS_DIR
    present = [a for a, e in SHORTCUTS.items() if (base / e["tool"]).is_file()]
    missing = [a for a in SHORTCUTS if a not in present]
    return {
        "ok": True,
        "schema": SCHEMA,
        "kind": "status",
        "module": MODULE_NAME,
        "version": VERSION,
        "rolled_back": is_rolled_back(),
        "rollback_env": ROLLBACK_VALUE,
        "runs_dir": str(DEFAULT_RUNS_DIR),
        "runs_dir_exists": DEFAULT_RUNS_DIR.is_dir(),
        "scripts_dir": str(base),
        "shortcut_total": len(SHORTCUTS),
        "shortcut_present": present,
        "shortcut_missing": missing,
        "delete": 0,
        "new_daemon_timer_db": 0,
    }


# ────────────────────────── 자체 시험 ──────────────────────────

def _synthetic_receipt(cmd: str, ms: Optional[float] = None, ts: Optional[float] = None,
                       tools: Optional[List[str]] = None) -> Dict[str, Any]:
    rec: Dict[str, Any] = {}
    if cmd is not None:
        rec["cmd"] = cmd
    if ms is not None:
        rec["perf"] = {"time_ms": ms}
    if ts is not None:
        rec["_ts"] = ts
    if tools:
        rec["verify"] = {"checks": [{"tool": t, "ok": True} for t in tools]}
    return rec


def run_selftest() -> Tuple[bool, Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        cases.append({"name": name, "passed": bool(ok), "detail": detail})

    # 1) 3회 반복 감지
    recs = [_synthetic_receipt("work_core.py verify --ticket 261228-1 --target a.py")] * 3
    got = detect_repeat_candidates(recs, min_count=3)
    add("repeat_3_detected", len(got) == 1 and got[0]["count"] == 3 and got[0]["pattern"] == "work_core.py verify",
        json.dumps(got, ensure_ascii=False)[:200])

    # 2) 2회는 제외
    got = detect_repeat_candidates(recs[:2], min_count=3)
    add("repeat_2_excluded", got == [], json.dumps(got, ensure_ascii=False)[:120])

    # 3) min_count=2 로 낮추면 잡힌다
    got = detect_repeat_candidates(recs[:2], min_count=2)
    add("min_count_override", len(got) == 1 and got[0]["count"] == 2)

    # 4) 정렬·top: 많이 반복이 위
    recs4 = ([_synthetic_receipt("a.py")] * 4) + ([_synthetic_receipt("b.py")] * 3) + ([_synthetic_receipt("c.py")] * 3)
    got = detect_repeat_candidates(recs4, min_count=3, top=2)
    add("top_n_sort", len(got) == 2 and got[0]["pattern"] == "a.py" and got[0]["count"] == 4)

    # 5) 절약 시간 공식: 3회 × 10초 × 0.7 = 21.0
    r5 = [_synthetic_receipt("x.py", ms=10000)] * 3
    got = detect_repeat_candidates(r5, min_count=3)
    add("est_formula", got and abs(got[0]["est_saved_sec_per_week"] - 21.0) < 0.01, str(got[:1]))

    # 6) 소요 기록 없으면 기본 30초 × 3 × 0.7 = 63.0
    got = detect_repeat_candidates([_synthetic_receipt("y.py")] * 3, min_count=3)
    add("est_default_duration", got and abs(got[0]["est_saved_sec_per_week"] - 63.0) < 0.01, str(got[:1]))

    # 7) 주간 환산: 3.5일 창이면 ×2
    t0 = 1_800_000_000.0
    r7 = [_synthetic_receipt("z.py", ms=10000, ts=t0),
          _synthetic_receipt("z.py", ms=10000, ts=t0 + 3.5 * 86400),
          _synthetic_receipt("z.py", ms=10000, ts=t0 + 3.5 * 86400)]
    got = detect_repeat_candidates(r7, min_count=3)
    add("weekly_factor", got and abs(got[0]["est_saved_sec_per_week"] - 42.0) < 0.05, str(got[:1]))

    # 8) 명시 pattern 우선
    got = detect_repeat_candidates([{"pattern": "수동 후기 작성", "cmd": "ignored.py"}] * 3, min_count=3)
    add("explicit_pattern", len(got) == 1 and got[0]["pattern"] == "수동 후기 작성")

    # 9) 검수세트 패턴
    r9 = [_synthetic_receipt(None, tools=["py_compile", "gitleaks", "artifact_check"])] * 3
    got = detect_repeat_candidates(r9, min_count=3)
    add("checkset_pattern", len(got) == 1 and got[0]["pattern"] == "검수세트: artifact_check+gitleaks+py_compile",
        str(got[:1]))

    # 10) 문자열 레코드·python3 인터프리터 정규화
    got = detect_repeat_candidates(["python3 /x/y.py run --ticket 261228-7"] * 3, min_count=3)
    add("normalize_interpreter", got and got[0]["pattern"] == "y.py run", str(got[:1]))

    # 11) 후보 dict 형식(4키)
    keys = set(got[0].keys()) if got else set()
    add("candidate_keys", keys == {"pattern", "count", "est_saved_sec_per_week", "suggestion"}, str(keys))

    # 12) 별명 9개 매핑 OK
    names = ["성적표", "빈칸", "시간지도", "충돌", "복구훈련", "취소전파", "권한확인", "용어", "결재3줄"]
    resolved = [resolve_shortcut(n) for n in names]
    add("shortcut_9_mapped",
        len(resolved) == 9 and all(r["status"] == "OK" and r["read_only"] and r["command"].startswith("python3 ") for r in resolved),
        str([r["command"] for r in resolved])[:200])
    add("shortcut_commands_readonly",
        all(("--out" not in r["command"]) for r in resolved))

    # 13) UNKNOWN 처리
    unk = [resolve_shortcut(x) for x in ("없는명령", "", None, "   ")]
    add("shortcut_unknown", all(u["status"] == "UNKNOWN" and u["command"] is None and u["argv"] == [] for u in unk),
        str([u["alias"] for u in unk]))
    add("shortcut_trim", resolve_shortcut(" 시간지도 ").get("status") == "OK")

    # 14) validate_shortcuts: 임시 폴더 격리 — 있는 것 OK, 없는 것 TARGET_MISSING
    with tempfile.TemporaryDirectory(prefix="rsc_selftest_") as td:
        (Path(td) / "boss_card_3line.py").write_text("print('{}')\n", encoding="utf-8")
        v = validate_shortcuts(scripts_dir=td, run=False)
        a_map = {x["alias"]: x for x in v["results"]}
        add("validate_missing_and_present",
            v["total"] == 9 and a_map["결재3줄"]["status"] == "OK" and a_map["시간지도"]["status"] == "TARGET_MISSING"
            and v["ok"] is False,
            "%s ok=%s" % (v["missing"], v["ok_count"]))
        v2 = validate_shortcuts(scripts_dir=td, run=False)
        add("validate_deterministic", v2["ok_count"] == v["ok_count"])

    # 15) 롤백 env (바깥 env 가 0 이어도 시험은 자기 env 로 돌려놓고 끝낸다)
    old = os.environ.get(ROLLBACK_ENV)
    try:
        os.environ[ROLLBACK_ENV] = "0"
        rb = is_rolled_back()
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["repeat"])
        payload = json.loads(buf.getvalue())
        add("rollback_env", rb and rc == 0 and payload.get("skipped") is True
            and payload.get("rollback_env") == ROLLBACK_VALUE, buf.getvalue().strip()[:160])
        # 16) 롤백 아님(기본값)
        os.environ.pop(ROLLBACK_ENV, None)
        add("rollback_default_off", is_rolled_back() is False)
    finally:
        if old is None:
            os.environ.pop(ROLLBACK_ENV, None)
        else:
            os.environ[ROLLBACK_ENV] = old

    passed = sum(1 for c in cases if c["passed"])
    failed = len(cases) - passed
    summary = {
        "ok": failed == 0,
        "module": MODULE_NAME,
        "version": VERSION,
        "rollback_env": ROLLBACK_VALUE,
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "cases": cases,
    }
    return failed == 0, summary


# ────────────────────────── CLI ──────────────────────────

def _emit(obj: Dict[str, Any], out_path: Optional[str] = None) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp_rsc")
        tmp.write_text(text + "\n", encoding="utf-8")
        os.replace(tmp, p)
    print(text)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="27번 반복 작업 자동 공장 + 28번 1인치 실행기 (0원 · 읽기 전용 · 순수 stdlib)"
    )
    parser.add_argument("--selftest", action="store_true", help="내장 양성/음성 시험 실행")
    parser.add_argument("--meta", action="store_true", help="패치 메타데이터 출력")
    parser.add_argument("--version", action="store_true", help="버전 출력")
    sub = parser.add_subparsers(dest="cmd")

    p_rp = sub.add_parser("repeat", help="27번: work_core_runs 반복 패턴 → 자동 스크립트 후보 Top N")
    p_rp.add_argument("--runs-dir", default=None, help="work_core_runs 폴더(기본 ~/.hermes/state/work_core_runs)")
    p_rp.add_argument("--days", type=float, default=DEFAULT_DAYS, help="최근 N일 영수증(기본 7)")
    p_rp.add_argument("--min-count", type=int, default=DEFAULT_MIN_COUNT, help="최소 반복 횟수(기본 3)")
    p_rp.add_argument("--top", type=int, default=DEFAULT_TOP, help="상위 N개 후보(기본 5)")
    p_rp.add_argument("--out", default=None, help="결과 JSON 저장 경로(선택)")

    p_sc = sub.add_parser("shortcut", help="28번: 한 단어 별명 1개 해석(+ --run 이면 실행)")
    p_sc.add_argument("name", help="별명 (성적표·빈칸·시간지도·충돌·복구훈련·취소전파·권한확인·용어·결재3줄)")
    p_sc.add_argument("--run", action="store_true", help="해석한 읽기 전용 명령을 실제로 한 번 실행")
    p_sc.add_argument("--timeout", type=float, default=60.0)
    p_sc.add_argument("--scripts-dir", default=None)

    p_ss = sub.add_parser("shortcuts", help="28번: 등록된 별명 9개 전체 검증")
    p_ss.add_argument("--run", action="store_true", help="9개 명령을 실제로 한 번씩 실행해 rc 확인")
    p_ss.add_argument("--timeout", type=float, default=60.0)
    p_ss.add_argument("--scripts-dir", default=None)
    p_ss.add_argument("--out", default=None)

    p_st = sub.add_parser("status", help="롤백 상태·경로·별명 존재 확인")
    p_st.add_argument("--scripts-dir", default=None)
    p_st.add_argument("--out", default=None)

    args = parser.parse_args(argv)

    if args.version:
        print(json.dumps({"module": MODULE_NAME, "version": VERSION}, ensure_ascii=False))
        return 0
    if args.meta:
        print(json.dumps(PATCH_META, ensure_ascii=False, indent=2))
        return 0
    if args.selftest:
        ok, summary = run_selftest()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if is_rolled_back():
        print(json.dumps({"ok": True, "skipped": True, "rollback_env": ROLLBACK_VALUE}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "repeat":
        try:
            res = build_repeat_report(
                runs_dir=args.runs_dir, days=args.days, min_count=args.min_count, top=args.top,
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(res, args.out)
        return 0

    if args.cmd == "shortcut":
        r = resolve_shortcut(args.name, scripts_dir=args.scripts_dir)
        if r["status"] == "OK" and args.run:
            if not Path(r["argv"][1]).is_file():
                r["run"] = {"rc": 127, "ok": False, "stderr_head": "TARGET_MISSING"}
                r["status"] = "TARGET_MISSING"
            else:
                r["run"] = _run_readonly(r["argv"], args.timeout)
                if not r["run"]["ok"]:
                    r["status"] = "RUN_FAILED"
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r["status"] in ("OK", "UNKNOWN") else 1

    if args.cmd == "shortcuts":
        res = validate_shortcuts(scripts_dir=args.scripts_dir, run=args.run, timeout=args.timeout)
        _emit(res, args.out)
        return 0 if res["ok"] or not args.run else 1

    if args.cmd == "status":
        _emit(status_report(scripts_dir=args.scripts_dir), args.out)
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
