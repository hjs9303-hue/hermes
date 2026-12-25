#!/usr/bin/env python3
"""research.db usage daily rollup + 30-day TTL retention (261223-CORE-067).

Defaults to --dry-run (delete=0). Use --apply to create usage_daily_summary,
back up via SQLite Online Backup API + SHA-256, roll up rows older than --days,
verify count invariants, and VACUUM if rows were pruned.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

DEFAULT_DB = Path("/home/fred9303/.hermes/data/research.db")
DEFAULT_BACKUP_DIR = Path("/home/fred9303/.hermes/backups/research_db")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def online_backup(src_db: Path, backup_dir: Path) -> tuple[Path, str]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = backup_dir / f"{src_db.stem}_{stamp}{src_db.suffix}"
    with sqlite3.connect(str(src_db), timeout=10.0) as src:
        with sqlite3.connect(str(dst), timeout=10.0) as bkp:
            src.backup(bkp)
    digest = sha256_file(dst)
    (dst.with_suffix(dst.suffix + ".sha256")).write_text(f"{digest}  {dst.name}\n", encoding="utf-8")
    return dst, digest


def ensure_summary_table(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS usage_daily_summary (
            day TEXT NOT NULL,
            app TEXT NOT NULL,
            event_type TEXT NOT NULL,
            total_count INTEGER NOT NULL,
            PRIMARY KEY (day, app, event_type)
        );
        """
    )


def run_rollup(db_path: Path, days: int, backup_dir: Path, apply: bool) -> dict:
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    cutoff_day = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    db_size = db_path.stat().st_size
    free_bytes = shutil.disk_usage(db_path.parent).free
    space_ok = free_bytes >= db_size * 2

    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        orig_total = conn.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
        old_count = conn.execute(
            "SELECT COUNT(*) FROM usage WHERE substr(ts, 1, 10) < ?",
            (cutoff_day,),
        ).fetchone()[0]
        recent_count = orig_total - old_count
        has_summary = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_daily_summary'"
            ).fetchone()
        )
        existing_summary_sum = (
            conn.execute("SELECT COALESCE(SUM(total_count), 0) FROM usage_daily_summary").fetchone()[0]
            if has_summary
            else 0
        )

    result = {
        "ok": True,
        "mode": "apply" if apply else "dry_run",
        "db_path": str(db_path),
        "cutoff_day": cutoff_day,
        "days_protected": days,
        "orig_total": orig_total,
        "old_rows_eligible": old_count,
        "recent_rows_protected": recent_count,
        "existing_summary_sum": existing_summary_sum,
        "deleted_rows": 0,
        "vacuumed": False,
        "space_ok_2x": space_ok,
        "integrity_check": "skipped_dry_run",
    }

    if not apply:
        return result

    if old_count > 0:
        if not space_ok:
            raise RuntimeError(
                f"Insufficient disk space for safe backup/VACUUM: free={free_bytes}, need>={db_size * 2}"
            )
        bkp_path, bkp_sha = online_backup(db_path, backup_dir)
        result["backup_path"] = str(bkp_path)
        result["backup_sha256"] = bkp_sha

    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        ensure_summary_table(conn)
        for _attempt in range(6):
            try:
                conn.execute("BEGIN IMMEDIATE;")
                break
            except sqlite3.OperationalError as _e:
                if "locked" in str(_e).lower() and _attempt < 5:
                    time.sleep(5)
                    continue
                raise
        try:
            # Roll up all days currently present in usage idempotently
            conn.execute(
                """
                INSERT INTO usage_daily_summary (day, app, event_type, total_count)
                SELECT substr(ts, 1, 10) AS day, path AS app, outcome AS event_type, COUNT(*) AS cnt
                FROM usage
                GROUP BY day, app, event_type
                ON CONFLICT(day, app, event_type)
                DO UPDATE SET total_count = excluded.total_count;
                """
            )
            new_summary_sum = conn.execute(
                "SELECT COALESCE(SUM(total_count), 0) FROM usage_daily_summary"
            ).fetchone()[0]
            result["new_summary_sum"] = new_summary_sum

            if old_count > 0:
                old_summary_sum = conn.execute(
                    """
                    SELECT COALESCE(SUM(total_count), 0)
                    FROM usage_daily_summary
                    WHERE day < ?
                    """,
                    (cutoff_day,),
                ).fetchone()[0]
                if old_summary_sum < old_count:
                    raise RuntimeError(
                        f"Rollup count mismatch before delete: summary={old_summary_sum} < old_count={old_count}"
                    )
                cur = conn.execute("DELETE FROM usage WHERE substr(ts, 1, 10) < ?", (cutoff_day,))
                deleted = cur.rowcount
                remaining = conn.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
                if remaining != orig_total - deleted:
                    raise RuntimeError("Post-delete invariant failed")
                result["deleted_rows"] = deleted
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        if result["deleted_rows"] > 0:
            conn.execute("VACUUM;")
            result["vacuumed"] = True
        ic = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        result["integrity_check"] = ic
        if ic != "ok":
            raise RuntimeError(f"integrity_check failed: {ic}")

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Roll up research.db usage rows older than N days.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--apply", action="store_true", help="Actually create summary table, back up, and roll up.")
    args = parser.parse_args()

    res = run_rollup(args.db, args.days, args.backup_dir, args.apply)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
