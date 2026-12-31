#!/usr/bin/env python3
"""T02·T04 Honest Status Reconciler (fix_t02_t04_honest_status.py)

Zero-token, read-only status guard that eliminates two measured illusions:
1. T02 (core_lock_status HTTP 403): Distinguishes HTTP 403 as BLINDSPOT
   instead of false green and cross-checks local core_lock.py open_count.
2. T04 (invest_quote_fresh): Forces status to STALE or UNKNOWN whenever
   quote fetch failures >= 2, toss/token 403/401 expiration exists, or
   market session is closed/holiday or TTL expired.

Safety guarantees:
- New DB / daemon / timer created: 0
- delete=0 (zero file deletions)
- 0o444 protected files modified: 0
- Instant 1-second rollback: ENV=0 or TOP3_HONEST_STATUS_V1=0
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MODULE_VERSION = "1.0.0-honest"
DEFAULT_HERMES_ROOT = Path(os.environ.get("HERMES_ROOT", str(Path.home() / ".hermes")))


def is_enabled(flag_name: str = "TOP3_HONEST_STATUS_V1") -> bool:
    """Return False when global ENV=0 or feature flag=0 (1-second rollback)."""
    for env_key in ("ENV", flag_name):
        raw = os.environ.get(env_key)
        if raw is not None and raw.strip().lower() in ("0", "false", "off", "no"):
            return False
    return True


def _format_fraction_pct(num: int, den: int) -> str:
    """Format exact Decimal ratio with explicit numerator/denominator."""
    if den <= 0:
        return f"{num} / {den} (N/A)"
    pct = (Decimal(num) * Decimal(100) / Decimal(den)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return f"{num} / {den} ({pct}%)"


def probe_local_core_lock_open_count(
    hermes_root: Path,
    timeout_s: float = 2.0,
) -> Tuple[Optional[int], str]:
    """Read-only cross-check of local scripts/core_lock.py status."""
    script = hermes_root / "scripts" / "core_lock.py"
    if not script.is_file():
        return None, "core_lock_script_missing"
    try:
        cp = subprocess.run(
            [sys.executable, str(script), "status"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except Exception as exc:
        return None, f"core_lock_exec_error:{type(exc).__name__}"

    combined = (cp.stdout or "") + "\n" + (cp.stderr or "")
    m_open = re.search(r'"?open_count"?\s*[:=]\s*(\d+)', combined)
    if m_open:
        return int(m_open.group(1)), "local_core_lock_cli"
    return None, f"core_lock_unparseable_rc_{cp.returncode}"


def reconcile_t02_core_lock(
    snapshot: Dict[str, Any],
    hermes_root: Optional[Path] = None,
    live_open_count_override: Optional[int] = None,
) -> Dict[str, Any]:
    """Reconcile T02 core_lock_status, psi_upstream, and rule_version_mismatch."""
    cls = snapshot.get("core_lock_status") or {}
    snap_ok = cls.get("ok")
    snap_err = str(cls.get("error") or "")
    snap_open = cls.get("open_count")

    if live_open_count_override is not None:
        live_open_count: Optional[int] = int(live_open_count_override)
        live_source = "injected_override"
    elif hermes_root is not None:
        live_open_count, live_source = probe_local_core_lock_open_count(hermes_root)
    else:
        live_open_count, live_source = None, "not_probed"

    has_403 = "403" in snap_err or "Forbidden" in snap_err
    psi_upstream = str((snapshot.get("psi_mem") or {}).get("upstream_error") or "")

    rv = (
        (snapshot.get("ops_8_indicators") or {})
        .get("indicators", {})
        .get("7_rule_version", {})
    )
    rv_mismatches = rv.get("mismatches") or []
    rv_checked = int(rv.get("checked") or 0)
    rv_ok_count = int(rv.get("ok_count") or 0)
    rule_version_mismatch = len(rv_mismatches) if isinstance(rv_mismatches, list) else 0

    reasons: List[str] = []
    false_green_blocked = False

    if snap_ok is True and (
        has_403
        or (live_open_count is not None and live_open_count > 0 and int(snap_open or 0) == 0)
    ):
        status = "FALSE_GREEN_BLOCKED"
        honest_ok = False
        false_green_blocked = True
        reasons.append(
            f"false_green_detected(snap_ok=True,err={snap_err or 'none'},"
            f"snap_open={snap_open},live_open_count={live_open_count})"
        )
    elif snap_ok is False and has_403:
        status = "BLINDSPOT"
        honest_ok = False
        reasons.append(f"core_lock_status=403_BLINDSPOT(live_open_count={live_open_count})")
    elif snap_ok is False:
        status = "FAIL"
        honest_ok = False
        reasons.append(f"core_lock_status=FAIL({snap_err or 'unknown_error'})")
    elif snap_ok is None:
        status = "UNKNOWN"
        honest_ok = False
        reasons.append("core_lock_status_missing")
    else:
        status = "OK"
        honest_ok = True

    if psi_upstream:
        reasons.append(f"psi_upstream={psi_upstream}")
    if rule_version_mismatch > 0 or rv.get("ok") is False:
        honest_ok = False
        if status == "OK":
            status = "FAIL"
        reasons.append(
            f"rule_version_mismatch={rule_version_mismatch}"
            f"(ok={_format_fraction_pct(rv_ok_count, rv_checked)})"
        )

    return {
        "check_id": "T02",
        "status": status,
        "honest_ok": honest_ok,
        "blindspot": status == "BLINDSPOT",
        "false_green_blocked": false_green_blocked,
        "http_403_detected": has_403,
        "live_open_count": live_open_count,
        "live_open_source": live_source,
        "psi_upstream": psi_upstream or None,
        "rule_version_mismatch": rule_version_mismatch,
        "rule_version_fraction": _format_fraction_pct(rv_ok_count, rv_checked),
        "reasons": reasons,
    }


def reconcile_t04_invest_quote(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Reconcile T04 invest_quote_fresh and force STALE/UNKNOWN on failure or closed market."""
    inv = (
        (snapshot.get("user_slo_3") or {})
        .get("apps", {})
        .get("invest_quote_fresh", {})
    )
    raw_status = str(inv.get("status") or "UNKNOWN")
    raw_fresh = bool(inv.get("fresh", raw_status.lower() == "fresh"))
    success = int(inv.get("success") or 0)
    failure = int(inv.get("failure") or 0)
    total_sources = success + failure
    latest_at = inv.get("latest_at")
    within_ttl = inv.get("within_ttl")
    market_session = inv.get("market_session") or {}
    market_mode = str(market_session.get("mode") or "").lower()
    krx_open = market_session.get("krx")
    us_open = market_session.get("us")

    past_expired = (snapshot.get("timeline") or {}).get("past_expired_top3") or []
    toss_403_reasons: List[str] = []
    for item in past_expired:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "")
        reason = str(item.get("reason") or "")
        if (
            ("토스" in label or "toss" in label.lower() or "토큰" in label)
            and ("403" in reason or "401" in reason or "만료" in str(item.get("age_or_until") or ""))
        ):
            toss_403_reasons.append(f"{label}:{reason[:80]}")

    stale_triggers: List[str] = []
    unknown_triggers: List[str] = []

    if not inv or not latest_at:
        unknown_triggers.append("missing_quote_snapshot_or_latest_at")
    if failure >= 2:
        stale_triggers.append(f"quote_failures_ge_2({failure}/{max(total_sources, failure)})")
    if toss_403_reasons:
        stale_triggers.append(f"token_403_or_expired(count={len(toss_403_reasons)})")
    if within_ttl is False:
        stale_triggers.append("ttl_expired")
    if market_mode in ("holiday", "closed", "weekend", "off") or (
        krx_open is False and us_open is False
    ):
        stale_triggers.append(f"market_closed_or_holiday(mode={market_mode or 'closed'})")

    if unknown_triggers or (total_sources == 0 and not latest_at):
        honest_status = "UNKNOWN"
        honest_fresh = False
    elif stale_triggers:
        honest_status = "UNKNOWN" if (success == 0 and failure >= 2) else "STALE"
        honest_fresh = False
    else:
        honest_status = "fresh"
        honest_fresh = True

    false_fresh_blocked = (raw_status.lower() == "fresh" or raw_fresh) and not honest_fresh

    return {
        "check_id": "T04",
        "raw_status": raw_status,
        "honest_status": honest_status,
        "honest_fresh": honest_fresh,
        "false_fresh_blocked": false_fresh_blocked,
        "success": success,
        "failure": failure,
        "total_sources": total_sources,
        "success_fraction": _format_fraction_pct(success, total_sources),
        "failure_fraction": _format_fraction_pct(failure, total_sources),
        "toss_403_count": len(toss_403_reasons),
        "triggers": unknown_triggers + stale_triggers,
    }


