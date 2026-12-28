#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flow_time_and_effect.py — 14번 실시간 소요시간 지도 + 30번 개선 효과 자동 판정 (0원 · 읽기 전용).

  14번 실시간 소요시간 지도 (time-map)
      `~/.hermes/state/work_core_runs/` 영수증(타임스탬프·e2e 단계 실측)과
      `~/.hermes/state/queue.db`(전이 이벤트)를 읽어, 어느 구간에서 시간이 새는지
      단계별 중앙값 / p95 / 최대 / 표본 수를 1ms 실측으로 집계하고
      가장 느린 구간 Top 3 를 뽑는다.
        · 대기(wait)     : queue.db 이벤트 `대기` 진입 → `진행중` 진입까지 (ms)
        · 조사(research) : 영수증 e2e.stages_ms 의 intake + prep
        · 실행(exec)     : e2e.stages_ms.exec
        · 검수(verify)   : e2e.stages_ms.verify
        · 마감(close)    : e2e.stages_ms.close
      (추정·예시 숫자 없음. 표본이 없으면 그 구간은 n=0 / null 로 정직하게 비운다.)

  30번 개선 효과 자동 판정 (compare --before <json> --after <json>)
      time-map 스냅샷(또는 summary JSON) 두 장을 받아
      처리시간(중앙값) · 실패율 · 경고 수를 전후 비교해
      `IMPROVED` / `UNCHANGED` / `REGRESSED` / `UNKNOWN`(데이터 부족) 으로 판정한다.
      악화(REGRESSED)면 `block=true` + `EFFECT_REGRESSION_BLOCK` 경고를 띄운다.

안전 규칙
  · 순수 Python 3 stdlib · 네트워크 0 · delete=0 · 새 데몬/타이머/DB 0
  · queue.db 는 `file:...?mode=ro` URI + `PRAGMA query_only=ON` 으로만 열고 절대 쓰지 않는다.
  · 영수증·큐는 읽기만 하고, 파일 쓰기는 `--out` 을 준 경우에만 atomic_write_json(os.replace).
  · 기존 파일 무수정(신규 모듈 1개 + 시험 1개만 추가).

4 Mandatory Patch Fields:
  target_path:      ~/.hermes/scripts/flow_time_and_effect.py (신규)
  base_sha256:      [미확인 — 신규 파일]
  rollback_env:     FLOW_TIME_EFFECT_V1=0
  verification_cmd: python3 -m py_compile ~/.hermes/scripts/flow_time_and_effect.py && python3 ~/.hermes/scripts/flow_time_and_effect.py --selftest

CLI
  python3 flow_time_and_effect.py time-map [--hours 24] [--start ISO] [--end ISO] [--all]
        [--runs-dir DIR] [--db PATH] [--state-dir DIR] [--top 3] [--out x.json]
  python3 flow_time_and_effect.py compare --before before.json --after after.json
        [--time-regress-pct 10] [--time-improve-pct 10]
        [--fail-regress-pp 5] [--fail-improve-pp 5]
        [--warn-regress-abs 0] [--warn-improve-abs 0]
        [--min-time-abs-ms 500] [--strict] [--out x.json]
  python3 flow_time_and_effect.py status
  python3 flow_time_and_effect.py --selftest
  python3 flow_time_and_effect.py --meta
  FLOW_TIME_EFFECT_V1=0 python3 flow_time_and_effect.py time-map   # 롤백(스킵 JSON, rc=0)
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
SCHEMA = "flow_time_effect.v1"
ROLLBACK_ENV = "FLOW_TIME_EFFECT_V1"
ROLLBACK_VALUE = f"{ROLLBACK_ENV}=0"

DEFAULT_WINDOW_HOURS = 24.0
DEFAULT_TOP_N = 3
MIN_RECEIPTS_FOR_VERDICT = 3
MIN_E2E_FOR_VERDICT = 2

KST = datetime.timezone(datetime.timedelta(hours=9))

# 구간 정의: (key, 한글 라벨, 출처 설명)
STAGE_DEFS: Tuple[Tuple[str, str, str], ...] = (
    ("wait", "대기", "queue.db 이벤트: 대기 진입 → 진행중 진입"),
    ("research", "조사", "영수증 e2e.stages_ms: intake + prep"),
    ("exec", "실행", "영수증 e2e.stages_ms: exec"),
    ("verify", "검수", "영수증 e2e.stages_ms: verify"),
    ("close", "마감", "영수증 e2e.stages_ms: close"),
)

DEFAULT_THRESHOLDS: Dict[str, float] = {
    "time_regress_pct": 10.0,
    "time_improve_pct": 10.0,
    "fail_regress_pp": 5.0,
    "fail_improve_pp": 5.0,
    "warn_regress_abs": 0.0,
    "warn_improve_abs": 0.0,
    "min_time_abs_ms": 500.0,
}

RECEIPT_RE = re.compile(r"^run_(\d{8})_(\d{6})(?:_(\d{3}))?(?:_\d+)?\.json$")

PATCH_META: Dict[str, str] = {
    "module": "flow_time_and_effect.py",
    "version": VERSION,
    "target_path": "~/.hermes/scripts/flow_time_and_effect.py (신규)",
    "base_sha256": "[미확인 — 신규 파일]",
    "rollback_env": ROLLBACK_VALUE,
    "verification_cmd": (
        "python3 -m py_compile ~/.hermes/scripts/flow_time_and_effect.py && "
        "python3 ~/.hermes/scripts/flow_time_and_effect.py --selftest"
    ),
    "safety": "pure stdlib · delete=0 · network=0 · queue.db mode=ro query_only · read-only",
    "covers": "FACTORY_50 14번(실시간 소요시간 지도) + 30번(개선 효과 자동 판정)",
}


# ────────────────────────────── 공통 도우미 ──────────────────────────────

def is_rolled_back() -> bool:
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() in ("0", "false", "off", "no")


def kst_now_iso() -> str:
    return datetime.datetime.now(KST).replace(microsecond=0).isoformat()


def iso_of_ts(ts: float) -> str:
    return datetime.datetime.fromtimestamp(float(ts), KST).replace(microsecond=0).isoformat()


def parse_iso_ts(value: Any) -> float:
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        dt = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.timestamp()


