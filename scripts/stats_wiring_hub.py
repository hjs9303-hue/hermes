#!/usr/bin/env python3
"""stats_wiring_hub.py — stats_core.py '딱 한 칸(wiring_gate_hub)' 읽기 전용 0토큰 어댑터.

철칙 8번 준수:
- 새 DB 0, 새 장부 파일 0, 새 데몬 0, 새 타이머 0.
- 읽기 전용(read_only=True) · 삭제 0건(delete=0) · 0토큰(TRUE_ZERO) · 목표 <50ms.
- 롤백 스위치: STATS_WIRING_HUB_V1=0 (기본 0 — 명시적으로 1일 때만 stats_core_snapshot.json에 병합).
- 무접촉 구역: 0o444 파일, queue.db, crontab, timer_hub_core038.py, 개인 영상 폴더 일절 미접촉.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

SCHEMA = "wiring_gate_hub_v1"
HUB_FLAG = "STATS_WIRING_HUB_V1"
TOKEN_FLAG = "TOKEN_MISSING_REASON_V1"
EXEC_REDTEAM_FLAG = "STATS_WIRING_HUB_EXEC_REDTEAM"
WIP_BLOCK_THRESHOLD = 3
STALE_THRESHOLD_MIN = Decimal("60")

MEASURED_ALIASES = frozenset({"MEASURED", "MEASURED_EXACT", "MEASURED_PARTIAL"})

# Secret patterns to redact from any surface string (0 secret leaks).
_SECRET_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)([^@\s/]+)(@)"), r"\1[REDACTED]\3"),
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{8,})\b"), "[REDACTED_KEY]"),
    (re.compile(r"\b(ghp_[A-Za-z0-9]{10,})\b"), "[REDACTED_GH]"),
    (re.compile(r"\b(AIza[0-9A-Za-z_-]{10,})\b"), "[REDACTED_GAPI]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._-]{10,}"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd)\s*([:=])\s*['\"]?([^\s'\",;}{]{6,})['\"]?"),
        r"\1\2[REDACTED]",
    ),
)

_REDTEAM_CACHE_CANDIDATES: Tuple[str, ...] = (
    "state/redteam_probe_last.json",
    "state/redteam_probe_cache.json",
    "state/redteam_probe.json",
)


def _parse_bool_flag(name: str, env: Optional[Mapping[str, str]] = None, default: bool = False) -> bool:
    """Strict boolean env parser; never treats non-empty 'false'/'0' as True."""
    src = os.environ if env is None else env
    raw = src.get(name)
    if raw is None:
        return default
    norm = str(raw).strip().lower()
    if norm in ("1", "true", "on", "yes"):
        return True
    if norm in ("0", "false", "off", "no", ""):
        return False
    return default


def is_hub_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return _parse_bool_flag(HUB_FLAG, env=env, default=False)


def is_token_fix_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return _parse_bool_flag(TOKEN_FLAG, env=env, default=False)


def normalize_token_status(raw_status: Any, env: Optional[Mapping[str, str]] = None) -> str:
    """Pinpoint helper for stats_core.build_stats_layer MEASURED bucket fix.

    When TOKEN_MISSING_REASON_V1=0 (default): returns legacy 4-bucket status.
    When TOKEN_MISSING_REASON_V1=1: preserves MEASURED as first-class bucket.
    """
    st = str(raw_status or "UNKNOWN").strip().upper()
    if is_token_fix_enabled(env=env):
        if st in MEASURED_ALIASES:
            return "MEASURED"
        if st in ("EXACT", "PARTIAL", "TRUE_ZERO", "UNKNOWN"):
            return st
        return "UNKNOWN"
    if st in ("EXACT", "PARTIAL", "TRUE_ZERO", "UNKNOWN"):
        return st
    return "UNKNOWN"


def _iso_now(now_ts: Optional[float] = None) -> str:
    ts = time.time() if now_ts is None else float(now_ts)
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def _dec_round(val: Decimal, places: str = "0.01") -> float:
    return float(val.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def redact_secrets(text: Any, max_len: int = 180) -> str:
    """Redact credentials, API keys, and DSN passwords from output strings."""
    s = "" if text is None else str(text)
    for pat, repl in _SECRET_PATTERNS:
        s = pat.sub(repl, s)
    if len(s) > max_len:
        s = s[: max_len - 3] + "..."
    return s


def _read_json_ro(path: Path) -> Tuple[Optional[Any], Optional[float]]:
    """Read-only JSON loader returning (parsed_obj, mtime_epoch) or (None, None)."""
    try:
        st = path.stat()
        if st.st_size > 2_000_000:
            return None, st.st_mtime
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw), float(st.st_mtime)
    except Exception:
        return None, None


def _parse_ts_epoch(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v if v > 1_000_000_000 else None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            v = float(s)
            if v > 1_000_000_000:
                return v
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except Exception:
            return None
    return None


def _collect_unwired_boxes(
    home: Path,
    now_ts: float,
    unwired_cat: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Read existing unwired signals and compute count, oldest_age_h, and wip_blocked."""
    state_dir = home / "state"
    ages_s: List[float] = []
    source = "MISSING"
    count: Optional[int] = None

    # 1) Direct unwired_boxes.json if already emitted by another tool
    direct_path = state_dir / "unwired_boxes.json"
    direct_obj, direct_mtime = _read_json_ro(direct_path)
    if isinstance(direct_obj, dict):
        items = direct_obj.get("items") or direct_obj.get("boxes")
        if isinstance(items, list):
            count = len(items)
            source = direct_path.name
            for it in items:
                if isinstance(it, dict):
                    ep = (
                        _parse_ts_epoch(it.get("created_at"))
                        or _parse_ts_epoch(it.get("ts"))
                        or _parse_ts_epoch(it.get("updated_at"))
                    )
                    if ep is not None and ep <= now_ts:
                        ages_s.append(now_ts - ep)
            if not ages_s and count > 0 and direct_mtime is not None and direct_mtime <= now_ts:
                ages_s.append(now_ts - direct_mtime)
        elif isinstance(direct_obj.get("count"), int) and not isinstance(direct_obj.get("count"), bool):
            count = int(direct_obj["count"])
            source = direct_path.name
            if count > 0 and direct_mtime is not None and direct_mtime <= now_ts:
                ages_s.append(now_ts - direct_mtime)

    # 2) Existing codepack_unused_classification_*.json (canonical stats_core source)
    if count is None and state_dir.is_dir():
        cu_candidates = sorted(state_dir.glob("codepack_unused_classification_*.json"), reverse=True)
        for cu_path in cu_candidates[:1]:
            cu_obj, cu_mtime = _read_json_ro(cu_path)
            if isinstance(cu_obj, dict):
                buckets = cu_obj.get("buckets") if isinstance(cu_obj.get("buckets"), dict) else {}
                unwired_list = buckets.get("①_즉시배선_알짜")
                if isinstance(unwired_list, list):
                    active_items = [
                        m for m in unwired_list
                        if isinstance(m, dict) and not str(m.get("status") or "").upper().startswith("WIRED")
                    ]
                    count = len(active_items)
                    source = cu_path.name
                    for m in active_items:
                        ep = (
                            _parse_ts_epoch(m.get("created_at"))
                            or _parse_ts_epoch(m.get("ts"))
                            or _parse_ts_epoch(m.get("mtime"))
                        )
                        if ep is not None and ep <= now_ts:
                            ages_s.append(now_ts - ep)
                    if not ages_s and count > 0:
                        ep = _parse_ts_epoch(cu_obj.get("generated_at")) or _parse_ts_epoch(cu_obj.get("ts")) or cu_mtime
                        if ep is not None and ep <= now_ts:
                            ages_s.append(now_ts - ep)

    # 3) Fallback to already-computed stats_core unwired category (zero extra disk reads)
    if count is None and isinstance(unwired_cat, Mapping):
        notes = unwired_cat.get("notes") if isinstance(unwired_cat.get("notes"), Mapping) else {}
        if isinstance(notes.get("codepack_unwired"), int) and not isinstance(notes.get("codepack_unwired"), bool):
            count = int(notes["codepack_unwired"])
            source = "stats_core.categories.unwired"
            ep = _parse_ts_epoch(notes.get("orphan_scan_ts"))
            if count > 0 and ep is not None and ep <= now_ts:
                ages_s.append(now_ts - ep)

    if count is None:
        return {
            "status": "UNKNOWN",
            "count": None,
            "oldest_age_h": None,
            "wip_blocked": False,
            "stop_signal": "UNKNOWN",
            "threshold": WIP_BLOCK_THRESHOLD,
            "source": source,
        }

    oldest_age_h: Optional[float] = None
    if ages_s:
        max_sec = Decimal(str(max(ages_s)))
        oldest_age_h = _dec_round(max_sec / Decimal("3600"), "0.01")
    elif count == 0:
        oldest_age_h = 0.0

    wip_blocked = count >= WIP_BLOCK_THRESHOLD
    return {
        "status": "MEASURED",
        "count": count,
        "oldest_age_h": oldest_age_h,
        "wip_blocked": wip_blocked,
        "stop_signal": "STOP_NEW_ORDERS" if wip_blocked else "OK",
        "threshold": WIP_BLOCK_THRESHOLD,
        "source": source,
    }