def apply_honest_status_overlay(
    snapshot: Dict[str, Any],
    hermes_root: Optional[Path] = None,
    live_open_count_override: Optional[int] = None,
) -> Dict[str, Any]:
    """Return a non-mutating copy of snapshot with honest T02/T04 fields reconciled."""
    if not is_enabled():
        return {
            "rollback": True,
            "module_version": MODULE_VERSION,
            "delete_count": 0,
            "t02": {"status": "DISABLED_BY_ENV", "honest_ok": True},
            "t04": {"honest_status": "DISABLED_BY_ENV", "false_fresh_blocked": False},
            "patched_snapshot": copy.deepcopy(snapshot),
        }

    t02 = reconcile_t02_core_lock(
        snapshot,
        hermes_root=hermes_root,
        live_open_count_override=live_open_count_override,
    )
    t04 = reconcile_t04_invest_quote(snapshot)

    patched = copy.deepcopy(snapshot)
    cls_out = patched.setdefault("core_lock_status", {})
    cls_out["honest_status"] = t02["status"]
    cls_out["blindspot"] = t02["blindspot"]
    cls_out["false_green_blocked"] = t02["false_green_blocked"]
    cls_out["live_open_count"] = t02["live_open_count"]
    if not t02["honest_ok"]:
        cls_out["ok"] = False

    apps = patched.setdefault("user_slo_3", {}).setdefault("apps", {})
    inv_out = apps.setdefault("invest_quote_fresh", {})
    inv_out["raw_status"] = t04["raw_status"]
    inv_out["status"] = t04["honest_status"]
    inv_out["fresh"] = t04["honest_fresh"]
    inv_out["false_fresh_blocked"] = t04["false_fresh_blocked"]
    inv_out["honest_triggers"] = t04["triggers"]

    illusions_blocked = int(t02["false_green_blocked"]) + int(t04["false_fresh_blocked"])
    return {
        "rollback": False,
        "module_version": MODULE_VERSION,
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "delete_count": 0,
        "illusions_blocked": illusions_blocked,
        "t02": t02,
        "t04": t04,
        "patched_snapshot": patched,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="T02(403 BLINDSPOT)·T04(invest_quote_fresh STALE/UNKNOWN) 정직 상태 교정기 (read-only, delete=0)"
    )
    parser.add_argument(
        "--snapshot",
        default=str(DEFAULT_HERMES_ROOT / "state" / "N100_진단스냅샷.json"),
        help="N100_진단스냅샷.json 경로",
    )
    parser.add_argument(
        "--hermes-root",
        default=str(DEFAULT_HERMES_ROOT),
        help="HERMES_ROOT 경로 (core_lock.py status 교차 대조용)",
    )
    parser.add_argument(
        "--out",
        default="",
        help="정직 오버레이 JSON 출력 경로 (미지정 시 stdout만 출력, 원본 무수정)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="초록불 착시 또는 fresh 착시 발견 시 exit code 1 반환",
    )
    args = parser.parse_args()

    if not is_enabled():
        print(json.dumps({"rollback": True, "delete_count": 0}, ensure_ascii=False))
        return 0

    snap_path = Path(args.snapshot)
    if not snap_path.is_file():
        print(
            json.dumps(
                {"ok": False, "error": f"snapshot_not_found:{snap_path}", "delete_count": 0},
                ensure_ascii=False,
            )
        )
        return 1

    snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
    report = apply_honest_status_overlay(snapshot, hermes_root=Path(args.hermes_root))

    if args.out:
        out_path = Path(args.out)
        if out_path.exists() and (out_path.stat().st_mode & 0o777) == 0o444:
            print(json.dumps({"ok": False, "error": "refuse_write_0o444_target"}, ensure_ascii=False))
            return 2
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report["patched_snapshot"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    summary = {k: v for k, v in report.items() if k != "patched_snapshot"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.strict and (report["illusions_blocked"] > 0 or not report["t02"]["honest_ok"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