def default_state_dir() -> Path:
    env = os.environ.get("FLOW_TIME_EFFECT_STATE_DIR") or os.environ.get("HERMES_STATE_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "state"


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        if math.isfinite(f):
            return f
    return None


def sha256_file(path: Any) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def atomic_write_json(path: Path, obj: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def percentile(sorted_vals: List[float], q: float) -> Optional[float]:
    """선형보간 백분위수. q=0.95 → (n-1)*0.95 위치."""
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    q = min(1.0, max(0.0, float(q)))
    k = (n - 1) * q
    f = int(math.floor(k))
    c = int(math.ceil(k))
    if f == c:
        return float(sorted_vals[int(k)])
    return float(sorted_vals[f]) + (float(sorted_vals[c]) - float(sorted_vals[f])) * (k - f)


def stats_of(values: List[float]) -> Dict[str, Any]:
    vals = sorted(float(v) for v in values if _num(v) is not None)
    n = len(vals)
    if n == 0:
        return {
            "n": 0, "median_ms": None, "p95_ms": None, "max_ms": None,
            "min_ms": None, "mean_ms": None, "total_ms": None,
        }
    return {
        "n": n,
        "median_ms": round(statistics.median(vals), 1),
        "p95_ms": round(percentile(vals, 0.95) or 0.0, 1),
        "max_ms": round(vals[-1], 1),
        "min_ms": round(vals[0], 1),
        "mean_ms": round(sum(vals) / n, 1),
        "total_ms": round(sum(vals), 1),
    }


def fmt_ms(ms: Any) -> str:
    v = _num(ms)
    if v is None:
        return "—"
    if v < 1000:
        return f"{v:.0f}ms"
    s = v / 1000.0
    if s < 60:
        return f"{s:.2f}초"
    if s < 3600:
        return f"{s / 60:.1f}분"
    if s < 86400:
        return f"{s / 3600:.1f}시간"
    return f"{s / 86400:.1f}일"


# ────────────────────────────── 영수증 읽기 ──────────────────────────────

def receipt_ts_from_name(name: str) -> Optional[float]:
    m = RECEIPT_RE.match(name)
    if not m:
        return None
    try:
        dt = datetime.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=KST)
    except ValueError:
        return None
    ts = dt.timestamp()
    if m.group(3):
        ts += int(m.group(3)) / 1000.0
    return ts


def receipt_warning_count(d: Dict[str, Any]) -> int:
    """경고 신호 수 = verify.checks[].warn=true 개수 + waste_guard.warnings 개수(중복 위치 1회만)."""
    n = 0
    checks = (d.get("verify") or {}).get("checks") if isinstance(d.get("verify"), dict) else None
    if isinstance(checks, list):
        for c in checks:
            if isinstance(c, dict) and c.get("warn") is True:
                n += 1
    candidates = [
        d.get("waste_guard"),
        (d.get("perf") or {}).get("waste_guard") if isinstance(d.get("perf"), dict) else None,
        ((d.get("e2e") or {}).get("perf") or {}).get("waste_guard") if isinstance(d.get("e2e"), dict) else None,
        (d.get("e2e") or {}).get("waste_guard") if isinstance(d.get("e2e"), dict) else None,
    ]
    for wg in candidates:
        if isinstance(wg, dict) and wg:
            wl = wg.get("warnings")
            if isinstance(wl, list) and wl:
                n += len(wl)
            elif wg.get("warn") is True:
                wc = _num(wg.get("warn_count"))
                n += int(wc) if wc else 1
            break
    return n


def receipt_failure(d: Dict[str, Any]) -> bool:
    outcome = str(d.get("outcome") or "").upper()
    status = str(d.get("status") or "").upper()
    return outcome == "FAIL" or status.startswith("BLOCKED")


def receipt_e2e(d: Dict[str, Any]) -> Tuple[Optional[float], Optional[Dict[str, float]]]:
    e2e = d.get("e2e")
    if not isinstance(e2e, dict):
        return None, None
    total = _num(e2e.get("total_ms"))
    stages = e2e.get("stages_ms")
    if not isinstance(stages, dict):
        return total, None
    out: Dict[str, float] = {}
    for k, v in stages.items():
        nv = _num(v)
        if nv is not None:
            out[str(k)] = nv
    return total, (out if out else None)


def scan_receipts(runs_dir: Path) -> Dict[str, Any]:
    """runs_dir 최상위의 run_*.json 만 1회 훑는다(_archive 제외)."""
    files: List[Tuple[float, str]] = []
    errors = 0
    if runs_dir.is_dir():
        try:
            names = sorted(os.listdir(runs_dir))
        except OSError:
            names = []
        for nm in names:
            if not nm.startswith("run_") or not nm.endswith(".json"):
                continue
            p = runs_dir / nm
            if not p.is_file():
                continue
            ts = receipt_ts_from_name(nm)
            if ts is None:
                try:
                    ts = p.stat().st_mtime
                except OSError:
                    errors += 1
                    continue
            files.append((ts, nm))
    files.sort()
    return {"files": files, "errors": errors, "exists": runs_dir.is_dir()}


# ────────────────────────────── queue.db 읽기 ──────────────────────────────

def _connect_ro(db_path: Any) -> sqlite3.Connection:
    p = Path(db_path).resolve()
    uri = p.as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


def compute_wait_samples(db_path: Any, start_ts: float, end_ts: float) -> Tuple[List[float], Dict[str, Any]]:
    """queue.db 전이 이벤트에서 대기(대기 진입→진행중 진입) 표본을 뽑는다. 읽기 전용."""
    diag: Dict[str, Any] = {
        "exists": Path(db_path).exists(), "error": None, "events_scanned": 0,
        "tickets_seen": 0, "claims_in_window": 0, "read_only": True,
    }
    samples: List[float] = []
    if not diag["exists"]:
        diag["error"] = "queue_db_missing"
        return samples, diag
    try:
        con = _connect_ro(db_path)
    except sqlite3.Error as exc:
        diag["error"] = f"connect_error:{exc}"
        return samples, diag
    try:
        try:
            cur = con.execute(
                "SELECT ts, ticket_id, detail FROM events "
                "WHERE kind='transition' ORDER BY ticket_id, ts, seq"
            )
            rows = cur.fetchall()
        except sqlite3.Error as exc:
            diag["error"] = f"query_error:{exc}"
            return samples, diag
    finally:
        con.close()

    diag["events_scanned"] = len(rows)
    prev_tid: Any = None
    prev_state: Optional[str] = None
    wait_start: Optional[float] = None
    for ts, tid, detail in rows:
        ts_f = _num(ts)
        if ts_f is None:
            continue
        if tid != prev_tid:
            prev_tid = tid
            prev_state = None
            wait_start = None
            diag["tickets_seen"] += 1
        st = str(detail or "").strip().split(" ")[0] if detail else ""
        if st == "대기":
            if prev_state != "대기":
                wait_start = ts_f
        elif st == "진행중":
            if prev_state != "진행중":
                if start_ts <= ts_f < end_ts:
                    diag["claims_in_window"] += 1
                    if wait_start is not None and ts_f >= wait_start:
                        samples.append((ts_f - wait_start) * 1000.0)
                wait_start = None
        else:
            wait_start = None
        prev_state = st
    return samples, diag


# ────────────────────────────── 14번: 시간 지도 ──────────────────────────────

def _suff_level(receipts: int, e2e_timed: int) -> Tuple[str, List[str]]:
    if receipts <= 0:
        return "UNKNOWN", ["no_receipts_in_window"]
    reasons: List[str] = []
    if receipts < MIN_RECEIPTS_FOR_VERDICT:
        reasons.append(f"receipts_below_min({receipts}<{MIN_RECEIPTS_FOR_VERDICT})")
    if e2e_timed < MIN_E2E_FOR_VERDICT:
        reasons.append(f"e2e_timed_below_min({e2e_timed}<{MIN_E2E_FOR_VERDICT})")
    if reasons:
        return "LOW", reasons
    return "OK", []


def build_time_map(
    runs_dir: Any = None,
    db_path: Any = None,
    start_ts: Optional[float] = None,
    end_ts: Optional[float] = None,
    top_n: int = DEFAULT_TOP_N,
    all_time: bool = False,
) -> Dict[str, Any]:
    state = default_state_dir()
    runs = Path(runs_dir) if runs_dir else (state / "work_core_runs")
    dbp = Path(db_path) if db_path else (state / "queue.db")

    now = time.time()
    if end_ts is None:
        end_ts = now
    if all_time:
        start_ts = 0.0
    elif start_ts is None:
        start_ts = end_ts - DEFAULT_WINDOW_HOURS * 3600.0
    if end_ts < start_ts:
        raise ValueError("end must be >= start")

    warnings: List[str] = []
    scan = scan_receipts(runs)
    files: List[Tuple[float, str]] = scan["files"]
    in_window = [(ts, nm) for ts, nm in files if start_ts <= ts < end_ts]

    stage_samples: Dict[str, List[float]] = {k: [] for k, _, _ in STAGE_DEFS}
    detail_samples: Dict[str, List[float]] = {"intake": [], "prep": []}
    e2e_totals: List[float] = []
    failure_count = 0
    warning_total = 0
    warning_receipts = 0
    parse_errors = int(scan["errors"])
    tickets_seen: set = set()

    for _ts, nm in in_window:
        try:
            with open(runs / nm, "r", encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            parse_errors += 1
            continue
        if not isinstance(d, dict):
            parse_errors += 1
            continue
        if d.get("ticket"):
            tickets_seen.add(str(d.get("ticket")))
        if receipt_failure(d):
            failure_count += 1
        w = receipt_warning_count(d)
        warning_total += w
        if w > 0:
            warning_receipts += 1
        total, stages = receipt_e2e(d)
        if total is not None:
            e2e_totals.append(total)
        if stages:
            parts = [stages[k] for k in ("intake", "prep") if k in stages]
            if parts:
                stage_samples["research"].append(sum(parts))
            if "intake" in stages:
                detail_samples["intake"].append(stages["intake"])
            if "prep" in stages:
                detail_samples["prep"].append(stages["prep"])
            for key in ("exec", "verify", "close"):
                if key in stages:
                    stage_samples[key].append(stages[key])

    wait_samples, wait_diag = compute_wait_samples(dbp, start_ts, end_ts)
    stage_samples["wait"] = list(wait_samples)
    if wait_diag.get("error") == "queue_db_missing":
        warnings.append("queue_db_missing: 대기 구간 표본 없음")
    elif wait_diag.get("error"):
        warnings.append(f"queue_db_error: {wait_diag['error']}")
    if parse_errors:
        warnings.append(f"receipt_parse_errors: {parse_errors}")
    if not runs.is_dir():
        warnings.append("runs_dir_missing: 영수증 폴더 없음")
    if not in_window:
        warnings.append("no_receipts_in_window: 이 시간창에 영수증 0건")

    # 단계별 통계
    stages_out: Dict[str, Dict[str, Any]] = {}
    for key, label, source in STAGE_DEFS:
        st = stats_of(stage_samples.get(key, []))
        stages_out[key] = {"key": key, "label": label, "source": source, **st}
    grand_total = sum((v["total_ms"] or 0.0) for v in stages_out.values())
    for v in stages_out.values():
        v["share_pct"] = (
            round((v["total_ms"] or 0.0) / grand_total * 100.0, 2) if grand_total > 0 else None
        )

    details_out = {
        "intake": {"label": "접수(intake)", "source": "e2e.stages_ms.intake", **stats_of(detail_samples["intake"])},
        "prep": {"label": "준비(prep)", "source": "e2e.stages_ms.prep", **stats_of(detail_samples["prep"])},
    }

    # 가장 느린 구간 Top N — 중앙값 기준(같으면 p95 → 총합)
    ranked = [v for v in stages_out.values() if v["n"] > 0 and v["median_ms"] is not None]
    ranked.sort(key=lambda s: (-(s["median_ms"] or 0.0), -(s["p95_ms"] or 0.0), -(s["total_ms"] or 0.0)))
    slowest_top: List[Dict[str, Any]] = []
    for i, s in enumerate(ranked[: max(1, int(top_n))], 1):
        slowest_top.append({
            "rank": i,
            "stage": s["key"],
            "label": s["label"],
            "n": s["n"],
            "median_ms": s["median_ms"],
            "p95_ms": s["p95_ms"],
            "max_ms": s["max_ms"],
            "share_pct": s["share_pct"],
            "line": (
                f"{i}위 {s['label']} — 중앙값 {fmt_ms(s['median_ms'])} · "
                f"p95 {fmt_ms(s['p95_ms'])} · 표본 {s['n']}건"
            ),
        })

    e2e_timed = len(e2e_totals)
    n_receipts = len(in_window) - (parse_errors - int(scan["errors"]))
    if n_receipts < 0:
        n_receipts = 0
    total_stats = stats_of(e2e_totals)
    failure_rate = round(failure_count / n_receipts, 4) if n_receipts > 0 else None
    failure_rate_pct = round(failure_count / n_receipts * 100.0, 1) if n_receipts > 0 else None

    suff_level, suff_reasons = _suff_level(n_receipts, e2e_timed)
    data_sufficiency = {
        "level": suff_level,
        "reasons": suff_reasons,
        "receipts": n_receipts,
        "e2e_timed": e2e_timed,
        "min_receipts": MIN_RECEIPTS_FOR_VERDICT,
        "min_e2e_timed": MIN_E2E_FOR_VERDICT,
    }

    summary = {
        "receipts": n_receipts,
        "e2e_timed": e2e_timed,
        "processing_time_median_ms": total_stats["median_ms"],
        "processing_time_p95_ms": total_stats["p95_ms"],
        "processing_time_max_ms": total_stats["max_ms"],
        "failure_count": failure_count,
        "failure_rate": failure_rate,
        "failure_rate_pct": failure_rate_pct,
        "warning_count": warning_total,
        "warning_receipts": warning_receipts,
        "warning_rate_pct": round(warning_total / n_receipts * 100.0, 2) if n_receipts > 0 else None,
        "stages_median_ms": {k: stages_out[k]["median_ms"] for k in stages_out},
        "stages_p95_ms": {k: stages_out[k]["p95_ms"] for k in stages_out},
    }

    if slowest_top:
        top_line = "가장 느린 구간 Top3: " + " · ".join(
            f"{t['rank']}) {t['label']} {fmt_ms(t['median_ms'])} (p95 {fmt_ms(t['p95_ms'])}, 표본 {t['n']}건)"
            for t in slowest_top
        )
    else:
        top_line = "가장 느린 구간 Top3: 표본 없음 (영수증 e2e·queue 이벤트 0건)"
    line = (
        f"{top_line} | 영수증 {n_receipts}건(타이밍 {e2e_timed}건) · 대기 표본 {len(wait_samples)}건 · "
        f"실패율 {failure_rate_pct if failure_rate_pct is not None else '—'}% · 경고 {warning_total}건"
    )

    hours = round((end_ts - start_ts) / 3600.0, 2) if not all_time else None
    return {
        "ok": True,
        "kind": "flow_time_map",
        "schema": SCHEMA,
        "version": VERSION,
        "rollback_env": ROLLBACK_VALUE,
        "generated_at": kst_now_iso(),
        "window": {"start": iso_of_ts(start_ts), "end": iso_of_ts(end_ts), "hours": hours, "all": bool(all_time)},
        "sources": {
            "runs_dir": str(runs),
            "queue_db": str(dbp),
            "queue_db_readonly": bool(wait_diag.get("read_only")),
            "receipts_total": len(files),
            "receipts_in_window": n_receipts,
            "e2e_timed": e2e_timed,
            "tickets_in_window": len(tickets_seen),
            "parse_errors": parse_errors,
            "wait_claims_in_window": int(wait_diag.get("claims_in_window") or 0),
            "wait_events_scanned": int(wait_diag.get("events_scanned") or 0),
            "wait_tickets_seen": int(wait_diag.get("tickets_seen") or 0),
        },
        "stages": stages_out,
        "stage_details": details_out,
        "slowest_top3": slowest_top,
        "summary": summary,
        "data_sufficiency": data_sufficiency,
        "warnings": warnings,
        "line": line,
    }


# ────────────────────────────── 30번: 개선 효과 판정 ──────────────────────────────

def _summary_of(doc: Any) -> Dict[str, Any]:
    if not isinstance(doc, dict):
        raise ValueError("snapshot must be a JSON object")
    s = doc.get("summary")
    if isinstance(s, dict):
        return s
    return doc


def _sufficiency_of(doc: Dict[str, Any], summary: Dict[str, Any]) -> Tuple[str, List[str]]:
    ds = doc.get("data_sufficiency")
    if isinstance(ds, dict) and isinstance(ds.get("level"), str):
        lvl = ds["level"].strip().upper()
        reasons = [str(r) for r in (ds.get("reasons") or [])] if isinstance(ds.get("reasons"), list) else []
        return lvl, reasons
    if isinstance(ds, str):
        return ds.strip().upper(), []
    receipts = _num(summary.get("receipts"))
    if receipts is None:
        receipts = _num(summary.get("receipts_in_window"))
    e2e = _num(summary.get("e2e_timed"))
    if receipts is None or e2e is None:
        return "UNKNOWN", ["missing_sample_counts"]
    return _suff_level(int(receipts), int(e2e))


def _extract_metrics(summary: Dict[str, Any]) -> Dict[str, Optional[float]]:
    pt = _num(summary.get("processing_time_median_ms"))
    fr = _num(summary.get("failure_rate"))
    if fr is None:
        fp = _num(summary.get("failure_rate_pct"))
        if fp is not None:
            fr = fp / 100.0
    wc = _num(summary.get("warning_count"))
    rc = _num(summary.get("receipts"))
    if rc is None:
        rc = _num(summary.get("receipts_in_window"))
    return {
        "processing_time_median_ms": pt,
        "failure_rate": fr,
        "warning_count": int(wc) if wc is not None else None,
        "receipts": int(rc) if rc is not None else None,
    }


def _judge_time(b: Optional[float], a: Optional[float], th: Dict[str, float]) -> Tuple[str, Optional[float], Optional[float], Optional[float]]:
    if b is None or a is None:
        return "UNKNOWN", None, None, None
    delta = a - b
    pct = (delta / b * 100.0) if b > 0 else None
    if b <= 0:
        if a > th["min_time_abs_ms"]:
            return "REGRESSED", round(delta, 1), None, None
        return "UNCHANGED", round(delta, 1), None, None
    if pct >= th["time_regress_pct"]:
        return "REGRESSED", round(delta, 1), round(pct, 1), None
    if pct <= -th["time_improve_pct"]:
        return "IMPROVED", round(delta, 1), round(pct, 1), None
    return "UNCHANGED", round(delta, 1), round(pct, 1), None


def _judge_fail(b: Optional[float], a: Optional[float], th: Dict[str, float]) -> Tuple[str, Optional[float]]:
    if b is None or a is None:
        return "UNKNOWN", None
    dpp = (a - b) * 100.0
    if dpp >= th["fail_regress_pp"]:
        return "REGRESSED", round(dpp, 2)
    if dpp <= -th["fail_improve_pp"]:
        return "IMPROVED", round(dpp, 2)
    return "UNCHANGED", round(dpp, 2)


def _judge_warn(
    b: Optional[int], a: Optional[int],
    b_rec: Optional[int] = None, a_rec: Optional[int] = None,
    th: Optional[Dict[str, float]] = None,
) -> Tuple[str, Optional[int], Optional[float], Optional[float], Optional[float]]:
    """경고 판정 — 영수증 수가 다르면 절대 개수가 아니라 '영수증 100건당 경고율(%p)'로 비교한다."""
    th = th or DEFAULT_THRESHOLDS
    if b is None or a is None:
        return "UNKNOWN", None, None, None, None
    d = int(a) - int(b)
    b_rate = (float(b) / b_rec * 100.0) if (b_rec and b_rec > 0) else None
    a_rate = (float(a) / a_rec * 100.0) if (a_rec and a_rec > 0) else None
    if b_rate is not None and a_rate is not None:
        d_rate = a_rate - b_rate
        if d_rate > th["warn_regress_abs"] + 1e-9:
            v = "REGRESSED"
        elif d_rate < -th["warn_improve_abs"] - 1e-9:
            v = "IMPROVED"
        else:
            v = "UNCHANGED"
        return v, d, round(b_rate, 2), round(a_rate, 2), round(d_rate, 2)
    if d > th["warn_regress_abs"]:
        v = "REGRESSED"
    elif d < -th["warn_improve_abs"]:
        v = "IMPROVED"
    else:
        v = "UNCHANGED"
    return v, d, None, None, None


def compare_snapshots(
    before_doc: Any,
    after_doc: Any,
    thresholds: Optional[Dict[str, float]] = None,
    before_path: str = "",
    after_path: str = "",
) -> Dict[str, Any]:
    th = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        for k, v in thresholds.items():
            if k in th and _num(v) is not None:
                th[k] = float(v)

    bs = _summary_of(before_doc)
    as_ = _summary_of(after_doc)
    bl, breasons = _sufficiency_of(before_doc, bs)
    al, areasons = _sufficiency_of(after_doc, as_)
    bm = _extract_metrics(bs)
    am = _extract_metrics(as_)

    tp_verdict, tdelta, tpct, _ = _judge_time(
        bm["processing_time_median_ms"], am["processing_time_median_ms"], th
    )
    fp_verdict, dpp = _judge_fail(bm["failure_rate"], am["failure_rate"], th)
    wp_verdict, dw, wb_rate, wa_rate, wd_rate = _judge_warn(
        bm["warning_count"], am["warning_count"], bm["receipts"], am["receipts"], th
    )

    metrics: Dict[str, Dict[str, Any]] = {
        "processing_time": {
            "label": "처리시간(중앙값)",
            "before_ms": bm["processing_time_median_ms"],
            "after_ms": am["processing_time_median_ms"],
            "delta_ms": tdelta,
            "delta_pct": tpct,
            "verdict": tp_verdict,
        },
        "failure_rate": {
            "label": "실패율",
            "before": bm["failure_rate"],
            "after": am["failure_rate"],
            "before_pct": round(bm["failure_rate"] * 100.0, 2) if bm["failure_rate"] is not None else None,
            "after_pct": round(am["failure_rate"] * 100.0, 2) if am["failure_rate"] is not None else None,
            "delta_pp": dpp,
            "verdict": fp_verdict,
        },
        "warning_count": {
            "label": "경고 수",
            "before": bm["warning_count"],
            "after": am["warning_count"],
            "delta": dw,
            "before_per_100": wb_rate,
            "after_per_100": wa_rate,
            "rate_delta_pp": wd_rate,
            "verdict": wp_verdict,
        },
    }

    # 구간별 중앙값 변화(참고 정보 — 판정에는 안 씀)
    stage_medians: Dict[str, Any] = {}
    b_stages = bs.get("stages_median_ms") if isinstance(bs.get("stages_median_ms"), dict) else {}
    a_stages = as_.get("stages_median_ms") if isinstance(as_.get("stages_median_ms"), dict) else {}
    for key, label, _src in STAGE_DEFS:
        bv = _num(b_stages.get(key))
        av = _num(a_stages.get(key))
        if bv is None and av is None:
            continue
        pct = round((av - bv) / bv * 100.0, 1) if (bv is not None and av is not None and bv > 0) else None
        stage_medians[key] = {
            "label": label,
            "before_ms": bv,
            "after_ms": av,
            "delta_pct": pct,
            "verdict": _judge_time(bv, av, th)[0],
        }

    reasons: List[str] = []
    warnings: List[str] = []

    if bl != "OK" or al != "OK":
        verdict = "UNKNOWN"
        # 데이터가 부족한 쪽의 지표는 판정하지 않는다(수치는 그대로 보여 주되 verdict=UNKNOWN)
        for m in metrics.values():
            m["verdict"] = "UNKNOWN"
        if bl != "OK":
            reasons.append("before 데이터 부족(" + bl + "): " + (", ".join(breasons) if breasons else bl))
        if al != "OK":
            reasons.append("after 데이터 부족(" + al + "): " + (", ".join(areasons) if areasons else al))
        if not reasons:
            reasons.append("데이터 부족: UNKNOWN")
        # 지표별 사유가 있으면 함께 남긴다
    else:
        vs = [tp_verdict, fp_verdict, wp_verdict]
        if "REGRESSED" in vs:
            verdict = "REGRESSED"
        elif "UNKNOWN" in vs:
            verdict = "UNKNOWN"
            reasons.append("지표 일부 측정 불가(UNKNOWN)")
        elif "IMPROVED" in vs:
            verdict = "IMPROVED"
        else:
            verdict = "UNCHANGED"

    # 사람이 읽는 사유 줄
    if metrics["processing_time"]["before_ms"] is not None and metrics["processing_time"]["after_ms"] is not None:
        p = metrics["processing_time"]
        pct_s = f"{p['delta_pct']:+.1f}%" if p["delta_pct"] is not None else "—"
        reasons.append(
            f"처리시간 {fmt_ms(p['before_ms'])} → {fmt_ms(p['after_ms'])} ({pct_s}) → {p['verdict']}"
        )
    if metrics["failure_rate"]["before_pct"] is not None and metrics["failure_rate"]["after_pct"] is not None:
        f = metrics["failure_rate"]
        dpp_s = f"{f['delta_pp']:+.1f}%p" if f["delta_pp"] is not None else "—"
        reasons.append(
            f"실패율 {f['before_pct']:.1f}% → {f['after_pct']:.1f}% ({dpp_s}) → {f['verdict']}"
        )
    if metrics["warning_count"]["before"] is not None and metrics["warning_count"]["after"] is not None:
        w = metrics["warning_count"]
        rate_s = (
            f" · 영수증 100건당 {w['before_per_100']:.1f}% → {w['after_per_100']:.1f}% ({w['rate_delta_pp']:+.1f}%p)"
            if w.get("rate_delta_pp") is not None else ""
        )
        reasons.append(f"경고 수 {w['before']} → {w['after']} ({w['delta']:+d}){rate_s} → {w['verdict']}")

    if verdict == "REGRESSED":
        warnings.append(
            "EFFECT_REGRESSION_BLOCK: 악화 판정 — 패치를 유지하지 말고 롤백(또는 재검토)하세요. — " + "; ".join(reasons)
        )

    short_bits = []
    if metrics["processing_time"]["delta_pct"] is not None:
        short_bits.append(f"처리시간 {metrics['processing_time']['delta_pct']:+.1f}%")
    elif metrics["processing_time"]["delta_ms"] is not None:
        short_bits.append(f"처리시간 {metrics['processing_time']['delta_ms']:+.0f}ms")
    if metrics["failure_rate"]["delta_pp"] is not None:
        short_bits.append(f"실패율 {metrics['failure_rate']['delta_pp']:+.1f}%p")
    if metrics["warning_count"]["delta"] is not None:
        if metrics["warning_count"].get("rate_delta_pp") is not None:
            short_bits.append(f"경고 {metrics['warning_count']['delta']:+d} ({metrics['warning_count']['rate_delta_pp']:+.1f}%p)")
        else:
            short_bits.append(f"경고 {metrics['warning_count']['delta']:+d}")
    bits_s = " · ".join(short_bits) if short_bits else "지표 없음"

    if verdict == "REGRESSED":
        line = f"판정 REGRESSED ⚠ — {bits_s} — 롤백 검토"
    elif verdict == "IMPROVED":
        line = f"판정 IMPROVED ✅ — {bits_s}"
    elif verdict == "UNCHANGED":
        line = f"판정 UNCHANGED — 문턱 안 ({bits_s})"
    else:
        line = "판정 UNKNOWN — " + "; ".join(reasons)

    return {
        "ok": True,
        "kind": "flow_effect_compare",
        "schema": SCHEMA,
        "version": VERSION,
        "rollback_env": ROLLBACK_VALUE,
        "generated_at": kst_now_iso(),
        "verdict": verdict,
        "warning": verdict == "REGRESSED",
        "block": verdict == "REGRESSED",
        "block_code": "EFFECT_REGRESSION_BLOCK" if verdict == "REGRESSED" else None,
        "rollback_recommended": verdict == "REGRESSED",
        "thresholds": th,
        "metrics": metrics,
        "stage_medians": stage_medians,
        "sufficiency": {
            "before": {"level": bl, "reasons": breasons},
            "after": {"level": al, "reasons": areasons},
        },
        "before": {
            "path": before_path,
            "generated_at": before_doc.get("generated_at") if isinstance(before_doc, dict) else None,
            "window": before_doc.get("window") if isinstance(before_doc, dict) else None,
        },
        "after": {
            "path": after_path,
            "generated_at": after_doc.get("generated_at") if isinstance(after_doc, dict) else None,
            "window": after_doc.get("window") if isinstance(after_doc, dict) else None,
        },
        "reasons": reasons,
        "warnings": warnings,
        "line": line,
    }


def compare_files(before_path: Any, after_path: Any, thresholds: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    with open(before_path, "r", encoding="utf-8") as fh:
        bdoc = json.load(fh)
    with open(after_path, "r", encoding="utf-8") as fh:
        adoc = json.load(fh)
    return compare_snapshots(bdoc, adoc, thresholds=thresholds, before_path=str(before_path), after_path=str(after_path))


# ────────────────────────────── 상태 보고 ──────────────────────────────

def status_report() -> Dict[str, Any]:
    state = default_state_dir()
    runs = state / "work_core_runs"
    db = state / "queue.db"
    runs_ok = runs.is_dir()
    db_ok = db.is_file()
    return {
        "ok": True,
        "kind": "flow_time_effect_status",
        "module": "flow_time_and_effect.py",
        "version": VERSION,
        "schema": SCHEMA,
        "rolled_back": is_rolled_back(),
        "rollback_env": ROLLBACK_VALUE,
        "state_dir": str(state),
        "files": {
            "work_core_runs": {
                "path": str(runs),
                "exists": runs_ok,
                "json_count": (sum(1 for n in os.listdir(runs) if n.startswith("run_") and n.endswith(".json")) if runs_ok else 0),
            },
            "queue_db": {
                "path": str(db),
                "exists": db_ok,
                "bytes": (db.stat().st_size if db_ok else 0),
            },
        },
        "module_path": str(Path(__file__).resolve()),
        "module_sha256": sha256_file(Path(__file__).resolve()),
    }


# ────────────────────────────── 내장 셀프테스트 ──────────────────────────────

def _selftest_fixture(td: Path) -> Dict[str, Any]:
    state = td / "state"
    runs = state / "work_core_runs"
    runs.mkdir(parents=True)
    db = state / "queue.db"
    base = datetime.datetime(2026, 12, 28, 10, 0, 0, tzinfo=KST).timestamp()

    def add_receipt(nm: str, ticket: str, status: str, outcome: str,
                    stages: Optional[Dict[str, float]] = None, total: Optional[float] = None,
                    warn_checks: int = 0, waste_warnings: Optional[List[str]] = None) -> None:
        d: Dict[str, Any] = {
            "ticket": ticket, "status": status, "outcome": outcome,
            "verify": {"checks": [{"tool": f"t{i}", "ok": True, "warn": True} for i in range(warn_checks)]},
        }
        if stages is not None:
            d["e2e"] = {"total_ms": total if total is not None else sum(stages.values()), "stages_ms": stages}
        if waste_warnings:
            d["waste_guard"] = {"enabled": True, "warn": True, "warn_count": len(waste_warnings), "warnings": waste_warnings}
        (runs / nm).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    add_receipt("run_20261228_100000_000_1.json", "T1", "READY_TO_CLOSE", "CANDIDATE_DONE",
                {"intake": 1000.0, "prep": 2000.0, "exec": 500.0, "verify": 6000.0, "close": 500.0}, 10000.0)
    add_receipt("run_20261228_100100_000_2.json", "T2", "BLOCKED_VERIFY", "FAIL",
                {"intake": 1000.0, "prep": 1500.0, "exec": 0.0, "verify": 4500.0, "close": 1000.0}, 8000.0,
                warn_checks=1)
    add_receipt("run_20261228_100200_000_3.json", "T3", "READY_TO_CLOSE", "CANDIDATE_DONE",
                {"intake": 2000.0, "prep": 3000.0, "exec": 1000.0, "verify": 12000.0, "close": 1500.0}, 19500.0)
    add_receipt("run_20261228_100300_000_4.json", "T1", "READY_TO_CLOSE", "CANDIDATE_DONE",
                {"intake": 500.0, "prep": 500.0, "exec": 250.0, "verify": 1750.0, "close": 0.0}, 3000.0)
    add_receipt("run_20261228_100400_000_5.json", "T2", "READY_TO_CLOSE", "CANDIDATE_DONE",
                {"intake": 1000.0, "prep": 1000.0, "exec": 200.0, "verify": 3300.0, "close": 300.0}, 5800.0)
    add_receipt("run_20261228_100500_000_6.json", "T4", "READY_TO_CLOSE", "CANDIDATE_DONE", None, None, warn_checks=1)
    # 창 밖(어제) 영수증
    add_receipt("run_20261227_000000_000_1.json", "T9", "READY_TO_CLOSE", "CANDIDATE_DONE",
                {"intake": 99999.0, "prep": 99999.0, "exec": 99999.0, "verify": 99999.0, "close": 99999.0}, 999999.0)

    # queue.db: events 테이블만 있는 최소 fixture
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT, generation TEXT DEFAULT '')")
    con.execute("CREATE TABLE tickets (filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT, owner TEXT, claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT, updated_at REAL)")
    ev = [
        # T0: 창 전에 대기 → 창 안에서 진행중(45초)
        (base - 30, "T0", "대기 대기/T0.md"),
        (base + 15, "T0", "진행중 진행중/T0.md"),
        (base + 60, "T0", "완료 완료/T0.md"),
        # T1: 60초 대기
        (base + 0, "T1", "대기 대기/T1.md"),
        (base + 60, "T1", "진행중 진행중/T1.md"),
        (base + 120, "T1", "완료 완료/T1.md"),
        # T2: 120초 대기, 다시 20초 대기
        (base + 0, "T2", "대기 대기/T2.md"),
        (base + 120, "T2", "진행중 진행중/T2.md"),
        (base + 130, "T2", "대기 대기/T2.md"),
        (base + 150, "T2", "진행중 진행중/T2.md"),
        (base + 200, "T2", "완료 완료/T2.md"),
        # T3: 대기 없이 바로 진행중 → 표본 없음
        (base + 10, "T3", "진행중 진행중/T3.md"),
        (base + 50, "T3", "완료 완료/T3.md"),
        # T5: 중복 대기 이벤트(같은 대기 상태 반복) → 시작은 첫 대기 그대로, 30초
        (base + 0, "T5", "대기 대기/T5.md"),
        (base + 20, "T5", "대기 대기/T5.md"),
        (base + 30, "T5", "진행중 진행중/T5.md"),
    ]
    con.executemany("INSERT INTO events(ts, ticket_id, detail, kind) VALUES (?,?,?, 'transition')",
                    [(ts, tid, det) for ts, tid, det in ev])
    con.commit()
    con.close()
    return {"state": state, "runs": runs, "db": db, "base": base, "start": base, "end": base + 3600}


def run_selftest() -> Tuple[bool, Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []

    def check(name: str, fn: Any) -> None:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"exception: {type(exc).__name__}: {exc}"
        cases.append({"name": name, "passed": bool(ok), "detail": str(detail)[:400]})

    def t_percentile() -> Tuple[bool, str]:
        vals = [1.0, 2.0, 3.0, 4.0, 5.0]
        p = percentile(vals, 0.95)
        ok = abs(p - 4.8) < 1e-9 and percentile([7.0], 0.95) == 7.0 and percentile([], 0.95) is None
        return ok, f"p95={p}"

    def t_time_map_fixture() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            fx = _selftest_fixture(Path(td))
            res = build_time_map(runs_dir=fx["runs"], db_path=fx["db"], start_ts=fx["start"], end_ts=fx["end"])
            st = res["stages"]
            s = res["summary"]
            ok = (
                res["ok"] is True
                and s["receipts"] == 6 and s["e2e_timed"] == 5
                and s["processing_time_median_ms"] == 8000.0
                and s["failure_count"] == 1 and abs((s["failure_rate"] or 0) - 1 / 6) < 1e-3
                and s["warning_count"] == 2
                and st["research"]["n"] == 5 and st["research"]["median_ms"] == 2500.0
                and st["research"]["p95_ms"] == 4600.0
                and st["verify"]["median_ms"] == 4500.0 and st["verify"]["p95_ms"] == 10800.0
                and st["wait"]["n"] == 5 and st["wait"]["median_ms"] == 45000.0
                and [t["stage"] for t in res["slowest_top3"]] == ["wait", "verify", "research"]
                and res["data_sufficiency"]["level"] == "OK"
            )
            return ok, f"rec={s['receipts']} e2e={s['e2e_timed']} pt={s['processing_time_median_ms']} wait={st['wait']} top={[t['stage'] for t in res['slowest_top3']]}"

    def t_compare_improved() -> Tuple[bool, str]:
        before = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 20000.0,
                              "failure_rate": 0.2, "warning_count": 10}, "data_sufficiency": {"level": "OK"}}
        after = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 10000.0,
                             "failure_rate": 0.05, "warning_count": 2}, "data_sufficiency": {"level": "OK"}}
        res = compare_snapshots(before, after)
        ok = (res["verdict"] == "IMPROVED" and res["block"] is False and res["warning"] is False
              and res["metrics"]["processing_time"]["verdict"] == "IMPROVED")
        return ok, res["line"]

    def t_compare_regressed_time() -> Tuple[bool, str]:
        before = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 10000.0,
                              "failure_rate": 0.1, "warning_count": 3}, "data_sufficiency": {"level": "OK"}}
        after = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 15000.0,
                             "failure_rate": 0.1, "warning_count": 3}, "data_sufficiency": {"level": "OK"}}
        res = compare_snapshots(before, after)
        ok = (res["verdict"] == "REGRESSED" and res["block"] is True and res["warning"] is True
              and res["block_code"] == "EFFECT_REGRESSION_BLOCK"
              and any("EFFECT_REGRESSION_BLOCK" in w for w in res["warnings"]))
        return ok, res["line"]

    def t_compare_regressed_fail_and_warn() -> Tuple[bool, str]:
        before = {"summary": {"receipts": 10, "e2e_timed": 5, "processing_time_median_ms": 10000.0,
                              "failure_rate": 0.0, "warning_count": 1}, "data_sufficiency": {"level": "OK"}}
        a1 = {"summary": {"receipts": 10, "e2e_timed": 5, "processing_time_median_ms": 10000.0,
                          "failure_rate": 0.2, "warning_count": 1}, "data_sufficiency": {"level": "OK"}}
        a2 = {"summary": {"receipts": 10, "e2e_timed": 5, "processing_time_median_ms": 10000.0,
                          "failure_rate": 0.0, "warning_count": 4}, "data_sufficiency": {"level": "OK"}}
        r1 = compare_snapshots(before, a1)
        r2 = compare_snapshots(before, a2)
        ok = (r1["verdict"] == "REGRESSED" and r2["verdict"] == "REGRESSED"
              and r1["metrics"]["failure_rate"]["verdict"] == "REGRESSED"
              and r2["metrics"]["warning_count"]["verdict"] == "REGRESSED")
        return ok, f"{r1['metrics']['failure_rate']['verdict']}/{r2['metrics']['warning_count']['verdict']}"

    def t_compare_unchanged() -> Tuple[bool, str]:
        before = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 10000.0,
                              "failure_rate": 0.1, "warning_count": 3}, "data_sufficiency": {"level": "OK"}}
        after = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 10300.0,
                             "failure_rate": 0.12, "warning_count": 3}, "data_sufficiency": {"level": "OK"}}
        res = compare_snapshots(before, after)
        ok = res["verdict"] == "UNCHANGED" and res["block"] is False
        return ok, res["line"]

    def t_compare_unknown() -> Tuple[bool, str]:
        before = {"summary": {"receipts": 20, "e2e_timed": 10, "processing_time_median_ms": 10000.0,
                              "failure_rate": 0.1, "warning_count": 3}, "data_sufficiency": {"level": "OK"}}
        after = build_time_map(runs_dir="/nonexistent-xyz", db_path="/nonexistent-xyz/queue.db", start_ts=0, end_ts=1)
        res = compare_snapshots(before, after)
        ok = res["verdict"] == "UNKNOWN" and res["block"] is False and res["warning"] is False
        return ok, res["line"]

    def t_readonly_db() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            fx = _selftest_fixture(Path(td))
            before = sha256_file(fx["db"])
            build_time_map(runs_dir=fx["runs"], db_path=fx["db"], start_ts=fx["start"], end_ts=fx["end"])
            after = sha256_file(fx["db"])
            con = _connect_ro(fx["db"])
            try:
                con.execute("INSERT INTO events(ts, ticket_id, detail, kind) VALUES (1,'x','y','z')")
                write_blocked = False
            except sqlite3.OperationalError:
                write_blocked = True
            finally:
                con.close()
            return before == after and write_blocked, f"db_same={before == after} write_blocked={write_blocked}"

    def t_rollback_env() -> Tuple[bool, str]:
        prev = os.environ.get(ROLLBACK_ENV)
        os.environ[ROLLBACK_ENV] = "0"
        try:
            skipped = is_rolled_back()
        finally:
            if prev is None:
                os.environ.pop(ROLLBACK_ENV, None)
            else:
                os.environ[ROLLBACK_ENV] = prev
        return skipped, f"{ROLLBACK_ENV}=0 -> rolled_back={skipped}"

    def t_warning_no_double_count() -> Tuple[bool, str]:
        d = {
            "verify": {"checks": [{"tool": "a", "warn": True}, {"tool": "b", "warn": False}]},
            "waste_guard": {"warn": True, "warn_count": 2, "warnings": ["w1", "w2"]},
            "perf": {"waste_guard": {"warn": True, "warn_count": 2, "warnings": ["w1", "w2"]}},
            "e2e": {"waste_guard": {"warn": True, "warn_count": 2, "warnings": ["w1", "w2"]}},
        }
        n = receipt_warning_count(d)
        return n == 3, f"count={n}"

    cases_spec = [
        ("percentile_linear", t_percentile),
        ("time_map_fixture", t_time_map_fixture),
        ("compare_improved", t_compare_improved),
        ("compare_regressed_time", t_compare_regressed_time),
        ("compare_regressed_fail_warn", t_compare_regressed_fail_and_warn),
        ("compare_unchanged", t_compare_unchanged),
        ("compare_unknown_insufficient", t_compare_unknown),
        ("readonly_db", t_readonly_db),
        ("rollback_env", t_rollback_env),
        ("warning_no_double_count", t_warning_no_double_count),
    ]
    for nm, fn in cases_spec:
        check(nm, fn)

    passed = sum(1 for c in cases if c["passed"])
    failed = len(cases) - passed
    summary = {
        "ok": failed == 0,
        "module": "flow_time_and_effect.py",
        "version": VERSION,
        "rollback_env": ROLLBACK_VALUE,
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "cases": cases,
    }
    return failed == 0, summary