def _parse_redteam_report(report: Mapping[str, Any], source: str, mtime: Optional[float], now_ts: float) -> Dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), Mapping) else {}
    p_cnt = summary.get("PASS", summary.get("pass"))
    w_cnt = summary.get("WARN", summary.get("warn"))
    f_cnt = summary.get("FAIL", summary.get("fail"))

    results = report.get("results") if isinstance(report.get("results"), list) else []
    if p_cnt is None and w_cnt is None and f_cnt is None and results:
        p_cnt = sum(1 for r in results if isinstance(r, Mapping) and str(r.get("status", "")).upper() == "PASS")
        w_cnt = sum(1 for r in results if isinstance(r, Mapping) and str(r.get("status", "")).upper() == "WARN")
        f_cnt = sum(1 for r in results if isinstance(r, Mapping) and str(r.get("status", "")).upper() == "FAIL")

    p0_fails: List[Dict[str, str]] = []
    for r in results:
        if not isinstance(r, Mapping):
            continue
        if str(r.get("status", "")).upper() != "FAIL":
            continue
        sev = str(r.get("severity") or "P0").strip().upper()
        if sev == "P0":
            p0_fails.append(
                {
                    "id": redact_secrets(r.get("id") or "?", max_len=32),
                    "title": redact_secrets(r.get("title") or "", max_len=80),
                    "detail": redact_secrets(r.get("detail") or "", max_len=140),
                }
            )

    gen_ts = _parse_ts_epoch(report.get("generated_at")) or mtime
    age_min: Optional[float] = None
    stale = False
    if gen_ts is not None and gen_ts <= now_ts:
        age_dec = Decimal(str(now_ts - gen_ts)) / Decimal("60")
        age_min = _dec_round(age_dec, "0.1")
        stale = age_dec > STALE_THRESHOLD_MIN

    return {
        "status": "MEASURED",
        "pass": int(p_cnt) if isinstance(p_cnt, int) else None,
        "warn": int(w_cnt) if isinstance(w_cnt, int) else None,
        "fail": int(f_cnt) if isinstance(f_cnt, int) else None,
        "p0_fails": p0_fails,
        "p0_fail_count": len(p0_fails),
        "generated_at": redact_secrets(report.get("generated_at"), max_len=40) if report.get("generated_at") else None,
        "age_min": age_min,
        "stale": stale,
        "source": source,
    }


