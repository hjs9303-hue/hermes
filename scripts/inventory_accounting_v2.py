#!/usr/bin/env python3
"""Honest OS-Walk Space Axis Accounting V2 (개별 색인 + 비코드 폴더 합계 회계).

Mathematical Identity (항등식):
    active_indexed_files + bulk_zone_files + error_or_excluded_files == os_walk_total_files
    unaccounted_files == 0 (when no race/unexpected error occurs; any error is counted honestly)

Guarantees:
  - Exact Decimal percentages with explicit numerator / denominator (zero hardcoded 100.0)
  - Zero new DBs, zero new daemons/timers
  - delete=0, never overwrites 0o444 read-only files
  - Instant rollback: ENV=0 or AUTO_INVENTORY_V2=0
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
SCHEMA_VERSION = "neon.inventory_accounting.v2"

# Default non-code bulk zones (matched by directory basename or prefix)
DEFAULT_BULK_ZONE_NAMES = frozenset({
    "venvs",
    "venv",
    ".venv",
    "backups",
    "images",
    ".git",
    "node_modules",
    "__pycache__",
    "local_queue",
    "installs",
})
DEFAULT_BULK_ZONE_PREFIXES = ("아카이브", "archive_", "backup_")


def now_kst_iso() -> str:
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def is_enabled() -> bool:
    if os.environ.get("ENV", "").strip() == "0":
        return False
    val = os.environ.get("AUTO_INVENTORY_V2", "1").strip().lower()
    return val not in ("0", "false", "off", "no")


def disabled_payload() -> Dict[str, Any]:
    return {
        "ok": True,
        "status": "DISABLED_BY_ENV",
        "rollback": True,
        "component": "inventory_accounting_v2",
        "wrote": False,
        "ts_kst": now_kst_iso(),
        "reason": "ENV=0 or AUTO_INVENTORY_V2=0",
    }


def pct_decimal_str(numerator: int, denominator: int, places: str = "0.01") -> Optional[str]:
    """Compute exact Decimal percentage string; return None when denominator <= 0."""
    if denominator <= 0:
        return None
    val = (Decimal(numerator) * Decimal("100")) / Decimal(denominator)
    return str(val.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def format_ratio(numerator: int, denominator: int, places: str = "0.01") -> str:
    """Always pair percentage with explicit numerator / denominator."""
    pct = pct_decimal_str(numerator, denominator, places=places)
    if pct is None:
        return f"{numerator:,} / {denominator:,} (N/A)"
    return f"{numerator:,} / {denominator:,} ({pct}%)"


def _is_bulk_zone_dir(dirname: str, bulk_names: Iterable[str], bulk_prefixes: Tuple[str, ...]) -> bool:
    if dirname in bulk_names:
        return True
    lower = dirname.lower()
    for pfx in bulk_prefixes:
        if dirname.startswith(pfx) or lower.startswith(pfx.lower()):
            return True
    return False


def _assert_writable_target(path: Path) -> None:
    if path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)
        if (mode & stat.S_IWUSR) == 0:
            raise PermissionError(f"READ_ONLY_CORE_FILE_BLOCKED: {path} (mode={oct(mode)})")


def run_honest_os_walk_accounting(
    root: Path,
    *,
    bulk_zone_names: Iterable[str] = DEFAULT_BULK_ZONE_NAMES,
    bulk_zone_prefixes: Tuple[str, ...] = DEFAULT_BULK_ZONE_PREFIXES,
    max_indexed_sample: int = 5000,
) -> Dict[str, Any]:
    """Walk `root` once and partition every file into exact mutually exclusive buckets.

    Identity:
        active_indexed_files + bulk_zone_files + error_or_excluded_files == os_walk_total_files
        unaccounted_files == os_walk_total_files - (active + bulk + error_or_excluded) == 0
    """
    if not is_enabled():
        return disabled_payload()

    t0 = time.perf_counter()
    root_path = Path(root).expanduser().resolve()
    bulk_set = frozenset(bulk_zone_names)

    if not root_path.exists():
        return {
            "ok": False,
            "schema_version": SCHEMA_VERSION,
            "status": "MISSING_ROOT",
            "root": str(root_path),
            "measured_at_kst": now_kst_iso(),
            "os_walk_total_files": 0,
            "active_indexed_files": 0,
            "bulk_zone_files": 0,
            "error_or_excluded_files": 0,
            "unaccounted_files": 0,
            "identity_ok": True,
        }

    os_walk_total_files = 0
    active_indexed_files = 0
    bulk_zone_files = 0
    error_or_excluded_files = 0

    walk_errors: List[Dict[str, str]] = []
    bulk_folder_totals: Dict[str, int] = {}
    top_folder_totals: Dict[str, int] = {}
    active_index_entries: List[str] = []

    def _on_walk_error(err: OSError) -> None:
        walk_errors.append({
            "path": str(getattr(err, "filename", "") or ""),
            "error": type(err).__name__,
        })

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False, onerror=_on_walk_error):
        rel_dir = Path(dirpath).relative_to(root_path)
        parts = rel_dir.parts

        # Determine top-level bucket for top-10 folder accounting
        top_key = parts[0] if parts else "."

        # Check whether current directory lies inside any bulk zone
        matched_bulk_zone: Optional[str] = None
        for idx, part in enumerate(parts):
            if _is_bulk_zone_dir(part, bulk_set, bulk_zone_prefixes):
                matched_bulk_zone = "/".join(parts[: idx + 1])
                break

        for fname in filenames:
            os_walk_total_files += 1
            top_folder_totals[top_key] = top_folder_totals.get(top_key, 0) + 1
            fpath = Path(dirpath) / fname

            try:
                st = fpath.lstat()
                if stat.S_ISLNK(st.st_mode):
                    # Broken or symlink entries are counted explicitly in error_or_excluded_files
                    error_or_excluded_files += 1
                    continue
                if not stat.S_ISREG(st.st_mode):
                    error_or_excluded_files += 1
                    continue
            except OSError as exc:
                error_or_excluded_files += 1
                walk_errors.append({"path": str(fpath), "error": type(exc).__name__})
                continue

            if matched_bulk_zone is not None:
                bulk_zone_files += 1
                bulk_folder_totals[matched_bulk_zone] = bulk_folder_totals.get(matched_bulk_zone, 0) + 1
            else:
                active_indexed_files += 1
                if len(active_index_entries) < max_indexed_sample:
                    rel_file = str((rel_dir / fname).as_posix()) if parts else fname
                    active_index_entries.append(rel_file)

    accounted_files = active_indexed_files + bulk_zone_files + error_or_excluded_files
    unaccounted_files = os_walk_total_files - accounted_files
    identity_ok = (unaccounted_files == 0)

    active_pct = pct_decimal_str(active_indexed_files, os_walk_total_files)
    accounted_pct = pct_decimal_str(accounted_files, os_walk_total_files)

    sorted_bulk = sorted(bulk_folder_totals.items(), key=lambda kv: (-kv[1], kv[0]))
    sorted_top = sorted(top_folder_totals.items(), key=lambda kv: (-kv[1], kv[0]))

    elapsed_ms = float(
        Decimal(str((time.perf_counter() - t0) * 1000.0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )

    dashboard_2lines = [
        f"활성 색인(개별): {format_ratio(active_indexed_files, os_walk_total_files)}",
        (
            f"전체 회계(합계): {format_ratio(accounted_files, os_walk_total_files)} "
            f"[개별 {active_indexed_files:,} + 비코드폴더 {bulk_zone_files:,} + "
            f"오류/제외 {error_or_excluded_files:,} | 미회계 {unaccounted_files:,}]"
        ),
    ]

    return {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "status": "OK" if (identity_ok and not walk_errors) else ("WARN_WALK_ERRORS" if identity_ok else "ERR_UNACCOUNTED"),
        "root": str(root_path),
        "measured_at_kst": now_kst_iso(),
        "elapsed_ms": elapsed_ms,
        "token_cost": 0,
        "os_walk_total_files": os_walk_total_files,
        "active_indexed_files": active_indexed_files,
        "bulk_zone_files": bulk_zone_files,
        "error_or_excluded_files": error_or_excluded_files,
        "accounted_files": accounted_files,
        "unaccounted_files": unaccounted_files,
        "identity_ok": identity_ok,
        "active_coverage": {
            "numerator": active_indexed_files,
            "denominator": os_walk_total_files,
            "pct_decimal": active_pct,
            "display": format_ratio(active_indexed_files, os_walk_total_files),
        },
        "total_accounting_coverage": {
            "numerator": accounted_files,
            "denominator": os_walk_total_files,
            "pct_decimal": accounted_pct,
            "display": format_ratio(accounted_files, os_walk_total_files),
        },
        "walk_error_count": len(walk_errors),
        "walk_errors_sample": walk_errors[:20],
        "bulk_zone_totals": dict(sorted_bulk),
        "top_10_folders": [{"folder": k, "files": v} for k, v in sorted_top[:10]],
        "active_index_sample_count": len(active_index_entries),
        "active_index_sample": active_index_entries,
        "dashboard_2lines": dashboard_2lines,
    }


def write_registry_atomic(out_path: Path, payload: Dict[str, Any]) -> None:
    """Atomically write JSON without touching 0o444 files (delete=0 on existing state)."""
    _assert_writable_target(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".inv_acc_", suffix=".tmp", dir=str(out_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(raw)
            fh.flush()
        os.replace(tmp_name, out_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Honest OS-Walk Space Axis Accounting V2")
    parser.add_argument("--root", type=Path, default=Path.home() / ".hermes")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    parser.add_argument("--format", choices=("json", "lines"), default="json")
    args = parser.parse_args(argv)

    result = run_honest_os_walk_accounting(args.root)
    if args.out is not None and result.get("status") != "DISABLED_BY_ENV":
        write_registry_atomic(args.out, result)

    if args.format == "lines" and "dashboard_2lines" in result:
        for line in result["dashboard_2lines"]:
            print(line)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
