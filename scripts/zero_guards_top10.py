#!/usr/bin/env python3
"""
zero_guards_top10.py — Standalone Python 3 stdlib-only TOP 10 Zero-Token Guard Pack (V1)

Implements the TOP 10 high-impact, 10-minute zero-token guards from:
  - ZERO_TOKEN_GAPS_50_요약_TOP10.md
  - ZERO_TOKEN_GAPS_50_B1_Z01_25.json
  - ZERO_TOKEN_GAPS_50_B2_Z26_50.json

Zero external packages. Zero new daemons. Zero network calls. Zero deletions.
All writes use fcntl.flock + atomic tempfile + os.replace.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import io
import json
import os
import random
import re
import sqlite3
import sys
import tarfile
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

VERSION = "1.0.0"
GLOBAL_ROLLBACK_ENV = "ZERO_GUARDS_TOP10_V1"

GUARD_META: Dict[str, Dict[str, str]] = {
    "Z17": {
        "rank": "1",
        "bundle": "1",
        "title_ko": "데이터 병합 시 행 수 급감(Silent Truncation) 차단기",
        "title_en": "Row Drop / Silent Truncation Guard",
        "rollback_env": "ROW_DROP_GUARD",
    },
    "Z31": {
        "rank": "2",
        "bundle": "2",
        "title_ko": "AI 요약본 내 숫자·날짜 원문 대비 환각 변조 대조기",
        "title_en": "Fact Number & Date Diff Guard",
        "rollback_env": "FACT_NUM_DIFF_GUARD",
    },
    "Z24": {
        "rank": "3",
        "bundle": "1",
        "title_ko": "무료 API 일일 쿼터 소진 속도(Burn Rate) 조기 경보",
        "title_en": "Daily Quota Burn Rate Guard",
        "rollback_env": "QUOTA_BURN_GUARD",
    },
    "Z03": {
        "rank": "4",
        "bundle": "1",
        "title_ko": "SQLite WAL 파일 무한 비대화 감시",
        "title_en": "SQLite WAL Bloat Guard",
        "rollback_env": "SQLITE_WAL_GUARD",
    },
    "Z27": {
        "rank": "5",
        "bundle": "2",
        "title_ko": "AI 출력 JSON 파싱 실패·잡말 혼입 자동 검증기",
        "title_en": "LLM JSON Validity Guard",
        "rollback_env": "LLM_JSON_GUARD",
    },
    "Z44": {
        "rank": "6",
        "bundle": "2",
        "title_ko": "장기 보관 압축 백업 샘플 실제 해제 무결성 검사",
        "title_en": "Archive Extract Integrity Guard",
        "rollback_env": "BACKUP_EXTRACT_GUARD",
    },
    "Z07": {
        "rank": "7",
        "bundle": "1",
        "title_ko": "장애 복구 직후 재시도 폭주(Retry Storm) 감지",
        "title_en": "Retry Storm Guard",
        "rollback_env": "RETRY_STORM_GUARD",
    },
    "Z01": {
        "rank": "8",
        "bundle": "1",
        "title_ko": "타임존 혼용으로 인한 자정 날짜 경계 누락 감시",
        "title_en": "Timezone Boundary Drift Guard",
        "rollback_env": "TZ_BOUNDARY_GUARD",
    },
    "Z29": {
        "rank": "9",
        "bundle": "2",
        "title_ko": "수집 본문 인코딩 깨짐(Mojibake) 및 로그인벽 필터",
        "title_en": "Mojibake & Login-Wall Filter",
        "rollback_env": "MOJIBAKE_WALL_GUARD",
    },
    "Z02": {
        "rank": "10",
        "bundle": "1",
        "title_ko": "소형 파일 폭증으로 인한 아이노드 고갈 사전 경보",
        "title_en": "Inode Exhaustion Guard",
        "rollback_env": "INODE_GUARD",
    },
}

GUARD_ORDER = ["Z17", "Z31", "Z24", "Z03", "Z27", "Z44", "Z07", "Z01", "Z29", "Z02"]


def _now_utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _is_disabled(guard_id: str) -> Optional[str]:
    """Return the rollback env var that disabled this guard, or None if active."""
    if os.environ.get(GLOBAL_ROLLBACK_ENV, "1") == "0":
        return f"{GLOBAL_ROLLBACK_ENV}=0"
    env_name = GUARD_META[guard_id]["rollback_env"]
    if os.environ.get(env_name, "1") == "0":
        return f"{env_name}=0"
    return None


def _result(
    guard_id: str,
    status: str,
    summary: str,
    metrics: Optional[Dict[str, Any]] = None,
    findings: Optional[List[Dict[str, Any]]] = None,
    excluded: Optional[List[str]] = None,
    action_flag: Optional[str] = None,
) -> Dict[str, Any]:
    meta = GUARD_META[guard_id]
    return {
        "id": guard_id,
        "rank": int(meta["rank"]),
        "bundle": int(meta["bundle"]),
        "title_ko": meta["title_ko"],
        "title_en": meta["title_en"],
        "rollback_env": f"{meta['rollback_env']}=0",
        "status": status,  # PASS | WARN | SKIPPED_FP | ROLLBACK
        "summary": summary,
        "action_flag": action_flag,
        "metrics": metrics or {},
        "findings": findings or [],
        "excluded": excluded or [],
        "checked_at": _now_utc_iso(),
    }


def atomic_write_json(target_path: str | Path, payload: Dict[str, Any]) -> Path:
    """Write structured JSON atomically with an exclusive fcntl.flock lock."""
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.parent / f".{path.name}.lock"

    serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                    tmp_fh.write(serialized)
                    tmp_fh.flush()
                    os.fsync(tmp_fh.fileno())
                os.replace(tmp_name, path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    return path


# ---------------------------------------------------------------------------
# Z17 — Row Drop / Silent Truncation Guard
# ---------------------------------------------------------------------------
def check_z17_row_drop(
    current_rows: int,
    current_cols: int,
    previous_rows: int,
    previous_cols: int = 0,
    drop_threshold: float = 0.30,
    calendar_tag: Optional[str] = None,
    date_iso: Optional[str] = None,
    is_reset_file: bool = False,
) -> Dict[str, Any]:
    """Block silent truncation when rows/cols drop >= 30% vs prior baseline."""
    guard_id = "Z17"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    # False-positive guard: monthly/yearly reset files & non-operating days
    tag_norm = (calendar_tag or "").strip().lower()
    is_first_of_period = False
    if date_iso:
        try:
            d = dt.date.fromisoformat(date_iso)
            is_first_of_period = (d.day == 1)
        except ValueError:
            pass

    if is_reset_file and (is_first_of_period or tag_norm in {"month_start", "year_start", "reset_expected"}):
        return _result(
            guard_id,
            "SKIPPED_FP",
            "Excluded by false_positive_guard: scheduled monthly/yearly reset file",
            metrics={"current_rows": current_rows, "previous_rows": previous_rows, "calendar_tag": tag_norm},
            excluded=["monthly_or_yearly_reset_file"],
            action_flag="ALLOW_REPLACE",
        )
    if tag_norm in {"holiday", "non_operating_day", "off_day", "weekend_closed"}:
        return _result(
            guard_id,
            "SKIPPED_FP",
            f"Excluded by false_positive_guard: non-operating calendar tag '{tag_norm}'",
            metrics={"current_rows": current_rows, "previous_rows": previous_rows, "calendar_tag": tag_norm},
            excluded=[f"calendar_tag:{tag_norm}"],
            action_flag="ALLOW_REPLACE",
        )

    row_drop_ratio = (previous_rows - current_rows) / previous_rows if previous_rows > 0 else 0.0
    col_drop_ratio = (previous_cols - current_cols) / previous_cols if previous_cols > 0 else 0.0

    metrics = {
        "current_rows": current_rows,
        "previous_rows": previous_rows,
        "row_drop_ratio": round(row_drop_ratio, 4),
        "current_cols": current_cols,
        "previous_cols": previous_cols,
        "col_drop_ratio": round(col_drop_ratio, 4),
        "drop_threshold": drop_threshold,
    }

    findings: List[Dict[str, Any]] = []
    if previous_rows > 0 and row_drop_ratio >= drop_threshold:
        findings.append({"type": "row_drop", "ratio": round(row_drop_ratio, 4), "from": previous_rows, "to": current_rows})
    if previous_cols > 0 and col_drop_ratio >= drop_threshold:
        findings.append({"type": "col_drop", "ratio": round(col_drop_ratio, 4), "from": previous_cols, "to": current_cols})

    if findings:
        return _result(
            guard_id,
            "WARN",
            f"Silent truncation suspected: row_drop={row_drop_ratio:.1%}, col_drop={col_drop_ratio:.1%}",
            metrics=metrics,
            findings=findings,
            action_flag="HOLD_REPLACE",
        )
    return _result(
        guard_id,
        "PASS",
        "Row/column counts within safe threshold",
        metrics=metrics,
        action_flag="ALLOW_REPLACE",
    )


# ---------------------------------------------------------------------------
# Z31 — Fact Number & Date Diff Guard
# ---------------------------------------------------------------------------
_KO_NUM_MAP: Dict[str, str] = {
    "일개월": "1개월",
    "이개월": "2개월",
    "삼개월": "3개월",
    "사개월": "4개월",
    "오개월": "5개월",
    "육개월": "6개월",
    "칠개월": "7개월",
    "팔개월": "8개월",
    "구개월": "9개월",
    "십개월": "10개월",
    "십이개월": "12개월",
    "한달": "1개월",
    "두달": "2개월",
    "석달": "3개월",
    "넉달": "4개월",
    "일년": "1년",
    "이년": "2년",
    "삼년": "3년",
    "십년": "10년",
    "백": "100",
    "천": "1000",
    "만": "10000",
}

_DATE_RE = re.compile(r"\b(\d{4}[-./]\d{1,2}[-./]\d{1,2})\b")
_PCT_RE = re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*%")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9_])")
_LIST_PREFIX_RE = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]\s+)")


def _normalize_korean_numerals(text: str) -> str:
    out = text
    for ko, num in _KO_NUM_MAP.items():
        if ko in out:
            out = out.replace(ko, num)
    return out


def _normalize_date(raw: str) -> str:
    parts = re.split(r"[-./]", raw)
    if len(parts) == 3:
        return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return raw


def _extract_fact_tokens(text: str, strip_list_numbers: bool = False) -> Tuple[List[str], List[float], List[str]]:
    work = _normalize_korean_numerals(text)
    if strip_list_numbers:
        work = _LIST_PREFIX_RE.sub("", work)

    dates = [_normalize_date(m.group(1)) for m in _DATE_RE.finditer(work)]
    work_no_dates = _DATE_RE.sub(" ", work)

    pcts = [float(m.group(1).replace(",", "")) for m in _PCT_RE.finditer(work_no_dates)]
    work_no_pcts = _PCT_RE.sub(" ", work_no_dates)

    nums = [float(m.group(1).replace(",", "")) for m in _NUM_RE.finditer(work_no_pcts)]
    return dates, nums, [f"{p}%" for p in pcts]


def _num_matches_source(val: float, source_vals: Sequence[float], rounding_tol: float) -> bool:
    for sv in source_vals:
        if sv == val:
            return True
        if rounding_tol > 0 and abs(val - sv) <= max(rounding_tol, abs(sv) * 0.01):
            return True
    return False


def check_z31_fact_num_diff(
    source_text: str,
    summary_text: str,
    rounding_tol: float = 0.5,
    ignore_list_numbers: bool = True,
) -> Dict[str, Any]:
    """Cross-check numbers, percentages, and dates in AI summary against source."""
    guard_id = "Z31"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    src_dates, src_nums, src_pcts_str = _extract_fact_tokens(source_text, strip_list_numbers=False)
    sum_dates, sum_nums, sum_pcts_str = _extract_fact_tokens(summary_text, strip_list_numbers=ignore_list_numbers)

    src_date_set = set(src_dates)
    src_pct_vals = [float(x[:-1]) for x in src_pcts_str]
    all_src_numeric = src_nums + src_pct_vals

    # Track false-positive exclusions applied
    excluded: List[str] = []
    if ignore_list_numbers and _LIST_PREFIX_RE.search(summary_text):
        excluded.append("list_paragraph_numbering")
    if any(ko in source_text for ko in _KO_NUM_MAP):
        excluded.append("korean_numeral_equivalence")

    mismatches: List[Dict[str, Any]] = []
    for d in sorted(set(sum_dates)):
        if d not in src_date_set:
            mismatches.append({"type": "date", "token": d})

    rounded_matches = 0
    for p_str in sum_pcts_str:
        pval = float(p_str[:-1])
        if pval in src_pct_vals:
            continue
        if _num_matches_source(pval, src_pct_vals, rounding_tol):
            rounded_matches += 1
        else:
            mismatches.append({"type": "percent", "token": p_str})

    for nv in sum_nums:
        if nv in all_src_numeric:
            continue
        if _num_matches_source(nv, all_src_numeric, rounding_tol):
            rounded_matches += 1
        else:
            mismatches.append({"type": "number", "token": str(nv)})

    if rounded_matches > 0:
        excluded.append(f"rounding_tolerance_matched:{rounded_matches}")

    total_checked = len(sum_dates) + len(sum_pcts_str) + len(sum_nums)
    metrics = {
        "total_summary_tokens": total_checked,
        "mismatch_count": len(mismatches),
        "mismatch_ratio": round(len(mismatches) / total_checked, 4) if total_checked else 0.0,
        "rounded_matches": rounded_matches,
        "rounding_tol": rounding_tol,
    }

    if mismatches:
        return _result(
            guard_id,
            "WARN",
            f"Found {len(mismatches)} unmatched numeric/date token(s) in summary",
            metrics=metrics,
            findings=mismatches,
            excluded=excluded,
            action_flag="NEEDS_REVIEW",
        )
    status = "SKIPPED_FP" if (excluded and rounded_matches > 0) or (excluded and "list_paragraph_numbering" in excluded and total_checked == 0) else "PASS"
    if status == "PASS" and excluded and not mismatches:
        # Normal pass with FP guards active (report excluded tags for audit)
        return _result(
            guard_id,
            "PASS",
            "All summary numbers/dates verified against source (with FP exclusions applied)",
            metrics=metrics,
            excluded=excluded,
            action_flag="ALLOW_PUBLISH",
        )
    return _result(
        guard_id,
        status,
        "No hallucinated numbers/dates detected",
        metrics=metrics,
        excluded=excluded,
        action_flag="ALLOW_PUBLISH",
    )


# ---------------------------------------------------------------------------
# Z24 — Daily Quota Burn Rate Guard
# ---------------------------------------------------------------------------
def check_z24_quota_burn(
    used_calls: int,
    daily_limit: int,
    elapsed_hours: float,
    hours_in_day: float = 24.0,
    manual_bulk: bool = False,
) -> Dict[str, Any]:
    """Predict daily quota exhaustion before midnight based on hourly burn rate."""
    guard_id = "Z24"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    # False-positive guard: insufficient sample (<1h) or manual bulk tag
    if manual_bulk:
        return _result(
            guard_id,
            "SKIPPED_FP",
            "Excluded by false_positive_guard: manual bulk request tag active",
            metrics={"used_calls": used_calls, "daily_limit": daily_limit, "elapsed_hours": elapsed_hours},
            excluded=["manual_bulk"],
            action_flag="NORMAL",
        )
    if elapsed_hours < 1.0:
        return _result(
            guard_id,
            "SKIPPED_FP",
            "Excluded by false_positive_guard: elapsed_hours < 1.0 (insufficient sample window)",
            metrics={"used_calls": used_calls, "daily_limit": daily_limit, "elapsed_hours": elapsed_hours},
            excluded=["elapsed_under_1h"],
            action_flag="NORMAL",
        )

    burn_rate = used_calls / elapsed_hours
    remaining_calls = max(0, daily_limit - used_calls)
    remaining_hours = max(0.0, hours_in_day - elapsed_hours)
    projected_total = burn_rate * hours_in_day
    hours_to_exhaust = (remaining_calls / burn_rate) if burn_rate > 0 else float("inf")
    will_exhaust = burn_rate > 0 and (hours_to_exhaust < remaining_hours or used_calls >= daily_limit)

    metrics = {
        "used_calls": used_calls,
        "daily_limit": daily_limit,
        "elapsed_hours": round(elapsed_hours, 2),
        "burn_rate_per_hour": round(burn_rate, 2),
        "projected_daily_total": round(projected_total, 1),
        "hours_to_exhaust": None if hours_to_exhaust == float("inf") else round(hours_to_exhaust, 2),
        "remaining_hours": round(remaining_hours, 2),
    }

    if will_exhaust:
        return _result(
            guard_id,
            "WARN",
            f"Quota exhaustion predicted before midnight (projected {projected_total:.0f}/{daily_limit})",
            metrics=metrics,
            findings=[{"type": "early_exhaustion", "hours_to_exhaust": metrics["hours_to_exhaust"]}],
            action_flag="THROTTLE_LOW_PRIORITY",
        )
    return _result(
        guard_id,
        "PASS",
        f"Quota burn rate sustainable (projected {projected_total:.0f}/{daily_limit})",
        metrics=metrics,
        action_flag="NORMAL",
    )


# ---------------------------------------------------------------------------
# Z03 — SQLite WAL Bloat Guard
# ---------------------------------------------------------------------------
def check_z03_sqlite_wal(
    db_path: str | Path,
    consecutive_hits: int = 0,
    ratio_threshold: float = 0.50,
    wal_mb_threshold: float = 200.0,
    required_consecutive: int = 2,
    bulk_lock_path: Optional[str | Path] = None,
    bulk_batch_active: bool = False,
) -> Dict[str, Any]:
    """Monitor SQLite WAL file bloat (>50% of DB or >200MB for 2 consecutive checks)."""
    guard_id = "Z03"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    lock_exists = bool(bulk_lock_path and Path(bulk_lock_path).exists())
    if bulk_batch_active or lock_exists:
        return _result(
            guard_id,
            "SKIPPED_FP",
            "Excluded by false_positive_guard: bulk batch lock window active",
            metrics={"bulk_lock_exists": lock_exists, "bulk_batch_active": bulk_batch_active},
            excluded=["bulk_batch_lock_active"],
            action_flag="DEFER_ALERT",
        )

    db_file = Path(db_path)
    wal_file = Path(f"{db_path}-wal")
    db_bytes = db_file.stat().st_size if db_file.exists() else 0
    wal_bytes = wal_file.stat().st_size if wal_file.exists() else 0
    wal_mb = wal_bytes / (1024 * 1024)
    ratio = (wal_bytes / db_bytes) if db_bytes > 0 else (1.0 if wal_bytes > 0 else 0.0)

    breached_now = (ratio >= ratio_threshold) or (wal_mb >= wal_mb_threshold)
    new_consecutive = (consecutive_hits + 1) if breached_now else 0

    metrics = {
        "db_bytes": db_bytes,
        "wal_bytes": wal_bytes,
        "wal_mb": round(wal_mb, 3),
        "wal_to_db_ratio": round(ratio, 4),
        "consecutive_hits": new_consecutive,
        "required_consecutive": required_consecutive,
    }

    if breached_now and new_consecutive >= required_consecutive:
        return _result(
            guard_id,
            "WARN",
            f"SQLite WAL bloat persists ({new_consecutive}x): ratio={ratio:.1%}, wal_mb={wal_mb:.2f}MB",
            metrics=metrics,
            findings=[{"type": "wal_bloat", "ratio": round(ratio, 4), "wal_mb": round(wal_mb, 3)}],
            action_flag="CHECK_READ_SESSIONS",
        )
    return _result(
        guard_id,
        "PASS",
        "SQLite WAL size within limits" if not breached_now else f"Single breach ({new_consecutive}/{required_consecutive}); monitoring",
        metrics=metrics,
        action_flag="OK",
    )


# ---------------------------------------------------------------------------
# Z27 — LLM JSON Validity Guard
# ---------------------------------------------------------------------------
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


def check_z27_llm_json(
    raw_output: str,
    expected_format: str = "json",
    retry_count: int = 0,
    max_retries: int = 2,
) -> Dict[str, Any]:
    """Strip code fences and extract JSON bounds before json.loads validation."""
    guard_id = "Z27"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    fmt = (expected_format or "json").strip().lower()
    if fmt != "json":
        return _result(
            guard_id,
            "SKIPPED_FP",
            f"Excluded by false_positive_guard: expected_format='{fmt}' (non-JSON task)",
            metrics={"expected_format": fmt},
            excluded=[f"expected_format:{fmt}"],
            action_flag="ALLOW_TEXT",
        )

    cleaned = raw_output.strip()
    extracted_via = "direct"

    # Attempt 1: direct parse
    parsed = None
    last_err = None
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        last_err = f"direct:{exc.msg}"

    # Attempt 2: strip markdown code fence
    if parsed is None:
        m = _CODE_FENCE_RE.search(cleaned)
        if m:
            try:
                parsed = json.loads(m.group(1).strip())
                extracted_via = "code_fence_stripped"
            except json.JSONDecodeError as exc:
                last_err = f"code_fence:{exc.msg}"

    # Attempt 3: extract outermost { ... } or [ ... ]
    if parsed is None:
        candidates: List[Tuple[str, str]] = []
        o_start, o_end = cleaned.find("{"), cleaned.rfind("}")
        if o_start != -1 and o_end > o_start:
            candidates.append(("braces", cleaned[o_start : o_end + 1]))
        a_start, a_end = cleaned.find("["), cleaned.rfind("]")
        if a_start != -1 and a_end > a_start:
            candidates.append(("brackets", cleaned[a_start : a_end + 1]))
        for label, slice_text in candidates:
            try:
                parsed = json.loads(slice_text)
                extracted_via = f"boundary_extracted_{label}"
                break
            except json.JSONDecodeError as exc:
                last_err = f"{label}:{exc.msg}"

    if parsed is not None:
        return _result(
            guard_id,
            "PASS",
            f"Valid JSON parsed ({extracted_via})",
            metrics={"extracted_via": extracted_via, "top_type": type(parsed).__name__, "retry_count": retry_count},
            action_flag="ACCEPT_JSON",
        )

    err_code = "JSON_PARSE_EXHAUSTED" if retry_count >= max_retries else "JSON_PARSE_FAIL"
    return _result(
        guard_id,
        "WARN",
        f"Failed to parse LLM JSON output ({err_code})",
        metrics={"error_code": err_code, "retry_count": retry_count, "max_retries": max_retries},
        findings=[{"type": err_code, "detail": last_err or "no_json_bounds"}],
        action_flag="STOP_RETRY" if retry_count >= max_retries else "RETRY_JSON_ONLY",
    )


# ---------------------------------------------------------------------------
# Z44 — Archive Extract Integrity Guard
# ---------------------------------------------------------------------------
def check_z44_backup_extract(
    archive_paths: Sequence[str | Path],
    sample_size: int = 3,
    seed: Optional[int] = None,
    marker_names: Sequence[str] = (),
) -> Dict[str, Any]:
    """In-memory test extraction of randomly sampled zip/tar archives (no disk write)."""
    guard_id = "Z44"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    marker_set = {m.lower() for m in marker_names}
    eligible: List[Path] = []
    excluded: List[str] = []

    for raw in archive_paths:
        p = Path(raw)
        name_l = p.name.lower()
        if name_l.endswith(".tmp") or name_l.endswith(".part"):
            excluded.append(f"in_progress:{p.name}")
            continue
        if name_l in marker_set or "empty_marker" in name_l or "marker_only" in name_l:
            excluded.append(f"empty_marker:{p.name}")
            continue
        eligible.append(p)

    if not eligible:
        return _result(
            guard_id,
            "SKIPPED_FP",
            "All candidate archives excluded by false_positive_guard (tmp/part/marker)",
            metrics={"eligible_count": 0, "excluded_count": len(excluded)},
            excluded=excluded,
            action_flag="NO_ACTION",
        )

    rng = random.Random(seed)
    chosen = eligible if len(eligible) <= sample_size else rng.sample(eligible, sample_size)
    findings: List[Dict[str, Any]] = []
    tested = 0

    for p in chosen:
        tested += 1
        try:
            name_l = p.name.lower()
            if name_l.endswith(".zip"):
                with zipfile.ZipFile(p, "r") as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")]
                    if not names:
                        findings.append({"archive": p.name, "error": "empty_archive"})
                        continue
                    bad = zf.testzip()
                    if bad is not None:
                        findings.append({"archive": p.name, "error": f"crc_mismatch:{bad}"})
                        continue
                    # Read member bytes in memory to verify decompression
                    for n in names:
                        zf.read(n)
            elif name_l.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
                with tarfile.open(p, "r:*") as tf:
                    members = [m for m in tf.getmembers() if m.isfile()]
                    if not members:
                        findings.append({"archive": p.name, "error": "empty_archive"})
                        continue
                    for m in members:
                        fh = tf.extractfile(m)
                        if fh is None:
                            findings.append({"archive": p.name, "error": f"unreadable:{m.name}"})
                            break
                        fh.read()
            else:
                findings.append({"archive": p.name, "error": "unsupported_format"})
        except Exception as exc:
            findings.append({"archive": p.name, "error": f"{type(exc).__name__}:{exc}"})

    metrics = {"eligible_count": len(eligible), "sampled_count": tested, "failed_count": len(findings)}
    if findings:
        return _result(
            guard_id,
            "WARN",
            f"Archive integrity check failed on {len(findings)}/{tested} sampled archive(s)",
            metrics=metrics,
            findings=findings,
            excluded=excluded,
            action_flag="QUARANTINE_BACKUP",
        )
    return _result(
        guard_id,
        "PASS",
        f"All {tested} sampled archive(s) passed in-memory extract test",
        metrics=metrics,
        excluded=excluded,
        action_flag="OK",
    )


# ---------------------------------------------------------------------------
# Z07 — Retry Storm Guard
# ---------------------------------------------------------------------------
def check_z07_retry_storm(
    events: Sequence[Dict[str, Any]],
    now_ts: Optional[float] = None,
    window_sec: float = 60.0,
    max_retries_in_window: int = 10,
    max_concurrent: int = 8,
) -> Dict[str, Any]:
    """Detect retry spikes in a 60s sliding window; skip first-time parallel & user-direct calls."""
    guard_id = "Z07"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    ref_ts = time.time() if now_ts is None else now_ts
    cutoff = ref_ts - window_sec

    retry_count = 0
    excluded_normal = 0
    excluded_user = 0
    active_retries = 0

    for ev in events:
        ts = float(ev.get("ts", 0.0))
        if ts < cutoff or ts > ref_ts:
            continue
        if ev.get("user_direct", False):
            excluded_user += 1
            continue
        if not ev.get("is_retry", False):
            excluded_normal += 1
            continue
        retry_count += 1
        if ev.get("in_flight", False):
            active_retries += 1

    excluded: List[str] = []
    if excluded_normal:
        excluded.append(f"non_retry_parallel:{excluded_normal}")
    if excluded_user:
        excluded.append(f"user_direct:{excluded_user}")

    metrics = {
        "window_sec": window_sec,
        "retry_count": retry_count,
        "active_retries": active_retries,
        "max_retries_in_window": max_retries_in_window,
        "max_concurrent": max_concurrent,
    }

    if retry_count > max_retries_in_window or active_retries > max_concurrent:
        return _result(
            guard_id,
            "WARN",
            f"Retry storm detected: {retry_count} retries ({active_retries} concurrent) in {window_sec:.0f}s",
            metrics=metrics,
            findings=[{"type": "retry_storm", "retry_count": retry_count, "active_retries": active_retries}],
            excluded=excluded,
            action_flag="ENABLE_JITTER_BACKOFF",
        )
    if retry_count == 0 and (excluded_normal > 0 or excluded_user > 0):
        return _result(
            guard_id,
            "SKIPPED_FP",
            "Excluded by false_positive_guard: only non-retry parallel or user-direct calls in window",
            metrics=metrics,
            excluded=excluded,
            action_flag="ALLOW",
        )
    return _result(
        guard_id,
        "PASS",
        f"Retry rate normal ({retry_count}/{max_retries_in_window} in {window_sec:.0f}s)",
        metrics=metrics,
        excluded=excluded,
        action_flag="ALLOW",
    )


# ---------------------------------------------------------------------------
# Z01 — Timezone Boundary Drift Guard
# ---------------------------------------------------------------------------
_NAIVE_NOW_RE = re.compile(r"\bdatetime\.now\s*\(\s*\)")
_MONOTONIC_RE = re.compile(r"\btime\.monotonic\s*\(")


def check_z01_tz_boundary(
    code_snippets: Sequence[Tuple[str, str]],
    daily_dates: Sequence[str] = (),
) -> Dict[str, Any]:
    """Scan code for naive datetime.now() and verify daily date-key continuity."""
    guard_id = "Z01"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    findings: List[Dict[str, Any]] = []
    excluded: List[str] = []

    for fname, content in code_snippets:
        for lineno, line in enumerate(content.splitlines(), start=1):
            if _MONOTONIC_RE.search(line):
                excluded.append(f"monotonic:{fname}:{lineno}")
                continue
            if _NAIVE_NOW_RE.search(line):
                if "tz=UTC" in line or "tz=utc" in line:
                    excluded.append(f"tz_utc_comment:{fname}:{lineno}")
                    continue
                findings.append({"type": "naive_datetime_now", "file": fname, "line": lineno})

    missing_dates: List[str] = []
    duplicate_dates: List[str] = []
    if daily_dates:
        parsed_dates: List[dt.date] = []
        seen: Dict[str, int] = {}
        for ds in daily_dates:
            seen[ds] = seen.get(ds, 0) + 1
            try:
                parsed_dates.append(dt.date.fromisoformat(ds))
            except ValueError:
                findings.append({"type": "invalid_date_key", "date": ds})
        duplicate_dates = sorted([k for k, v in seen.items() if v > 1])
        for dup in duplicate_dates:
            findings.append({"type": "duplicate_date_key", "date": dup})
        if parsed_dates:
            uniq = sorted(set(parsed_dates))
            cur = uniq[0]
            end = uniq[-1]
            uniq_set = set(uniq)
            while cur <= end:
                if cur not in uniq_set:
                    missing_dates.append(cur.isoformat())
                cur += dt.timedelta(days=1)
            for md in missing_dates:
                findings.append({"type": "missing_date_key", "date": md})

    metrics = {
        "files_scanned": len(code_snippets),
        "finding_count": len(findings),
        "missing_dates": len(missing_dates),
        "duplicate_dates": len(duplicate_dates),
    }

    if findings:
        return _result(
            guard_id,
            "WARN",
            f"Timezone/date-boundary issues found ({len(findings)})",
            metrics=metrics,
            findings=findings,
            excluded=excluded,
            action_flag="FIX_TZ_OR_DATE_GAP",
        )
    if excluded and not findings:
        return _result(
            guard_id,
            "PASS",
            "No naive TZ drift or date gaps (safe monotonic/tz=UTC patterns excluded)",
            metrics=metrics,
            excluded=excluded,
            action_flag="OK",
        )
    return _result(
        guard_id,
        "PASS",
        "No naive datetime.now() or date-key continuity issues found",
        metrics=metrics,
        action_flag="OK",
    )


# ---------------------------------------------------------------------------
# Z29 — Mojibake & Login-Wall Filter
# ---------------------------------------------------------------------------
_LOGIN_WALL_KEYWORDS = (
    "로그인",
    "로그인이 필요",
    "회원 전용",
    "구독 후",
    "sign in",
    "log in",
    "javascript is required",
    "enable javascript",
    "access denied",
)


def check_z29_mojibake_wall(
    text: str,
    doc_type: str = "article",
    fffd_ratio_limit: float = 0.01,
    normal_char_min_ratio: float = 0.60,
    min_article_len: int = 80,
) -> Dict[str, Any]:
    """Detect U+FFFD replacement chars, low readable-char ratio, and login-wall text."""
    guard_id = "Z29"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    stripped = text.strip()
    total_len = len(stripped)
    dtype = (doc_type or "article").strip().lower()

    # False-positive guard: short notices, code snippets, English-only technical docs
    if dtype in {"short_notice", "code_snippet"}:
        return _result(
            guard_id,
            "SKIPPED_FP",
            f"Excluded by false_positive_guard: doc_type='{dtype}'",
            metrics={"length": total_len, "doc_type": dtype},
            excluded=[f"doc_type:{dtype}"],
            action_flag="ALLOW_STORE",
        )
    if dtype == "article" and 0 < total_len < min_article_len and "\ufffd" not in stripped:
        low_check = stripped.lower()
        if not any(kw in low_check for kw in _LOGIN_WALL_KEYWORDS):
            return _result(
                guard_id,
                "SKIPPED_FP",
                "Excluded by false_positive_guard: short clean notice",
                metrics={"length": total_len},
                excluded=["short_notice_length"],
                action_flag="ALLOW_STORE",
            )

    if total_len == 0:
        return _result(
            guard_id,
            "WARN",
            "Empty collected content",
            metrics={"length": 0},
            findings=[{"type": "empty_body"}],
            action_flag="QUARANTINE_CONTENT",
        )

    fffd_count = stripped.count("\ufffd")
    fffd_ratio = fffd_count / total_len

    hangul = sum(1 for c in stripped if "\uac00" <= c <= "\ud7a3")
    ascii_alnum = sum(1 for c in stripped if ("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9"))
    whitespace = sum(1 for c in stripped if c.isspace())
    effective_len = max(1, total_len - whitespace)
    normal_ratio = (hangul + ascii_alnum) / effective_len

    low_text = stripped.lower()
    wall_hits = [kw for kw in _LOGIN_WALL_KEYWORDS if kw in low_text]

    findings: List[Dict[str, Any]] = []
    if fffd_ratio > fffd_ratio_limit:
        findings.append({"type": "mojibake_fffd", "ratio": round(fffd_ratio, 4), "count": fffd_count})
    if normal_ratio < normal_char_min_ratio and dtype != "english_tech":
        findings.append({"type": "low_normal_char_ratio", "ratio": round(normal_ratio, 4)})
    if len(wall_hits) >= 2 or (len(wall_hits) == 1 and total_len < 300):
        findings.append({"type": "login_wall_detected", "keywords": wall_hits})

    metrics = {
        "length": total_len,
        "fffd_ratio": round(fffd_ratio, 4),
        "normal_char_ratio": round(normal_ratio, 4),
        "login_wall_hits": len(wall_hits),
        "doc_type": dtype,
    }

    if findings:
        return _result(
            guard_id,
            "WARN",
            f"Bad collected content detected ({', '.join(f['type'] for f in findings)})",
            metrics=metrics,
            findings=findings,
            action_flag="QUARANTINE_CONTENT",
        )
    return _result(
        guard_id,
        "PASS",
        "Collected content passed encoding and login-wall checks",
        metrics=metrics,
        excluded=["english_tech_exempt"] if dtype == "english_tech" else [],
        action_flag="ALLOW_STORE",
    )


# ---------------------------------------------------------------------------
# Z02 — Inode Exhaustion Guard
# ---------------------------------------------------------------------------
def _top_dense_subdirs(root_dir: str | Path, top_n: int = 3) -> List[Dict[str, Any]]:
    counts: List[Tuple[int, str]] = []
    root = Path(root_dir)
    if not root.exists() or not root.is_dir():
        return []
    try:
        for entry in root.iterdir():
            if entry.is_dir():
                try:
                    c = sum(1 for _ in entry.rglob("*"))
                except OSError:
                    c = 0
                counts.append((c, entry.name))
    except OSError:
        return []
    counts.sort(reverse=True)
    return [{"dir": name, "entry_count": cnt} for cnt, name in counts[:top_n]]


def check_z02_inode(
    path: str | Path = "/",
    default_threshold: float = 0.75,
    special_threshold: float = 0.90,
    is_virtual_or_cache: bool = False,
    stat_override: Optional[Tuple[int, int]] = None,
) -> Dict[str, Any]:
    """Check inode usage via os.statvfs (or test override); 90% threshold for tmpfs/pkg cache."""
    guard_id = "Z02"
    disabled = _is_disabled(guard_id)
    if disabled:
        return _result(guard_id, "ROLLBACK", f"Disabled via {disabled}", action_flag="NO_OP")

    p_str = str(path)
    auto_special = any(tok in p_str.lower() for tok in ("/dev/shm", "/tmp", "cache", "tmpfs"))
    use_special = is_virtual_or_cache or auto_special
    threshold = special_threshold if use_special else default_threshold

    if stat_override is not None:
        total_inodes, free_inodes = stat_override
    else:
        st = os.statvfs(p_str)
        total_inodes = st.f_files
        free_inodes = st.f_favail

    used_inodes = max(0, total_inodes - free_inodes)
    usage_ratio = (used_inodes / total_inodes) if total_inodes > 0 else 0.0

    excluded = ["virtual_or_cache_90pct_threshold"] if use_special else []
    metrics = {
        "path": p_str,
        "total_inodes": total_inodes,
        "used_inodes": used_inodes,
        "free_inodes": free_inodes,
        "usage_ratio": round(usage_ratio, 4),
        "threshold": threshold,
    }

    if usage_ratio > threshold:
        dense = _top_dense_subdirs(p_str) if stat_override is None else []
        return _result(
            guard_id,
            "WARN",
            f"Inode usage {usage_ratio:.1%} exceeded threshold {threshold:.0%}",
            metrics=metrics,
            findings=[{"type": "inode_high", "usage_ratio": round(usage_ratio, 4), "top_dense_dirs": dense}],
            excluded=excluded,
            action_flag="SUMMARIZE_DENSE_DIRS",
        )
    status = "SKIPPED_FP" if (use_special and usage_ratio > default_threshold) else "PASS"
    msg = (
        f"Excluded by false_positive_guard: {usage_ratio:.1%} within {special_threshold:.0%} cache/virtual limit"
        if status == "SKIPPED_FP"
        else f"Inode usage healthy ({usage_ratio:.1%} <= {threshold:.0%})"
    )
    return _result(guard_id, status, msg, metrics=metrics, excluded=excluded, action_flag="OK")


# ---------------------------------------------------------------------------
# Complete --selftest Suite
# ---------------------------------------------------------------------------
def _set_env_temp(key: str, val: Optional[str]) -> Optional[str]:
    prev = os.environ.get(key)
    if val is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = val
    return prev


def run_selftest(report_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Run normal pass, anomaly detection, false-positive exclusion, and ENV=0 rollback for ALL 10 guards."""
    cases: List[Dict[str, Any]] = []

    def record(case_name: str, guard_id: str, ok: bool, detail: str) -> None:
        cases.append({"case": case_name, "guard": guard_id, "pass": bool(ok), "detail": detail})

    def test_rollback(guard_id: str, fn: Callable[[], Dict[str, Any]]) -> None:
        env_key = GUARD_META[guard_id]["rollback_env"]
        prev = _set_env_temp(env_key, "0")
        try:
            res = fn()
            record(f"{guard_id}_rollback", guard_id, res["status"] == "ROLLBACK" and env_key in res["summary"], res["status"])
        finally:
            _set_env_temp(env_key, prev)

    # Global rollback sanity check
    prev_g = _set_env_temp(GLOBAL_ROLLBACK_ENV, "0")
    try:
        rg = check_z17_row_drop(10, 5, 1000, 5)
        record("GLOBAL_rollback", "ALL", rg["status"] == "ROLLBACK" and GLOBAL_ROLLBACK_ENV in rg["summary"], rg["status"])
    finally:
        _set_env_temp(GLOBAL_ROLLBACK_ENV, prev_g)

    with tempfile.TemporaryDirectory(prefix="zguards_selftest_") as tmpdir:
        tmp = Path(tmpdir)

        # --- Z17 ---
        r = check_z17_row_drop(950, 10, 1000, 10)
        record("Z17_normal_pass", "Z17", r["status"] == "PASS", r["status"])
        r = check_z17_row_drop(5, 10, 1000, 10)
        record("Z17_anomaly_detect", "Z17", r["status"] == "WARN" and r["action_flag"] == "HOLD_REPLACE", r["status"])
        r = check_z17_row_drop(5, 10, 1000, 10, date_iso="2026-12-01", is_reset_file=True)
        record("Z17_fp_exclusion", "Z17", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z17", lambda: check_z17_row_drop(5, 10, 1000, 10))

        # --- Z31 ---
        src = "Revenue reached 1000 million won (12.5%) on 2026-12-20 over 삼개월."
        r = check_z31_fact_num_diff(src, "Revenue was 1000 million won (12.5%) on 2026-12-20.")
        record("Z31_normal_pass", "Z31", r["status"] == "PASS", r["status"])
        r = check_z31_fact_num_diff(src, "Revenue was 9999 million won (45.0%) on 2026-01-01.")
        record("Z31_anomaly_detect", "Z31", r["status"] == "WARN" and r["metrics"]["mismatch_count"] >= 2, r["status"])
        r = check_z31_fact_num_diff(src, "1. Period: 3개월\n2. Growth: 12.6%")
        record("Z31_fp_exclusion", "Z31", r["status"] in {"PASS", "SKIPPED_FP"} and r["metrics"]["mismatch_count"] == 0, f"{r['status']}:{r['excluded']}")
        test_rollback("Z31", lambda: check_z31_fact_num_diff(src, "Revenue was 9999."))

        # --- Z24 ---
        r = check_z24_quota_burn(200, 1000, elapsed_hours=12.0)
        record("Z24_normal_pass", "Z24", r["status"] == "PASS", r["status"])
        r = check_z24_quota_burn(600, 1000, elapsed_hours=6.0)
        record("Z24_anomaly_detect", "Z24", r["status"] == "WARN" and r["action_flag"] == "THROTTLE_LOW_PRIORITY", r["status"])
        r = check_z24_quota_burn(100, 1000, elapsed_hours=0.5)
        record("Z24_fp_exclusion", "Z24", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z24", lambda: check_z24_quota_burn(600, 1000, elapsed_hours=6.0))

        # --- Z03 ---
        db_file = tmp / "sample.db"
        wal_file = tmp / "sample.db-wal"
        conn = sqlite3.connect(str(db_file))
        conn.execute("CREATE TABLE t (x TEXT)")
        conn.execute("INSERT INTO t VALUES (?)", ("A" * 4096,))
        conn.commit()
        conn.close()
        wal_file.write_bytes(b"0" * 512)
        r = check_z03_sqlite_wal(db_file, consecutive_hits=0)
        record("Z03_normal_pass", "Z03", r["status"] == "PASS", r["status"])
        wal_file.write_bytes(b"0" * max(100_000, db_file.stat().st_size))
        r = check_z03_sqlite_wal(db_file, consecutive_hits=1)
        record("Z03_anomaly_detect", "Z03", r["status"] == "WARN", r["status"])
        lock_file = tmp / "bulk.lock"
        lock_file.write_text("active", encoding="utf-8")
        r = check_z03_sqlite_wal(db_file, consecutive_hits=1, bulk_lock_path=lock_file)
        record("Z03_fp_exclusion", "Z03", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z03", lambda: check_z03_sqlite_wal(db_file, consecutive_hits=1))

        # --- Z27 ---
        r = check_z27_llm_json('Here is the result:\n```json\n{"ok": true, "n": 1}\n```')
        record("Z27_normal_pass", "Z27", r["status"] == "PASS", r["status"])
        r = check_z27_llm_json("Sorry, I cannot produce valid output right now.", retry_count=2)
        record("Z27_anomaly_detect", "Z27", r["status"] == "WARN" and r["action_flag"] == "STOP_RETRY", r["status"])
        r = check_z27_llm_json("# Markdown Summary\nPlain prose here.", expected_format="markdown")
        record("Z27_fp_exclusion", "Z27", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z27", lambda: check_z27_llm_json("not json"))

        # --- Z44 ---
        good_zip = tmp / "backup_ok.zip"
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("data.txt", "hello world")
        bad_zip = tmp / "backup_corrupt.zip"
        bad_zip.write_bytes(b"NOT_A_REAL_ZIP_FILE_123456")
        tmp_zip = tmp / "backup_writing.zip.tmp"
        tmp_zip.write_bytes(b"PARTIAL")
        marker_zip = tmp / "empty_marker.zip"
        with zipfile.ZipFile(marker_zip, "w"):
            pass
        r = check_z44_backup_extract([good_zip], sample_size=1, seed=42)
        record("Z44_normal_pass", "Z44", r["status"] == "PASS", r["status"])
        r = check_z44_backup_extract([bad_zip], sample_size=1, seed=42)
        record("Z44_anomaly_detect", "Z44", r["status"] == "WARN", r["status"])
        r = check_z44_backup_extract([tmp_zip, marker_zip], sample_size=3, seed=42)
        record("Z44_fp_exclusion", "Z44", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z44", lambda: check_z44_backup_extract([bad_zip]))

        # --- Z07 ---
        base_t = 1_700_000_000.0
        r = check_z07_retry_storm([{"ts": base_t - 5, "is_retry": True}], now_ts=base_t)
        record("Z07_normal_pass", "Z07", r["status"] == "PASS", r["status"])
        storm_events = [{"ts": base_t - i, "is_retry": True, "in_flight": True} for i in range(12)]
        r = check_z07_retry_storm(storm_events, now_ts=base_t)
        record("Z07_anomaly_detect", "Z07", r["status"] == "WARN" and r["action_flag"] == "ENABLE_JITTER_BACKOFF", r["status"])
        fp_events = [{"ts": base_t - i, "is_retry": False, "user_direct": (i % 2 == 0)} for i in range(15)]
        r = check_z07_retry_storm(fp_events, now_ts=base_t)
        record("Z07_fp_exclusion", "Z07", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z07", lambda: check_z07_retry_storm(storm_events, now_ts=base_t))

        # --- Z01 ---
        ok_code = [("a.py", "now = datetime.now(tz=timezone.utc)\n")]
        bad_code = [("b.py", "x = datetime.now()\n")]
        fp_code = [("c.py", "t0 = time.monotonic()\nx = datetime.now()  # tz=UTC\n")]
        r = check_z01_tz_boundary(ok_code, daily_dates=["2026-12-01", "2026-12-02", "2026-12-03"])
        record("Z01_normal_pass", "Z01", r["status"] == "PASS", r["status"])
        r = check_z01_tz_boundary(bad_code, daily_dates=["2026-12-01", "2026-12-03", "2026-12-03"])
        record("Z01_anomaly_detect", "Z01", r["status"] == "WARN" and r["metrics"]["missing_dates"] == 1 and r["metrics"]["duplicate_dates"] == 1, r["status"])
        r = check_z01_tz_boundary(fp_code, daily_dates=["2026-12-01", "2026-12-02"])
        record("Z01_fp_exclusion", "Z01", r["status"] == "PASS" and len(r["excluded"]) == 2, f"{r['status']}:{len(r['excluded'])}")
        test_rollback("Z01", lambda: check_z01_tz_boundary(bad_code))

        # --- Z29 ---
        good_article = "이 문서는 정상적인 한국어 수집 본문입니다. 인코딩 오류가 전혀 없으며 충분한 길이의 테스트 기사 내용을 포함하고 있습니다. 모든 글자가 정상적으로 읽힙니다."
        bad_article = "깨진 문자 테스트 \ufffd\ufffd\ufffd\ufffd 로그인 로그인이 필요 구독 후 이용하세요 enable javascript"
        r = check_z29_mojibake_wall(good_article)
        record("Z29_normal_pass", "Z29", r["status"] == "PASS", r["status"])
        r = check_z29_mojibake_wall(bad_article)
        record("Z29_anomaly_detect", "Z29", r["status"] == "WARN", r["status"])
        r = check_z29_mojibake_wall("짧은 정상 공지입니다.", doc_type="short_notice")
        record("Z29_fp_exclusion", "Z29", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z29", lambda: check_z29_mojibake_wall(bad_article))

        # --- Z02 ---
        r = check_z02_inode("/data", stat_override=(1000, 600))
        record("Z02_normal_pass", "Z02", r["status"] == "PASS", r["status"])
        r = check_z02_inode("/data", stat_override=(1000, 150))
        record("Z02_anomaly_detect", "Z02", r["status"] == "WARN", r["status"])
        r = check_z02_inode("/var/cache/pkg", stat_override=(1000, 150), is_virtual_or_cache=True)
        record("Z02_fp_exclusion", "Z02", r["status"] == "SKIPPED_FP", r["status"])
        test_rollback("Z02", lambda: check_z02_inode("/data", stat_override=(1000, 150)))

        # Atomic JSON write with fcntl.flock verification
        out_json = Path(report_path) if report_path else (tmp / "selftest_report.json")
        passed = sum(1 for c in cases if c["pass"])
        total = len(cases)
        report = {
            "tool": "zero_guards_top10",
            "version": VERSION,
            "generated_at": _now_utc_iso(),
            "mode": "selftest",
            "guards_count": len(GUARD_ORDER),
            "total_cases": total,
            "passed_cases": passed,
            "failed_cases": total - passed,
            "all_pass": passed == total,
            "cases": cases,
        }
        written_path = atomic_write_json(out_json, report)
        # Re-read check
        reread = json.loads(written_path.read_text(encoding="utf-8"))
        assert reread["passed_cases"] == passed, "atomic_write_json readback mismatch"

    return report


# ---------------------------------------------------------------------------
# TOP ① Queue duplicate/stagnation diagnosis <-> kg.db hive_lessons (read-only)
# Opt-in: --diagnose-queue / rollback: ZERO_GUARDS_DIAG_V1=0
# ---------------------------------------------------------------------------
DIAG_ROLLBACK_ENV = "ZERO_GUARDS_DIAG_V1"
DIAG_ACTIVE_STATUSES = ("대기", "진행중", "보류")
DIAG_STALE_ACTIVE_SEC = 3600.0
DIAG_LESSON_LIMIT = 3
DIAG_LESSON_TEXT_MAX = 160
DIAG_UNKNOWN = "[미확인]"
_DIAG_TARGET_FILE_RE = re.compile(r"^\s*target_file\s*:\s*(.+?)\s*$", re.M)
_DIAG_WORD_RE = re.compile(r"[0-9a-zA-Z가-힣]{2,}")
_DIAG_STOP_WORDS = {
    "py", "js", "md", "sh", "db", "txt", "css", "html", "htm", "json", "yaml", "yml", "ts",
    "the", "and", "for", "with", "from", "this", "that", "none", "null",
}


def _diag_enabled() -> bool:
    """ZERO_GUARDS_DIAG_V1=0 => skip new diagnosis (existing behavior only)."""
    return os.environ.get(DIAG_ROLLBACK_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _diag_paths() -> Tuple[Path, Path, Path]:
    home = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    queue_db = Path(os.environ.get("ZERO_GUARDS_QUEUE_DB") or (home / "state" / "queue.db"))
    kg_db = Path(os.environ.get("ZERO_GUARDS_KG_DB") or (home / "data" / "kg.db"))
    ticket_base = Path(os.environ.get("ZERO_GUARDS_QUEUE_BASE") or (home / "local_queue" / "백로그_큐"))
    return queue_db, kg_db, ticket_base


def _diag_ro_connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect("file:%s?mode=ro" % str(db_path), uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    return con


def _diag_clean_text(value: Any, limit: int = DIAG_LESSON_TEXT_MAX) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def _diag_norm_title(title: Any) -> str:
    return re.sub(r"\s+", " ", str(title or "").strip().lower())


def _diag_epoch_iso(value: Any) -> str:
    try:
        return dt.datetime.fromtimestamp(float(value)).isoformat(timespec="seconds")
    except Exception:
        return ""


def _diag_parse_ts(value: Any) -> Optional[float]:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
        return parsed.timestamp()
    except Exception:
        return None


def _diag_ticket_target_files(base_dir: Path, filename: Any) -> Tuple[List[str], bool]:
    """Extract target_file values from ticket markdown frontmatter. Returns (files, readable)."""
    rel = str(filename or "").strip()
    if not rel:
        return [], False
    try:
        with open(base_dir / rel, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(8192)
    except OSError:
        return [], False
    match = _DIAG_TARGET_FILE_RE.search(head)
    if not match:
        return [], True
    raw = match.group(1).strip().strip('"').strip("'")
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    files: List[str] = []
    for piece in raw.split(","):
        value = piece.strip().strip('"').strip("'").strip()
        if not value or value.lower() in {"none", "null", "-"}:
            continue
        value = value.replace("\\", "/").rstrip("/")
        if value and value not in files:
            files.append(value)
    return files, True


def _diag_collect_queue(queue_db: Path, ticket_base: Path, now_ts: float) -> Dict[str, Any]:
    candidate_kinds = ("duplicate_title", "duplicate_target_file", "stale_active", "expired_lease")
    section: Dict[str, Any] = {
        "db_path": str(queue_db),
        "ticket_base": str(ticket_base),
        "readonly": True,
        "status": "ok",
        "error": "",
        "counts": {status: 0 for status in DIAG_ACTIVE_STATUSES},
        "total_active": 0,
        "candidate_counts": {kind: 0 for kind in candidate_kinds},
        "candidates": [],
        "ticket_files_unread": 0,
        "notes": [],
        "checked_at": dt.datetime.fromtimestamp(now_ts).isoformat(timespec="seconds"),
    }

    def _mark_unknown(reason: str) -> Dict[str, Any]:
        section["status"] = DIAG_UNKNOWN
        section["error"] = reason
        section["counts"] = {status: DIAG_UNKNOWN for status in DIAG_ACTIVE_STATUSES}
        section["total_active"] = DIAG_UNKNOWN
        section["candidate_counts"] = {kind: DIAG_UNKNOWN for kind in candidate_kinds}
        section["ticket_files_unread"] = DIAG_UNKNOWN
        return section

    if not queue_db.is_file():
        return _mark_unknown(f"queue.db 파일 없음: {queue_db}")
    try:
        con = _diag_ro_connect(queue_db)
        try:
            rows = con.execute(
                "SELECT id, folder, status, owner, claimed_by, priority, title, stage, tier, "
                "lease_until, resume_after, updated_at, filename FROM tickets "
                "WHERE status IN (?,?,?)",
                tuple(DIAG_ACTIVE_STATUSES),
            ).fetchall()
        finally:
            con.close()
    except Exception as exc:
        return _mark_unknown(f"queue.db 조회 실패: {type(exc).__name__}: {exc}")

    counts = {status: 0 for status in DIAG_ACTIVE_STATUSES}
    tickets: List[Dict[str, Any]] = []
    for row in rows:
        status = str(row["status"] or "")
        if status not in counts:
            continue
        counts[status] += 1
        target_files, readable = _diag_ticket_target_files(ticket_base, row["filename"])
        if not readable:
            section["ticket_files_unread"] += 1
        tickets.append(
            {
                "id": str(row["id"] or ""),
                "status": status,
                "title": str(row["title"] or ""),
                "claimed_by": str(row["claimed_by"] or ""),
                "owner": str(row["owner"] or ""),
                "priority": str(row["priority"] or ""),
                "stage": str(row["stage"] or ""),
                "tier": str(row["tier"] or ""),
                "lease_until": str(row["lease_until"] or ""),
                "updated_at": row["updated_at"],
                "filename": str(row["filename"] or ""),
                "target_files": target_files,
            }
        )
    section["counts"] = counts
    section["total_active"] = len(tickets)

    candidates: List[Dict[str, Any]] = []

    # ① duplicate title (normalized)
    title_groups: Dict[str, List[Dict[str, Any]]] = {}
    for ticket in tickets:
        key = _diag_norm_title(ticket["title"])
        if key:
            title_groups.setdefault(key, []).append(ticket)
    for key, group in sorted(title_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(group) < 2:
            continue
        files_union: List[str] = []
        for ticket in group:
            for path in ticket["target_files"]:
                if path not in files_union:
                    files_union.append(path)
        candidates.append(
            {
                "kind": "duplicate_title",
                "label": "중복 제목",
                "group_key": key,
                "title": group[0]["title"],
                "ticket_ids": [t["id"] for t in group],
                "tickets": [
                    {"id": t["id"], "status": t["status"], "title": t["title"], "claimed_by": t["claimed_by"]}
                    for t in group
                ],
                "target_files": files_union,
                "query_text": f"{group[0]['title']} 중복 제목",
            }
        )

    # ① duplicate target_file
    target_groups: Dict[str, List[Dict[str, Any]]] = {}
    for ticket in tickets:
        for path in ticket["target_files"]:
            key = path.strip().lower()
            if key:
                target_groups.setdefault(key, []).append(ticket)
    for key, group in sorted(target_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(group) < 2:
            continue
        seen_ids: List[str] = []
        for ticket in group:
            if ticket["id"] not in seen_ids:
                seen_ids.append(ticket["id"])
        if len(seen_ids) < 2:
            continue
        display_path = group[0]["target_files"][0] if group[0]["target_files"] else key
        for ticket in group:
            for path in ticket["target_files"]:
                if path.strip().lower() == key:
                    display_path = path
                    break
        files_union = []
        for ticket in group:
            for path in ticket["target_files"]:
                if path not in files_union:
                    files_union.append(path)
        titles_joined = " / ".join(dict.fromkeys(t["title"] for t in group if t["title"]))
        candidates.append(
            {
                "kind": "duplicate_target_file",
                "label": "동일 target_file",
                "target_file": display_path,
                "ticket_ids": seen_ids,
                "tickets": [
                    {"id": t["id"], "status": t["status"], "title": t["title"], "claimed_by": t["claimed_by"]}
                    for t in group
                ],
                "target_files": files_union,
                "query_text": f"{titles_joined} 중복 {os.path.basename(display_path)}",
            }
        )

    # ② long stagnation: 진행중 with no update >= 1h / expired lease
    for ticket in sorted(tickets, key=lambda t: str(t["id"])):
        if ticket["status"] == "진행중":
            try:
                idle_sec = float(now_ts) - float(ticket["updated_at"])
            except Exception:
                idle_sec = None
                note = f"updated_at 파싱 불가: {ticket['id']}"
                if note not in section["notes"]:
                    section["notes"].append(note)
            if idle_sec is not None and idle_sec >= DIAG_STALE_ACTIVE_SEC:
                candidates.append(
                    {
                        "kind": "stale_active",
                        "label": "장기 정체 진행중(1시간↑ 무갱신)",
                        "ticket_id": ticket["id"],
                        "status": ticket["status"],
                        "title": ticket["title"],
                        "claimed_by": ticket["claimed_by"],
                        "updated_at": _diag_epoch_iso(ticket["updated_at"]),
                        "idle_minutes": round(idle_sec / 60.0, 1),
                        "target_files": ticket["target_files"],
                        "query_text": f"{ticket['title']} 진행중 장기 정체 임대",
                    }
                )
        lease_raw = ticket["lease_until"].strip()
        if lease_raw:
            lease_ts = _diag_parse_ts(lease_raw)
            if lease_ts is None:
                note = f"lease_until 파싱 불가: {ticket['id']} ({lease_raw})"
                if note not in section["notes"]:
                    section["notes"].append(note)
            elif lease_ts < now_ts:
                candidates.append(
                    {
                        "kind": "expired_lease",
                        "label": "만료 임대",
                        "ticket_id": ticket["id"],
                        "status": ticket["status"],
                        "title": ticket["title"],
                        "claimed_by": ticket["claimed_by"],
                        "lease_until": lease_raw,
                        "expired_minutes": round((now_ts - lease_ts) / 60.0, 1),
                        "target_files": ticket["target_files"],
                        "query_text": f"{ticket['title']} 만료 임대 정체",
                    }
                )

    candidate_counts = {kind: 0 for kind in candidate_kinds}
    for candidate in candidates:
        candidate_counts[candidate["kind"]] = candidate_counts.get(candidate["kind"], 0) + 1
    section["candidate_counts"] = candidate_counts
    section["candidates"] = candidates
    return section


def _diag_load_matcher() -> Tuple[Optional[Any], str]:
    """Load existing lesson_reuse_0tok.match_lessons if available; else keyword fallback."""
    module_path = Path(__file__).resolve().parent / "lesson_reuse_0tok.py"
    if not module_path.is_file():
        return None, "match_lessons 없음 → 키워드 폴백"
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_zg_diag_lesson_reuse_0tok", str(module_path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        matcher = getattr(module, "match_lessons", None)
        if not callable(matcher):
            return None, "match_lessons 없음 → 키워드 폴백"
        flag_fn = getattr(module, "flag_enabled", None)
        if callable(flag_fn) and not flag_fn():
            return None, "LESSON_REUSE_0TOK=0 → 키워드 폴백"
        return module, "lesson_reuse_0tok.match_lessons"
    except Exception as exc:
        return None, f"match_lessons 로드 실패({type(exc).__name__}) → 키워드 폴백"


def _diag_format_lesson(row: Dict[str, Any], source: str) -> Dict[str, Any]:
    return {
        "id": int(row.get("id") or 0),
        "scope": str(row.get("scope") or ""),
        "score": row.get("score"),
        "symptom": _diag_clean_text(row.get("symptom")),
        "fix": _diag_clean_text(row.get("fix")),
        "source": source,
    }


def _diag_fallback_match(kg_db: Path, query: str, files: Sequence[str], limit: int = DIAG_LESSON_LIMIT) -> List[Dict[str, Any]]:
    """Keyword matching fallback when lesson_reuse_0tok.match_lessons is unavailable."""
    q_tokens = {
        word
        for word in _DIAG_WORD_RE.findall(str(query or "").lower())
        if word not in _DIAG_STOP_WORDS and not word.isdigit()
    }
    q_files = [
        os.path.basename(str(path).replace("\\", "/").rstrip("/")).lower()
        for path in (files or [])
        if str(path).strip()
    ]
    con = _diag_ro_connect(kg_db)
    try:
        rows = con.execute(
            "SELECT id, scope, symptom, fix, target_files, hits, archived, state, confidence, "
            "reuse_count, pinned FROM hive_lessons WHERE COALESCE(archived, 0) = 0"
        ).fetchall()
    finally:
        con.close()
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for row in rows:
        state = str(row["state"] or "active").strip().lower()
        if state in ("merged", "retired"):
            continue
        fix = str(row["fix"] or "").strip()
        if not fix or fix.startswith(("[후보]", "[미해결]")):
            continue
        symptom_low = str(row["symptom"] or "").lower()
        fix_low = fix.lower()[:4000]
        sym_hits = [tok for tok in q_tokens if tok in symptom_low]
        fix_hits = [tok for tok in q_tokens if tok not in sym_hits and tok in fix_low]
        files_low = str(row["target_files"] or "").lower()
        file_bonus = sum(6.0 for qf in q_files if qf and qf in files_low)
        if not sym_hits and not fix_hits and not file_bonus:
            continue
        score = 2.5 * len(sym_hits) + 0.5 * len(fix_hits) + file_bonus
        if score < 2.0:
            continue
        scored.append(
            (
                score,
                {
                    "id": row["id"],
                    "scope": row["scope"],
                    "symptom": row["symptom"],
                    "fix": row["fix"],
                    "score": round(score, 3),
                },
            )
        )
    scored.sort(key=lambda pair: (-pair[0], int(pair[1]["id"] or 0)))
    return [_diag_format_lesson(dict(item, score=score), "keyword_fallback") for score, item in scored[:limit]]


def _diag_attach_lessons(
    queue_section: Dict[str, Any],
    kg_db: Path,
    matcher_module: Optional[Any],
    match_mode: str,
) -> Dict[str, Any]:
    kg_info: Dict[str, Any] = {
        "db_path": str(kg_db),
        "readonly": True,
        "status": "ok",
        "error": "",
        "match_mode": match_mode,
    }
    if not kg_db.is_file():
        kg_info["status"] = DIAG_UNKNOWN
        kg_info["error"] = f"kg.db 파일 없음: {kg_db}"
    else:
        try:
            con = _diag_ro_connect(kg_db)
            try:
                con.execute("SELECT 1 FROM hive_lessons LIMIT 1").fetchone()
            finally:
                con.close()
        except Exception as exc:
            kg_info["status"] = DIAG_UNKNOWN
            kg_info["error"] = f"kg.db 조회 실패: {type(exc).__name__}: {exc}"

    candidates = queue_section.get("candidates") or []
    matched_fn = getattr(matcher_module, "match_lessons", None) if matcher_module is not None else None
    lesson_errors: List[str] = []
    if kg_info["status"] != "ok":
        for candidate in candidates:
            candidate["lessons"] = DIAG_UNKNOWN
    else:
        for candidate in candidates:
            query_text = str(candidate.get("query_text") or candidate.get("title") or "")
            files = candidate.get("target_files") or []
            try:
                if callable(matched_fn):
                    rows = matched_fn(kg_db, query_text=query_text, files=files, limit=DIAG_LESSON_LIMIT)
                    source = "lesson_reuse_0tok.match_lessons"
                else:
                    rows = _diag_fallback_match(kg_db, query_text, files, limit=DIAG_LESSON_LIMIT)
                    source = "keyword_fallback"
                candidate["lessons"] = [_diag_format_lesson(dict(row), source) for row in rows]
            except Exception as exc:
                candidate["lessons"] = DIAG_UNKNOWN
                lesson_errors.append(f"{candidate.get('kind')}:{type(exc).__name__}: {exc}")
    if lesson_errors:
        kg_info["error"] = "; ".join(lesson_errors[:3])
        kg_info["status"] = DIAG_UNKNOWN
        for candidate in candidates:
            if candidate.get("lessons") != DIAG_UNKNOWN:
                candidate["lessons"] = DIAG_UNKNOWN
    return kg_info


def run_queue_diagnosis(report_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Read-only TOP① diagnosis: queue duplicates/stagnation linked to kg.db hive_lessons."""
    if not _diag_enabled():
        payload = {
            "tool": "zero_guards_top10",
            "version": VERSION,
            "mode": "diagnose_queue",
            "generated_at": _now_utc_iso(),
            "status": "ROLLBACK",
            "rollback_env": f"{DIAG_ROLLBACK_ENV}=0",
            "skipped": True,
            "summary": f"Disabled via {DIAG_ROLLBACK_ENV}=0 (new diagnosis skipped)",
        }
        if report_path:
            atomic_write_json(report_path, payload)
        return payload

    now_ts = time.time()
    queue_db, kg_db, ticket_base = _diag_paths()
    queue_section = _diag_collect_queue(queue_db, ticket_base, now_ts)
    matcher_module, match_mode = _diag_load_matcher()
    kg_section = _diag_attach_lessons(queue_section, kg_db, matcher_module, match_mode)

    queue_ok = queue_section.get("status") == "ok"
    kg_ok = kg_section.get("status") == "ok"
    candidates = queue_section.get("candidates") or []

    if queue_ok and kg_ok:
        linked = sum(1 for c in candidates if isinstance(c.get("lessons"), list) and len(c.get("lessons")) > 0)
        unlinked = sum(1 for c in candidates if isinstance(c.get("lessons"), list) and len(c.get("lessons")) == 0)
        unknown = 0
        lesson_refs = sum(len(c.get("lessons") or []) for c in candidates if isinstance(c.get("lessons"), list))
        candidate_total: Any = len(candidates)
        by_kind: Any = dict(queue_section.get("candidate_counts") or {})
    elif queue_ok:
        linked = unlinked = lesson_refs = DIAG_UNKNOWN
        unknown = len(candidates)
        candidate_total = len(candidates)
        by_kind = dict(queue_section.get("candidate_counts") or {})
    else:
        linked = unlinked = lesson_refs = unknown = DIAG_UNKNOWN
        candidate_total = DIAG_UNKNOWN
        by_kind = {kind: DIAG_UNKNOWN for kind in ("duplicate_title", "duplicate_target_file", "stale_active", "expired_lease")}

    payload = {
        "tool": "zero_guards_top10",
        "version": VERSION,
        "generated_at": _now_utc_iso(),
        "mode": "diagnose_queue",
        "rollback_env": f"{DIAG_ROLLBACK_ENV}=0",
        "status": "OK" if (queue_ok and kg_ok) else "PARTIAL",
        "summary": {
            "queue_counts": dict(queue_section.get("counts") or {}),
            "active_total": queue_section.get("total_active", DIAG_UNKNOWN),
            "candidate_total": candidate_total,
            "candidate_by_kind": by_kind,
            "lessons_linked_candidates": linked,
            "lessons_unlinked_candidates": unlinked,
            "lessons_unknown_candidates": unknown,
            "lessons_total_refs": lesson_refs,
            "lesson_match_mode": match_mode if kg_ok else DIAG_UNKNOWN,
            "ticket_files_unread": queue_section.get("ticket_files_unread", DIAG_UNKNOWN),
        },
        "sources": {
            "queue_db": {
                "path": queue_section.get("db_path"),
                "readonly": True,
                "status": queue_section.get("status"),
                "error": queue_section.get("error", ""),
                "checked_at": queue_section.get("checked_at"),
            },
            "kg_db": {
                "path": kg_section.get("db_path"),
                "readonly": True,
                "status": kg_section.get("status"),
                "error": kg_section.get("error", ""),
                "match_mode": match_mode,
            },
        },
        "queue": queue_section,
        "notes": list(queue_section.get("notes") or []),
    }
    if report_path:
        atomic_write_json(report_path, payload)
    return payload


# ══════════════ 270102 D34: 검사(③) 5종 통합 점검 (옵트인·읽기 전용·0토큰) ══════════════
#  ① 개인·아내 공부앱 분리 불변식 (life_rhythm_core ↔ study_wife_core)
#  ② 중복 신설·신규 코어·보호 파일 변경 사전 검사 (protected_core_hashes·parts_index·policy_gate --reuse-check 재사용)
#  ③ 변경분·영향 의존성(kg.db hive_deps) 우선 검사 범위
#  ④ kg.db 누적 실패 교훈 → 회귀 검사 연결 (lesson_reuse_0tok·wake_cooldown_guard_0tok 재사용)
#  ⑤ 미실행/실패/통과 상태 분리 (policy_gate_verdict·truth_state_audit 재사용)
# 롤백(1초): ZERO_GUARDS_D34_INSPECT_V1=0 → 검사 없이 ROLLBACK 반환(기존 CLI 동작 불변).
D34_ROLLBACK_ENV = "ZERO_GUARDS_D34_INSPECT_V1"
D34_UNKNOWN = "[미확인]"


def _d34_enabled() -> bool:
    return str(os.environ.get(D34_ROLLBACK_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _d34_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")).expanduser()


def _d34_read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _d34_sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _d34_scan_tokens(paths, tokens, max_hits=10):
    hits = []
    scanned = 0
    for p in paths:
        try:
            txt = Path(p).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        for i, ln in enumerate(txt.splitlines(), 1):
            for tok in tokens:
                if tok and tok in ln:
                    hits.append({"file": str(p), "line": i, "token": tok, "text": ln.strip()[:120]})
                    break
            if len(hits) >= max_hits:
                return scanned, hits
    return scanned, hits


def _d34_recent_modified(home: Path, minutes: int = 60, limit: int = 30):
    sd = home / "scripts"
    cutoff = time.time() - minutes * 60
    out = []
    try:
        for pp in sd.glob("*.py"):
            try:
                if pp.is_file() and pp.stat().st_mtime >= cutoff:
                    out.append((pp.stat().st_mtime, pp))
            except OSError:
                continue
    except OSError:
        return []
    out.sort(reverse=True)
    return [str(pp) for _m, pp in out[:limit]]


def _d34_study_separation(home: Path) -> Dict[str, Any]:
    """③-1 개인(지우)·아내 공부앱 분리 불변식: 두 코어가 서로의 앱·데이터를 참조하지 않는다."""
    dash = home / "services" / "runtime" / "dashboard"
    life = _d34_read_json(home / "state" / "life_rhythm_core.json", None)
    wife = _d34_read_json(home / "state" / "study_wife_core.json", None)
    out: Dict[str, Any] = {"id": "D34-1", "title": "개인·아내 공부앱 분리 불변식", "status": "OK", "violations": [], "notes": []}
    if not isinstance(life, dict) or not isinstance(wife, dict):
        out["status"] = "PARTIAL"
        out["notes"].append("코어 정의 파일 누락: " + ", ".join(n for n, ok in (("life_rhythm_core.json", isinstance(life, dict)), ("study_wife_core.json", isinstance(wife, dict))) if not ok))
        return out
    # 코어 규칙 자체가 어긋나면 위반
    if str(life.get("owner") or "") != "jiwoo_only":
        out["violations"].append({"kind": "life_core_owner_mismatch", "value": life.get("owner")})
    if str(wife.get("owner") or "") != "wife_only":
        out["violations"].append({"kind": "wife_core_owner_mismatch", "value": wife.get("owner")})
    forbidden = [str(x) for x in (life.get("forbidden_links") or []) if str(x).strip()]
    personal_apps = [str(x) for x in (life.get("linked_apps") or []) if str(x).strip()]
    personal_files = []
    for rel in personal_apps + ["/life.html"]:
        fp = dash / rel.lstrip("/")
        if fp.is_file() and fp not in personal_files:
            personal_files.append(fp)
    _scanned, hits = _d34_scan_tokens(personal_files, forbidden)
    for h in hits:
        out["violations"].append({"kind": "personal_app_links_wife_study", "file": h["file"], "line": h["line"], "token": h["token"], "text": h["text"]})
    isolated = [str(x) for x in (wife.get("isolated_from") or []) if str(x).strip()]
    study_files = []
    sh = dash / "study.html"
    if sh.is_file():
        study_files.append(sh)
    sv2 = dash / "study-v2"
    if sv2.is_dir():
        cnt = 0
        for dirpath, dirnames, filenames in os.walk(sv2):
            dirnames[:] = sorted(d for d in dirnames if d not in ("backups", "__pycache__", "node_modules"))
            for fn in sorted(filenames):
                if fn.endswith((".html", ".js")) and ".bak" not in fn:
                    study_files.append(Path(dirpath) / fn)
                    cnt += 1
                    if cnt >= 250:
                        break
            if cnt >= 250:
                out["notes"].append("study-v2 파일 250개까지만 검사(나머지 생략)")
                break
    scanned2, hits2 = _d34_scan_tokens(study_files, isolated)
    for h in hits2:
        out["violations"].append({"kind": "study_app_links_personal_core", "file": h["file"], "line": h["line"], "token": h["token"], "text": h["text"]})
    # 화면 최상단 파일의 코레일 원문 노출(정리용 .replace 줄·주석 제외)
    for fp in (dash / "study.html", sv2 / "index.html"):
        if not fp.is_file():
            continue
        for i, ln in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if ("코레일" in ln or "KORAIL" in ln.upper()) and ".replace(" not in ln and not ln.strip().startswith(("//", "/*")):
                out["violations"].append({"kind": "study_korail_visible", "file": str(fp), "line": i, "text": ln.strip()[:120]})
    out["checked"] = {"personal_files": len(personal_files), "study_files": scanned2,
                      "forbidden_links": forbidden, "isolated_from": isolated}
    out["status"] = "VIOLATION" if out["violations"] else "OK"
    return out


def _d34_prechange(home: Path, files: Sequence[str] | None) -> Dict[str, Any]:
    """③-2 중복 신설·신규 코어·보호 파일 변경 사전 검사(읽기 전용)."""
    out: Dict[str, Any] = {"id": "D34-2", "title": "중복 신설·신규 코어·보호 파일 변경 사전 검사", "status": "OK", "violations": [], "warnings": [], "checked": []}
    raw = [str(f or "").strip().strip("`'\"") for f in (files or []) if str(f or "").strip()]
    if not raw:
        raw = _d34_recent_modified(home)
        out["source"] = "recent_modified_60m"
    else:
        out["source"] = "explicit_files"
    targets = []
    for s in raw:
        p = Path(s)
        if not p.is_absolute():
            for base in (home / "scripts", home / "services" / "runtime" / "dashboard", home):
                c = base / s
                if c.exists():
                    p = c
                    break
        targets.append(p)
    prot = _d34_read_json(home / "protected_core_hashes.json", {}) or {}
    parts = _d34_read_json(home / "state" / "parts_index.json", {}) or {}
    known = {str(e.get("n") or "") for e in (parts.get("entries") or []) if isinstance(e, dict)} if isinstance(parts, dict) else set()
    for p in targets:
        p = Path(p)
        rec: Dict[str, Any] = {"file": str(p), "exists": p.is_file()}
        if p.is_file():
            cur = _d34_sha256(p)
            rec["sha256_12"] = cur[:12]
            try:
                abs_s = str(p.resolve())
            except Exception:
                abs_s = str(p)
            if abs_s in prot:
                exp = str(prot[abs_s] or "")
                rec["protected"] = True
                if cur != exp:
                    out["violations"].append({"kind": "protected_core_changed", "file": abs_s,
                                              "expected_sha12": exp[:12], "current_sha12": cur[:12]})
                else:
                    rec["protected_hash_match"] = True
            low = p.name.lower()
            if re.search(r"(gate|guard|core)", low) and p.suffix in (".py", ".sh"):
                if known and p.name not in known:
                    out["warnings"].append({"kind": "new_core_or_gate_unregistered", "file": p.name,
                                            "hint": "부품 도감(state/parts_index.json)에 없음 — 기존 정본 재사용 확인"})
                elif not known:
                    out["warnings"].append({"kind": "parts_index_unknown", "file": p.name})
        else:
            if re.search(r"(gate|guard|core)", p.name.lower()):
                out["warnings"].append({"kind": "new_file_gate_guard_core", "file": str(p)})
        out["checked"].append(rec)
    names = [Path(str(x)).name for x in targets if Path(str(x)).suffix in (".py", ".sh")]
    if names:
        pg = home / "scripts" / "policy_gate.py"
        if pg.is_file():
            try:
                import subprocess
                r = subprocess.run([sys.executable, str(pg), "--reuse-check"] + names[:12], capture_output=True, text=True, timeout=15)
                for ln in (r.stdout or "").splitlines():
                    ln = ln.strip()
                    if ln.startswith("WARN:"):
                        out["warnings"].append({"kind": "duplicate_suspect", "detail": ln[:200]})
                out["reuse_check"] = "ran"
            except Exception as exc:
                out["warnings"].append({"kind": "reuse_check_failed", "detail": str(exc)[:120]})
        else:
            out["warnings"].append({"kind": "policy_gate_missing"})
    out["status"] = "VIOLATION" if out["violations"] else ("WARN" if out["warnings"] else "OK")
    return out


def _d34_priority_scope(home: Path, files: Sequence[str] | None) -> Dict[str, Any]:
    """③-3 변경분 + kg.db hive_deps 역참조(영향 의존성) 우선 검사 범위."""
    out: Dict[str, Any] = {"id": "D34-3", "title": "변경분·영향 의존성(hive_deps) 우선 검사 범위", "status": "OK", "changed": [], "dependents": [], "ordered_scope": [], "notes": []}
    changed = [str(f or "").strip().strip("`'\"") for f in (files or []) if str(f or "").strip()]
    if not changed:
        out["status"] = "PARTIAL"
        out["notes"].append("변경 파일 미지정 — 우선순위 계산 불가(전체 검사 필요)")
        return out
    out["changed"] = changed
    kg = Path(os.environ.get("ZERO_GUARDS_KG_DB") or (home / "data" / "kg.db"))
    if not kg.is_file():
        out["status"] = "PARTIAL"
        out["dependents"] = D34_UNKNOWN
        out["notes"].append("kg.db 없음: %s" % kg)
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % kg, uri=True, timeout=1.0)
        try:
            rows = con.execute("SELECT file_path, imports_json FROM hive_deps").fetchall()
        finally:
            con.close()
    except Exception as exc:
        out["status"] = "PARTIAL"
        out["dependents"] = D34_UNKNOWN
        out["notes"].append("hive_deps 조회 실패: " + str(exc)[:120])
        return out
    deps = {}
    for fp, ij in rows:
        try:
            imps = json.loads(ij)
        except Exception:
            continue
        if isinstance(imps, list):
            deps[str(fp)] = [str(x) for x in imps if isinstance(x, str)]

    def _dependents_of(stems):
        found = []
        for fp, imps in deps.items():
            if any(st in imps for st in stems) and fp not in found:
                found.append(fp)
        return sorted(found)

    stems = {Path(c).stem for c in changed}
    direct = _dependents_of(stems)
    order = list(direct)
    layer = list(direct)
    known_stems = set(stems) | {Path(c).name for c in changed}
    depth = 1
    while layer and depth < 3:
        layer_stems = {Path(x).stem for x in layer} - known_stems
        nxt = [x for x in _dependents_of(layer_stems) if x not in order] if layer_stems else []
        if not nxt:
            break
        order.extend(nxt)
        known_stems |= {Path(x).stem for x in layer}
        layer = nxt
        depth += 1
    out["dependents"] = order
    out["ordered_scope"] = list(changed) + order
    out["depths"] = {"direct": len(direct), "total": len(order), "max_depth": depth}
    out["hive_deps_rows"] = len(deps)
    return out


def _d34_lesson_regression(home: Path) -> Dict[str, Any]:
    """③-4 kg.db 누적 실패 교훈 → 회귀 검사 연결(lesson_reuse_0tok·wake_cooldown_guard_0tok 재사용)."""
    out: Dict[str, Any] = {"id": "D34-4", "title": "kg.db 누적 실패 교훈 → 회귀 검사 연결", "status": "OK", "checks": [], "notes": []}
    kg = Path(os.environ.get("ZERO_GUARDS_KG_DB") or (home / "data" / "kg.db"))
    alerts = home / "state" / "scan_meta_alerts.json"
    lr = home / "scripts" / "lesson_reuse_0tok.py"
    if not kg.is_file() or not lr.is_file():
        out["status"] = "PARTIAL"
        out["notes"].append("kg.db 또는 lesson_reuse_0tok.py 없음")
        return out
    import importlib.util as _ilu
    try:
        spec = _ilu.spec_from_file_location("_d34_lr", str(lr))
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        pats = mod.extract_repeat_patterns(kg, scopes=("r80_meta",), min_rows=1, limit=50)
    except Exception as exc:
        out["status"] = "PARTIAL"
        out["notes"].append("lesson_reuse_0tok 실패: " + str(exc)[:120])
        return out
    checkable = [p for p in pats if p.get("checkable")]
    failed = passed = unknown = 0
    for p in checkable:
        try:
            r = mod.check_pattern(p["pattern"], alerts_path=alerts if alerts.is_file() else None)
        except Exception as exc:
            r = {"ok": False, "error": str(exc)[:120], "rc": 2}
        rc = int(r.get("rc") or 0)
        if not r.get("ok") and rc == 2:
            unknown += 1
            st = "UNKNOWN"
        elif rc == 1:
            failed += 1
            st = "FAIL"
        else:
            passed += 1
            st = "PASS"
        out["checks"].append({"pattern": p["pattern"], "rows": p.get("rows"), "hits_total": p.get("hits"),
                              "state": st, "matches": (r.get("matches") or [])[:3]})
    out["summary"] = {"patterns_total": len(pats), "checkable": len(checkable), "pass": passed, "fail": failed, "unknown": unknown}
    wg = home / "scripts" / "wake_cooldown_guard_0tok.py"
    if wg.is_file():
        try:
            spec2 = _ilu.spec_from_file_location("_d34_wg", str(wg))
            wmod = _ilu.module_from_spec(spec2)
            spec2.loader.exec_module(wmod)
            smoke = wmod.run_kgdb_smoke(kg, expected_rows=int(os.environ.get("D34_WAKE_EXPECT_ROWS", "30")))
            out["wake_fail_lessons"] = {"rows": smoke.get("rows"), "expected_rows": smoke.get("expected_rows"),
                                        "distribution_ko": smoke.get("distribution_ko"),
                                        "fallback_count": smoke.get("fallback_count"), "db_unchanged": smoke.get("db_unchanged")}
        except Exception as exc:
            out["wake_fail_lessons"] = D34_UNKNOWN
            out["notes"].append("wake_cooldown_guard smoke 실패: " + str(exc)[:120])
    if failed or unknown:
        out["status"] = "VIOLATION" if failed else "WARN"
    return out


def _d34_verify_states(home: Path) -> Dict[str, Any]:
    """③-5 미실행·실패·통과 상태 분리(정책 게이트 판정·진실 상태 감사 재사용)."""
    out: Dict[str, Any] = {"id": "D34-5", "title": "미실행·실패·통과 상태 분리", "status": "OK", "sections": {}, "notes": []}
    pg = _d34_read_json(home / "state" / "policy_gate_verdict.json", None)
    if not isinstance(pg, dict):
        out["sections"]["policy_gate"] = {"state": "NOT_RUN", "reason": "판정 파일 없음"}
    else:
        age = max(0.0, time.time() - float(pg.get("ts") or 0))
        for k, v in (pg.get("sections") or {}).items():
            tok = str(v or "").strip().lower()
            if tok in ("ok", "pass"):
                st = "PASS"
            elif tok in ("fail", "failed", "error"):
                st = "FAIL"
            elif tok in ("skip", "skipped", "missing", ""):
                st = "NOT_RUN"
            else:
                st = "UNKNOWN"
            out["sections"]["policy_gate." + k] = {"state": st, "raw": tok}
        out["policy_gate_age_s"] = round(age, 1)
        if age > 7200:
            out["notes"].append("policy_gate 판정이 2시간 넘게 오래됨 — 새 실행 필요")
            out["stale"] = True
    ts = _d34_read_json(home / "state" / "truth_state_audit.json", None)
    if isinstance(ts, dict):
        tally = ts.get("tally") or {}
        out["sections"]["truth_state"] = {"state": str(ts.get("verdict") or "UNKNOWN"), "tally": tally,
                                          "false_success_count": ts.get("false_success_count")}
        if int(ts.get("false_success_count") or 0) > 0:
            out["sections"]["truth_state"]["state"] = "FAIL"
    states = [str(s.get("state")) for s in out["sections"].values()]
    if any(x in ("FAIL", "VIOLATION") for x in states):
        out["verdict"] = "FAIL"
    elif out.get("stale") or any(x in ("NOT_RUN", "UNKNOWN") for x in states):
        out["verdict"] = "NOT_RUN"
    else:
        out["verdict"] = "PASS"
    return out


def run_gate_d34_inspection(files: Sequence[str] | None = None, report_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """③ 검사 5종 통합 점검(읽기 전용). ZERO_GUARDS_D34_INSPECT_V1=0 이면 ROLLBACK."""
    if not _d34_enabled():
        payload = {"tool": "zero_guards_top10", "version": VERSION, "mode": "inspect_gate_d34",
                   "generated_at": _now_utc_iso(), "status": "ROLLBACK", "rollback_env": f"{D34_ROLLBACK_ENV}=0",
                   "skipped": True, "summary": f"Disabled via {D34_ROLLBACK_ENV}=0"}
        if report_path:
            atomic_write_json(report_path, payload)
        return payload
    home = _d34_home()
    explicit = [str(f) for f in (files or []) if str(f or "").strip()]
    targets: Any = explicit if explicit else _d34_recent_modified(home)
    checks = {
        "study_separation": _d34_study_separation(home),
        "prechange": _d34_prechange(home, targets),
        "priority_scope": _d34_priority_scope(home, targets),
        "lesson_regression": _d34_lesson_regression(home),
        "verify_states": _d34_verify_states(home),
    }
    statuses = {k: str((v or {}).get("status") or v.get("verdict") or "UNKNOWN") for k, v in checks.items()}
    # 기존 큐 중복·정체 진단(--diagnose-queue)을 재사용해 요약만 곁들인다(중복 구현 금지).
    queue_diag: Dict[str, Any] = {}
    try:
        _qd = run_queue_diagnosis()
        queue_diag = {"status": _qd.get("status"), "summary": _qd.get("summary")}
        if str(_qd.get("status")) not in ("OK", "PARTIAL"):
            queue_diag["status"] = _qd.get("status")
    except Exception as _exc:
        queue_diag = {"status": D34_UNKNOWN, "error": type(_exc).__name__}
    if any(s == "VIOLATION" for s in statuses.values()):
        status = "VIOLATION"
    elif any(s in ("WARN", "PARTIAL", "NOT_RUN", "UNKNOWN") for s in statuses.values()):
        status = "WARN"
    else:
        status = "OK"
    payload = {
        "tool": "zero_guards_top10", "version": VERSION, "mode": "inspect_gate_d34",
        "generated_at": _now_utc_iso(), "rollback_env": f"{D34_ROLLBACK_ENV}=0",
        "status": status, "files_source": "explicit" if explicit else "recent_modified_60m",
        "files_checked": len(targets), "check_status": statuses,
        "summary": {
            "study_violations": len(checks["study_separation"].get("violations") or []),
            "protected_changed": len(checks["prechange"].get("violations") or []),
            "prechange_warnings": len(checks["prechange"].get("warnings") or []),
            "dependents": len(checks["priority_scope"].get("dependents") or []) if isinstance(checks["priority_scope"].get("dependents"), list) else D34_UNKNOWN,
            "lesson_checks": checks["lesson_regression"].get("summary", D34_UNKNOWN),
            "verify_verdict": checks["verify_states"].get("verdict", D34_UNKNOWN),
            "queue_diag": queue_diag,
        },
        "checks": checks,
        "queue_diag": queue_diag,
    }
    if report_path:
        atomic_write_json(report_path, payload)
    return payload


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="zero_guards_top10.py",
        description="Standalone Python 3 stdlib-only TOP 10 zero-token guard pack (V1)",
    )
    p.add_argument("--list", action="store_true", help="List all 10 guards and rollback env vars")
    p.add_argument("--selftest", action="store_true", help="Run full selftest across all 10 guards")
    p.add_argument("--report", type=str, default=None, help="Optional path for atomic JSON report output")
    p.add_argument("--diagnose-queue", action="store_true", help="Read-only queue duplicate/stagnation diagnosis linked to kg.db hive_lessons (ZERO_GUARDS_DIAG_V1=0 skips)")
    p.add_argument("--inspect-gate", action="store_true", help="Read-only D34 gate inspection pack (study separation/prechange/hive_deps/lessons/verify states; ZERO_GUARDS_D34_INSPECT_V1=0 skips)")
    p.add_argument("--files", nargs="*", default=None, help="Changed files for --inspect-gate prechange/priority scope (default: scripts modified in last 60m)")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        payload = {
            "tool": "zero_guards_top10",
            "version": VERSION,
            "global_rollback_env": f"{GLOBAL_ROLLBACK_ENV}=0",
            "guards": [
                {
                    "id": gid,
                    "rank": int(GUARD_META[gid]["rank"]),
                    "bundle": int(GUARD_META[gid]["bundle"]),
                    "title_ko": GUARD_META[gid]["title_ko"],
                    "title_en": GUARD_META[gid]["title_en"],
                    "rollback_env": f"{GUARD_META[gid]['rollback_env']}=0",
                }
                for gid in GUARD_ORDER
            ],
        }
        if args.report:
            atomic_write_json(args.report, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.selftest:
        report = run_selftest(report_path=args.report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["all_pass"] else 1

    if args.diagnose_queue:
        diag = run_queue_diagnosis(report_path=args.report)
        print(json.dumps(diag, ensure_ascii=False, indent=2))
        return 0 if diag.get("status") in {"OK", "PARTIAL", "ROLLBACK"} else 1

    if args.inspect_gate:
        res = run_gate_d34_inspection(files=args.files, report_path=args.report)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1 if str(res.get("status")) == "VIOLATION" else 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())


# === INSERT NEW GUARDS HERE ===

# Z31: Guard for Z31 scenario
def guard_z31(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z31', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# Z24: Guard for Z24 scenario
def guard_z24(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z24', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# Z07: Guard for Z07 scenario
def guard_z07(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z07', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# Z01: Guard for Z01 scenario
def guard_z01(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z01', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# Z29: Guard for Z29 scenario
def guard_z29(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z29', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# Z44: Guard for Z44 scenario
def guard_z44(payload):
    # false‑positive prevention: strict type & range checks
    if not isinstance(payload, dict):
        return False
    val = payload.get('Z44', None)
    if val is None:
        return False
    # example rule – adjust per real spec
    if isinstance(val, (int, float)) and 0 <= val <= 1000:
        return True
    return False

# === END OF INSERTED GUARDS ===
