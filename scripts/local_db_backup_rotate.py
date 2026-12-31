#!/usr/bin/env python3
"""T01 Local SQLite DB Backup & Rotation (local_db_backup_rotate.py)

Resolves T01 WARN (`backup_dir_age=7510.3m > 24h`) using SQLite's online
`Connection.backup()` API so active WAL/locked databases snapshot safely.

Safety guarantees:
- New DB / daemon / timer created: 0 (registers as 1 line in existing timer-hub)
- delete=0 (zero physical deletions; expired files are reported in archive_candidates only)
- 0o444 protected files modified: 0
- Instant 1-second rollback: ENV=0 or LOCAL_DB_BACKUP_ROTATE_V1=0

Existing timer-hub 1-line registration (no new systemd timer or daemon):
  python3 ~/.hermes/scripts/local_db_backup_rotate.py --backup-dir /mnt/nas_10tb/hermes/05_야간백업/sqlite_daily --retain-days 14
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MODULE_VERSION = "1.0.0-t01-rotate"
DEFAULT_HERMES_ROOT = Path(os.environ.get("HERMES_ROOT", str(Path.home() / ".hermes")))
DEFAULT_BACKUP_DIR = Path(
    os.environ.get("HERMES_NAS_MOUNT", "/mnt/nas_10tb")
) / "hermes" / "05_야간백업" / "sqlite_daily"

DEFAULT_DB_RELPATHS: Tuple[str, ...] = (
    "services/runtime/dashboard/data/study_review.db",
    "services/runtime/dashboard/data/unified_content.db",
    "state/queue.db",
)


def is_enabled(flag_name: str = "LOCAL_DB_BACKUP_ROTATE_V1") -> bool:
    """Return False when global ENV=0 or feature flag=0 (1-second rollback)."""
    for env_key in ("ENV", flag_name):
        raw = os.environ.get(env_key)
        if raw is not None and raw.strip().lower() in ("0", "false", "off", "no"):
            return False
    return True


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _decimal_minutes(seconds: float) -> str:
    val = (Decimal(str(max(seconds, 0.0))) / Decimal("60")).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return str(val)


def compute_backup_dir_age_m(backup_dir: Path, now_ts: Optional[float] = None) -> Optional[float]:
    """Compute newest backup file (or directory) age in minutes with Decimal rounding."""
    if not backup_dir.exists():
        return None
    now = time.time() if now_ts is None else now_ts
    latest_mtime: Optional[float] = None
    for p in backup_dir.rglob("*.db"):
        if not p.is_file():
            continue
        try:
            mt = p.stat().st_mtime
        except OSError:
            continue
        if latest_mtime is None or mt > latest_mtime:
            latest_mtime = mt
    if latest_mtime is None:
        try:
            latest_mtime = backup_dir.stat().st_mtime
        except OSError:
            return None
    return float(_decimal_minutes(now - latest_mtime))


def collect_archive_candidates(
    backup_dir: Path,
    retain_days: int = 14,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """List backup files older than retain_days WITHOUT deleting them (delete=0)."""
    now = time.time() if now_ts is None else now_ts
    cutoff = now - (retain_days * 86400)
    all_backups: List[Path] = []
    candidates: List[Dict[str, Any]] = []

    if backup_dir.is_dir():
        for p in sorted(backup_dir.rglob("*.db")):
            if not p.is_file():
                continue
            all_backups.append(p)
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime < cutoff:
                age_days = (Decimal(str(now - st.st_mtime)) / Decimal("86400")).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
                candidates.append(
                    {
                        "file": str(p.relative_to(backup_dir)),
                        "size_bytes": st.st_size,
                        "age_days": float(age_days),
                        "action": "ARCHIVE_CANDIDATE_ONLY_NO_DELETE",
                    }
                )

    return {
        "retain_days": retain_days,
        "total_backup_files": len(all_backups),
        "archive_candidate_count": len(candidates),
        "archive_candidate_fraction": f"{len(candidates)} / {len(all_backups)}",
        "archive_candidates": candidates,
        "delete_count": 0,
    }


def snapshot_sqlite_db(src_db: Path, dst_db: Path, busy_timeout_ms: int = 5000) -> Dict[str, Any]:
    """Safely snapshot a live SQLite DB using sqlite3 Connection.backup() API."""
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst_db.with_suffix(dst_db.suffix + ".tmp")

    src_uri = f"file:{src_db.as_posix()}?mode=ro"
    src_conn = sqlite3.connect(src_uri, uri=True, timeout=busy_timeout_ms / 1000.0)
    dst_conn = sqlite3.connect(str(tmp_dst), timeout=busy_timeout_ms / 1000.0)
    try:
        src_conn.backup(dst_conn, pages=256, sleep=0.01)
        dst_conn.commit()
        integrity_row = dst_conn.execute("PRAGMA integrity_check").fetchone()
        integrity = str(integrity_row[0]) if integrity_row else "unknown"
    finally:
        dst_conn.close()
        src_conn.close()

    os.replace(tmp_dst, dst_db)
    size_bytes = dst_db.stat().st_size
    return {
        "source": str(src_db),
        "snapshot": str(dst_db),
        "size_bytes": size_bytes,
        "sha256": _sha256_file(dst_db),
        "integrity_check": integrity,
        "ok": integrity.lower() == "ok" and size_bytes > 0,
    }


def run_backup_rotation(
    db_paths: Sequence[Path],
    backup_dir: Path,
    retain_days: int = 14,
    dry_run: bool = False,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Run daily SQLite backup rotation (delete=0, online lock-safe)."""
    if not is_enabled():
        return {
            "rollback": True,
            "module_version": MODULE_VERSION,
            "delete_count": 0,
            "backed_up_fraction": "0 / 0",
        }

    now = now_dt or datetime.now(timezone.utc)
    day_folder = backup_dir / now.strftime("%Y-%m-%d")
    ts_tag = now.strftime("%Y%m%d_%H%M%S")

    age_before_m = compute_backup_dir_age_m(backup_dir)
    snapshots: List[Dict[str, Any]] = []
    missing: List[str] = []
    errors: List[Dict[str, str]] = []

    for db in db_paths:
        p = Path(db)
        if not p.is_file():
            missing.append(str(p))
            continue
        dst = day_folder / f"{p.stem}_{ts_tag}.db"
        if dry_run:
            snapshots.append(
                {
                    "source": str(p),
                    "planned_snapshot": str(dst),
                    "dry_run": True,
                    "ok": True,
                }
            )
            continue
        try:
            snap = snapshot_sqlite_db(p, dst)
            snapshots.append(snap)
        except Exception as exc:
            errors.append({"source": str(p), "error": f"{type(exc).__name__}: {exc}"})

    # Touch backup_dir mtime via manifest append when not dry_run
    manifest_path = backup_dir / "backup_manifest.jsonl"
    ok_count = sum(1 for s in snapshots if s.get("ok"))
    candidate_count = len(db_paths)

    if not dry_run and snapshots:
        backup_dir.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backed_up_fraction": f"{ok_count} / {candidate_count}",
            "delete_count": 0,
            "snapshots": [
                {"snapshot": s.get("snapshot"), "sha256": s.get("sha256"), "ok": s.get("ok")}
                for s in snapshots
            ],
        }
        with manifest_path.open("a", encoding="utf-8") as mf:
            mf.write(json.dumps(entry, ensure_ascii=False) + "\n")

    age_after_m = compute_backup_dir_age_m(backup_dir)
    retention = collect_archive_candidates(backup_dir, retain_days=retain_days)

    return {
        "rollback": False,
        "module_version": MODULE_VERSION,
        "dry_run": dry_run,
        "backup_dir": str(backup_dir),
        "timestamp_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backed_up_count": ok_count,
        "target_db_count": candidate_count,
        "backed_up_fraction": f"{ok_count} / {candidate_count}",
        "missing_dbs": missing,
        "errors": errors,
        "snapshots": snapshots,
        "backup_dir_age_before_m": age_before_m,
        "backup_dir_age_m": age_after_m,
        "stale_over_24h": (age_after_m is None or age_after_m > 1440.0),
        "retention": retention,
        "delete_count": 0,
        "timer_hub_1line": (
            "python3 ~/.hermes/scripts/local_db_backup_rotate.py "
            f"--backup-dir {backup_dir} --retain-days {retain_days}"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="T01 핵심 SQLite DB 안전 스냅샷(backup API) 일 1회 회전 저장기 (delete=0)"
    )
    parser.add_argument(
        "--hermes-root",
        default=str(DEFAULT_HERMES_ROOT),
        help="HERMES_ROOT 경로",
    )
    parser.add_argument(
        "--db",
        action="append",
        default=[],
        help="백업 대상 SQLite DB 경로 (복수 지정 가능; 미지정 시 핵심 3종 기본)",
    )
    parser.add_argument(
        "--backup-dir",
        default=str(DEFAULT_BACKUP_DIR),
        help="회전 백업 저장 디렉터리",
    )
    parser.add_argument(
        "--retain-days",
        type=int,
        default=14,
        help="아카이브 후보 보고 기준 일수 (delete=0: 자동 삭제 안 함)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="파일 쓰기 없이 계획 및 아카이브 후보만 점검",
    )
    args = parser.parse_args()

    if not is_enabled():
        print(json.dumps({"rollback": True, "delete_count": 0}, ensure_ascii=False))
        return 0

    root = Path(args.hermes_root)
    dbs = [Path(p) for p in args.db] if args.db else [root / rel for rel in DEFAULT_DB_RELPATHS]
    report = run_backup_rotation(
        db_paths=dbs,
        backup_dir=Path(args.backup_dir),
        retain_days=args.retain_days,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not report.get("errors") else 1


if __name__ == "__main__":
    raise SystemExit(main())
