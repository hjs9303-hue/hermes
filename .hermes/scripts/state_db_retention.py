#!/usr/bin/env python3
"""state_db_retention.py — state.db retention cleanup (90일 정책)"""
import os
import sys
import sqlite3
import shutil
import pathlib
import datetime

RETENTION_DAYS = 90
REGISTRY_PATH = os.environ.get("HERMES_ARTIFACT_REGISTRY", "")


def _normalized_hermes_home() -> pathlib.Path:
    home = pathlib.Path(os.environ.get("HERMES_HOME", "")).expanduser().resolve()
    parts = home.parts
    if ".hermes" in parts and "profiles" in parts:
        try:
            idx = parts.index(".hermes")
            return pathlib.Path(*parts[: idx + 1])
        except ValueError:
            pass
    return home


def _load_registry_retention() -> int:
    if not REGISTRY_PATH:
        return RETENTION_DAYS
    try:
        import json
        with open(REGISTRY_PATH) as f:
            data = json.load(f)
        state_cfg = data.get("artifacts", {}).get("*_state.db", {})
        ttl = state_cfg.get("ttl", "90d")
        return int("".join(filter(str.isdigit, str(ttl))) or RETENTION_DAYS)
    except Exception:
        return RETENTION_DAYS


HERMES_HOME = _normalized_hermes_home()
DB_DIR = HERMES_HOME / "runtime" / "state"  # V2: state.db lives in runtime/state/
ARCHIVE_DIR = DB_DIR / "archive"
ARCHIVE_DIR.mkdir(exist_ok=True)
cutoff = datetime.datetime.now() - datetime.timedelta(days=_load_registry_retention())
processed = 0
archived = 0
for db_file in sorted(DB_DIR.glob("*/state.db")):
    processed += 1
    try:
        stat = db_file.stat()
        mtime = datetime.datetime.fromtimestamp(stat.st_mtime)
        if mtime < cutoff:
            dest = ARCHIVE_DIR / f"{db_file.name}.{mtime.strftime('%Y%m%d')}"
            shutil.move(str(db_file), str(dest))
            archived += 1
            print(f"[archive] {db_file.name} -> {dest.name}")
    except Exception as e:
        print(f"[skip] {db_file.name}: {e}", file=sys.stderr)
# Attempt WAL compaction on the main state.db if it exists
    target_dbs = sorted(DB_DIR.glob("*/state.db"))
    for main_db in target_dbs:
        if main_db.exists():
            try:
                import sqlite3
                con = sqlite3.connect(str(main_db))
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                con.close()
                print(f"[retention] wal_checkpoint(TRUNCATE) done: {main_db.name}")
            except Exception as e:
                print(f"[retention] wal_checkpoint skipped: {main_db.name}: {e}", file=sys.stderr)
    print(f"[retention] processed={processed} archived={archived} cutoff={cutoff.date()}")