# ────────────────────────────── CLI ──────────────────────────────

def _emit(obj: Any, out_path: Optional[str] = None) -> None:
    if out_path:
        atomic_write_json(Path(out_path), obj)
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _resolve_time_args(args: argparse.Namespace) -> Tuple[Optional[float], Optional[float], bool]:
    all_time = bool(getattr(args, "all", False))
    if all_time:
        return 0.0, time.time(), True
    end_ts: Optional[float] = None
    start_ts: Optional[float] = None
    if getattr(args, "end", None):
        end_ts = parse_iso_ts(args.end)
    elif getattr(args, "now", None):
        end_ts = parse_iso_ts(args.now)
    if getattr(args, "start", None):
        start_ts = parse_iso_ts(args.start)
    if end_ts is None:
        end_ts = time.time()
    if start_ts is None:
        hours = float(getattr(args, "hours", DEFAULT_WINDOW_HOURS))
        if hours <= 0:
            raise ValueError("--hours must be > 0")
        start_ts = end_ts - hours * 3600.0
    return start_ts, end_ts, False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="14번 실시간 소요시간 지도 + 30번 개선 효과 자동 판정 (읽기 전용 · 0원)"
    )
    parser.add_argument("--selftest", action="store_true", help="내장 양성/음성 시험 실행")
    parser.add_argument("--meta", action="store_true", help="4개 필수 패치 메타데이터 출력")
    parser.add_argument("--version", action="store_true", help="버전 출력")
    sub = parser.add_subparsers(dest="cmd")

    p_tm = sub.add_parser("time-map", help="14번: 영수증·queue.db로 단계별 소요시간 지도 + 느린 구간 Top3")
    p_tm.add_argument("--hours", type=float, default=DEFAULT_WINDOW_HOURS, help="최근 N시간 창(기본 24)")
    p_tm.add_argument("--start", default=None, help="창 시작 ISO 시각(선택)")
    p_tm.add_argument("--end", default=None, help="창 끝 ISO 시각(선택, 기본 지금)")
    p_tm.add_argument("--now", default=None, help="기준 시각 ISO(선택, --end 별칭)")
    p_tm.add_argument("--all", action="store_true", help="시간창 무시(전체)")
    p_tm.add_argument("--runs-dir", default=None, help="work_core_runs 폴더")
    p_tm.add_argument("--db", default=None, help="queue.db 경로(읽기 전용)")
    p_tm.add_argument("--state-dir", default=None, help="상태 폴더(기본 ~/.hermes/state)")
    p_tm.add_argument("--top", type=int, default=DEFAULT_TOP_N, help="느린 구간 Top N(기본 3)")
    p_tm.add_argument("--out", default=None, help="결과 JSON 저장 경로(선택)")

    p_cmp = sub.add_parser("compare", help="30번: 전후 스냅샷 비교 → IMPROVED/UNCHANGED/REGRESSED/UNKNOWN")
    p_cmp.add_argument("--before", required=True, help="패치 전 time-map 스냅샷 JSON")
    p_cmp.add_argument("--after", required=True, help="패치 후 time-map 스냅샷 JSON")
    p_cmp.add_argument("--time-regress-pct", type=float, default=DEFAULT_THRESHOLDS["time_regress_pct"])
    p_cmp.add_argument("--time-improve-pct", type=float, default=DEFAULT_THRESHOLDS["time_improve_pct"])
    p_cmp.add_argument("--fail-regress-pp", type=float, default=DEFAULT_THRESHOLDS["fail_regress_pp"])
    p_cmp.add_argument("--fail-improve-pp", type=float, default=DEFAULT_THRESHOLDS["fail_improve_pp"])
    p_cmp.add_argument("--warn-regress-abs", type=float, default=DEFAULT_THRESHOLDS["warn_regress_abs"])
    p_cmp.add_argument("--warn-improve-abs", type=float, default=DEFAULT_THRESHOLDS["warn_improve_abs"])
    p_cmp.add_argument("--min-time-abs-ms", type=float, default=DEFAULT_THRESHOLDS["min_time_abs_ms"])
    p_cmp.add_argument("--strict", action="store_true", help="REGRESSED면 rc=3 (악화 차단 게이트)")
    p_cmp.add_argument("--out", default=None, help="판정 JSON 저장 경로(선택)")

    p_st = sub.add_parser("status", help="롤백 상태·정본 파일 존재 확인")
    p_st.add_argument("--state-dir", default=None, help="상태 폴더(기본 ~/.hermes/state)")
    p_st.add_argument("--out", default=None, help="상태 JSON 저장 경로(선택)")

    args = parser.parse_args(argv)

    if args.version:
        print(json.dumps({"version": VERSION, "module": "flow_time_and_effect.py"}, ensure_ascii=False))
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

    if getattr(args, "state_dir", None):
        os.environ["FLOW_TIME_EFFECT_STATE_DIR"] = str(args.state_dir)

    if args.cmd == "status":
        _emit(status_report(), getattr(args, "out", None))
        return 0

    if args.cmd == "time-map":
        try:
            start_ts, end_ts, all_time = _resolve_time_args(args)
            res = build_time_map(
                runs_dir=args.runs_dir, db_path=args.db,
                start_ts=start_ts, end_ts=end_ts, top_n=args.top, all_time=all_time,
            )
        except (ValueError, OSError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(res, args.out)
        return 0

    if args.cmd == "compare":
        thresholds = {
            "time_regress_pct": args.time_regress_pct,
            "time_improve_pct": args.time_improve_pct,
            "fail_regress_pp": args.fail_regress_pp,
            "fail_improve_pp": args.fail_improve_pp,
            "warn_regress_abs": args.warn_regress_abs,
            "warn_improve_abs": args.warn_improve_abs,
            "min_time_abs_ms": args.min_time_abs_ms,
        }
        try:
            res = compare_files(args.before, args.after, thresholds=thresholds)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(res, args.out)
        if args.strict and res.get("verdict") == "REGRESSED":
            return 3
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
