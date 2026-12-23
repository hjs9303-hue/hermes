#!/usr/bin/env python3
"""/mnt/nas_4tb GFS (Grandfather-Father-Son) backup rotation script (261223-CORE-067).

Policy:
  - Daily (Son): keep latest 7 days
  - Weekly (Father): keep latest 4 weeks (Sunday or ISO week)
  - Monthly (Grandfather): keep latest 12 months
  - Hard 30-day protection: NEVER prune any snapshot newer than --protect-days (default 30).
  - Protected whitelist directories (공부, 지우, 동영상, 게임, 토렌트*) are never touched.
  - Defaults to --dry-run (delete=0). Pass --apply to actually remove expired snapshots.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_TARGET = Path("/mnt/nas_4tb/backups/dashboard_snapshots")
PROTECTED_ROOT_NAMES = {"공부", "지우", "동영상", "게임", "토렌트 다운로드", "토렌트 파일 넣는곳", "._DAV"}
DATE_RE = re.compile(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})")


def extract_date(name: str, mtime: float) -> datetime.date:
    m = DATE_RE.search(name)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return datetime.date.fromtimestamp(mtime)


def classify_gfs(
    entries: List[Tuple[Path, datetime.date]],
    today: datetime.date,
    protect_days: int = 30,
    keep_daily: int = 7,
    keep_weekly: int = 4,
    keep_monthly: int = 12,
) -> Dict[str, List[dict]]:
    sorted_entries = sorted(entries, key=lambda x: (x[1], x[0].name), reverse=True)
    cutoff_protect = today - datetime.timedelta(days=protect_days)

    keep_daily_dates: set[datetime.date] = set()
    keep_weekly_keys: set[Tuple[int, int]] = set()
    keep_monthly_keys: set[Tuple[int, int]] = set()

    kept: List[dict] = []
    pruned: List[dict] = []

    for path, snap_date in sorted_entries:
        reason = None
        if snap_date >= cutoff_protect:
            reason = f"protected_recent_{protect_days}d"
        elif len(keep_daily_dates) < keep_daily or snap_date in keep_daily_dates:
            keep_daily_dates.add(snap_date)
            reason = "gfs_daily"
        else:
            iso_year, iso_week, _ = snap_date.isocalendar()
            wk_key = (iso_year, iso_week)
            mo_key = (snap_date.year, snap_date.month)
            if wk_key not in keep_weekly_keys and len(keep_weekly_keys) < keep_weekly:
                keep_weekly_keys.add(wk_key)
                reason = "gfs_weekly"
            elif mo_key not in keep_monthly_keys and len(keep_monthly_keys) < keep_monthly:
                keep_monthly_keys.add(mo_key)
                reason = "gfs_monthly"

        item = {"path": str(path), "name": path.name, "date": snap_date.isoformat(), "reason": reason or "expired"}
        if reason:
            kept.append(item)
        else:
            pruned.append(item)

    return {"kept": kept, "pruned": pruned}


def run_rotation(target: Path, protect_days: int, apply: bool) -> dict:
    if not target.exists():
        return {
            "ok": True,
            "mode": "apply" if apply else "dry_run",
            "target": str(target),
            "exists": False,
            "kept_count": 0,
            "pruned_count": 0,
            "deleted_count": 0,
            "note": "target_not_found",
        }

    entries: List[Tuple[Path, datetime.date]] = []
    for child in sorted(target.iterdir()):
        if child.name in PROTECTED_ROOT_NAMES:
            continue
        try:
            st = child.stat()
        except OSError:
            continue
        entries.append((child, extract_date(child.name, st.st_mtime)))

    plan = classify_gfs(entries, datetime.date.today(), protect_days=protect_days)
    deleted_count = 0
    errors: List[str] = []

    if apply:
        for item in plan["pruned"]:
            p = Path(item["path"])
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                else:
                    p.unlink()
                deleted_count += 1
            except OSError as exc:
                errors.append(f"{p}: {exc}")

    return {
        "ok": len(errors) == 0,
        "mode": "apply" if apply else "dry_run",
        "target": str(target),
        "exists": True,
        "protect_days": protect_days,
        "total_scanned": len(entries),
        "kept_count": len(plan["kept"]),
        "pruned_count": len(plan["pruned"]),
        "deleted_count": deleted_count,
        "errors": errors,
        "pruned_sample": plan["pruned"][:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="GFS rotation for /mnt/nas_4tb backup snapshots.")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    parser.add_argument("--protect-days", type=int, default=30)
    parser.add_argument("--dry-run", action="store_true", help="Preview only (default).")
    parser.add_argument("--apply", action="store_true", help="Actually delete expired snapshots.")
    args = parser.parse_args()

    apply_mode = bool(args.apply and not args.dry_run)
    res = run_rotation(args.target, args.protect_days, apply_mode)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