def _collect_redteam(
    home: Path,
    now_ts: float,
    run_redteam_cmd: bool = False,
    redteam_timeout_s: float = 0.04,
    env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Read redteam_probe cache first (<1ms); optionally run --json only if enabled."""
    for rel in _REDTEAM_CACHE_CANDIDATES:
        cand = home / rel
        obj, mtime = _read_json_ro(cand)
        if isinstance(obj, Mapping) and (isinstance(obj.get("summary"), Mapping) or isinstance(obj.get("results"), list)):
            return _parse_redteam_report(obj, source=cand.name, mtime=mtime, now_ts=now_ts)

    allow_exec = run_redteam_cmd or _parse_bool_flag(EXEC_REDTEAM_FLAG, env=env, default=False)
    probe_script = home / "scripts" / "redteam_probe.py"
    if allow_exec and probe_script.is_file():
        try:
            proc = subprocess.run(
                [sys.executable, str(probe_script), "--root", str(home), "--json"],
                capture_output=True,
                text=True,
                timeout=max(0.01, float(redteam_timeout_s)),
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                obj = json.loads(proc.stdout)
                if isinstance(obj, Mapping):
                    return _parse_redteam_report(obj, source="redteam_probe.py --json", mtime=now_ts, now_ts=now_ts)
        except Exception:
            pass

    return {
        "status": "UNKNOWN",
        "pass": None,
        "warn": None,
        "fail": None,
        "p0_fails": [],
        "p0_fail_count": 0,
        "generated_at": None,
        "age_min": None,
        "stale": False,
        "source": "MISSING",
    }


def _collect_neon_3axis(home: Path, now_ts: float) -> Dict[str, Any]:
    """Read ~/.hermes/state/neon_3axis_brief.json if present; else honest UNKNOWN."""
    path = home / "state" / "neon_3axis_brief.json"
    obj, mtime = _read_json_ro(path)
    if not isinstance(obj, Mapping):
        return {
            "status": "UNKNOWN",
            "present": False,
            "generated_at": None,
            "age_min": None,
            "stale": False,
            "summary": None,
            "axes": {},
            "source": "MISSING",
        }

    gen_ts = _parse_ts_epoch(obj.get("generated_at") or obj.get("updated_at") or obj.get("ts")) or mtime
    age_min: Optional[float] = None
    stale = False
    if gen_ts is not None and gen_ts <= now_ts:
        age_dec = Decimal(str(now_ts - gen_ts)) / Decimal("60")
        age_min = _dec_round(age_dec, "0.1")
        stale = age_dec > STALE_THRESHOLD_MIN

    raw_axes = obj.get("axes") if isinstance(obj.get("axes"), Mapping) else {}
    axes_clean: Dict[str, Any] = {}
    for k, v in list(raw_axes.items())[:10]:
        k_clean = redact_secrets(k, max_len=40)
        if isinstance(v, Mapping):
            axes_clean[k_clean] = {
                redact_secrets(ik, max_len=40): (
                    iv if isinstance(iv, (int, float, bool)) or iv is None else redact_secrets(iv, max_len=120)
                )
                for ik, iv in list(v.items())[:8]
            }
        elif isinstance(v, (int, float, bool)) or v is None:
            axes_clean[k_clean] = v
        else:
            axes_clean[k_clean] = redact_secrets(v, max_len=120)

    raw_summary = obj.get("summary") or obj.get("headline") or obj.get("status")
    return {
        "status": "MEASURED",
        "present": True,
        "generated_at": redact_secrets(obj.get("generated_at") or obj.get("updated_at"), max_len=40)
        if (obj.get("generated_at") or obj.get("updated_at"))
        else None,
        "age_min": age_min,
        "stale": stale,
        "summary": redact_secrets(raw_summary, max_len=180) if raw_summary is not None else None,
        "axes": axes_clean,
        "source": path.name,
    }


def _collect_legacy_manifest_hint(home: Path) -> Dict[str, Any]:
    """Count legacy header_status_manifest_2026122*.json files without deleting (delete=0)."""
    state_dir = home / "state"
    if not state_dir.is_dir():
        return {
            "status": "UNKNOWN",
            "pattern": "header_status_manifest_2026122*.json",
            "legacy_count": None,
            "sample_files": [],
            "delete_count": 0,
            "action": "HINT_ONLY_NO_DELETE",
        }
    try:
        matches = sorted(p.name for p in state_dir.glob("header_status_manifest_2026122*.json") if p.is_file())
    except Exception:
        matches = []
    return {
        "status": "MEASURED",
        "pattern": "header_status_manifest_2026122*.json",
        "legacy_count": len(matches),
        "sample_files": matches[:8],
        "delete_count": 0,
        "action": "HINT_ONLY_NO_DELETE",
    }


def build_wiring_gate_hub(
    home: Optional[Path | str] = None,
    *,
    now: Optional[float] = None,
    unwired_cat: Optional[Mapping[str, Any]] = None,
    run_redteam_cmd: bool = False,
    redteam_timeout_s: float = 0.04,
    env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Build the single `wiring_gate_hub` dict for stats_core_snapshot.json.

    Read-only, 0-token, <50ms, delete=0, secret-redacted.
    """
    t0 = time.perf_counter()
    home_p = Path(home) if home is not None else (Path.home() / ".hermes")
    now_ts = time.time() if now is None else float(now)

    unwired = _collect_unwired_boxes(home_p, now_ts, unwired_cat=unwired_cat)
    redteam = _collect_redteam(
        home_p,
        now_ts,
        run_redteam_cmd=run_redteam_cmd,
        redteam_timeout_s=redteam_timeout_s,
        env=env,
    )
    neon_3axis = _collect_neon_3axis(home_p, now_ts)
    legacy_hint = _collect_legacy_manifest_hint(home_p)

    elapsed_ms = _dec_round(Decimal(str((time.perf_counter() - t0) * 1000.0)), "0.01")
    return {
        "schema": SCHEMA,
        "read_only": True,
        "delete_count": 0,
        "token_usage_state": "TRUE_ZERO",
        "rollback_env": f"{HUB_FLAG}=0",
        "generated_at": _iso_now(now_ts),
        "elapsed_ms": elapsed_ms,
        "unwired_boxes": unwired,
        "redteam": redteam,
        "neon_3axis": neon_3axis,
        "legacy_manifest_cleanup_hint": legacy_hint,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Read-only 0-token wiring_gate_hub adapter for stats_core.py")
    ap.add_argument("--home", type=Path, default=Path.home() / ".hermes", help="Hermes home directory")
    ap.add_argument("--run-redteam", action="store_true", help="Allow bounded redteam_probe.py --json fallback")
    args = ap.parse_args(argv)
    out = build_wiring_gate_hub(args.home, run_redteam_cmd=args.run_redteam)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
