#!/usr/bin/env python3
"""Unified WAL-backed key-value state helper for ~/.hermes/state.db.

Provides a single `kv_state` table with JSON fallback compatibility so scripts
can migrate away from scattered state/*.json files without breaking legacy
readers. Bot-isolated profile state (`profiles/<bot>/state.db`) remains separate.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
_REAL_ROOT_DB = Path("/home/fred9303/.hermes/state.db")
DEFAULT_DB_PATH = Path(
    os.environ.get(
        "HERMES_STATE_DB",
        str(_REAL_ROOT_DB if _REAL_ROOT_DB.parent.is_dir() else Path.home() / ".hermes" / "state.db"),
    )
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kv_state (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    ttl_sec INTEGER
);
"""


def _now_dt() -> datetime:
    return datetime.now(KST)


def _now_iso() -> str:
    return _now_dt().isoformat()


def _parse_iso(ts: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.astimezone(KST)
    except Exception:
        return None


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    if os.environ.get("HERMES_SQLITE_TUNE", "1") != "0":  # 261226 133탄 심화2탄: 연결당 PRAGMA (HERMES_SQLITE_TUNE=0 1초 롤백)
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA cache_size=-4096;")
    conn.execute(_SCHEMA_SQL)
    conn.commit()
    return conn


def ensure_schema(db_path: str | Path | None = None) -> str:
    """Ensure kv_state exists in state.db and return journal_mode."""
    conn = _connect(db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        return str(mode)
    finally:
        conn.close()


def _read_json_fallback(fallback_json_path: str | Path | None, default=None):
    if not fallback_json_path:
        return default
    p = Path(fallback_json_path)
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def kv_get(
    key: str,
    default=None,
    fallback_json_path: str | Path | None = None,
    db_path: str | Path | None = None,
):
    """Read key from kv_state, falling back to fallback_json_path if missing/expired."""
    try:
        conn = _connect(db_path)
        try:
            row = conn.execute(
                "SELECT value_json, updated_at, ttl_sec FROM kv_state WHERE key = ?",
                (key,),
            ).fetchone()
        finally:
            conn.close()
        if row is not None:
            value_json, updated_at, ttl_sec = row
            if ttl_sec is not None and int(ttl_sec) > 0:
                dt = _parse_iso(updated_at)
                if dt is None or (_now_dt() - dt).total_seconds() > int(ttl_sec):
                    return _read_json_fallback(fallback_json_path, default)
            return json.loads(value_json)
    except Exception:
        pass
    return _read_json_fallback(fallback_json_path, default)


def kv_set(
    key: str,
    value,
    ttl_sec: int | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Write key -> JSON value into kv_state."""
    payload = json.dumps(value, ensure_ascii=False)
    now_iso = _now_iso()
    ttl_val = int(ttl_sec) if ttl_sec is not None else None
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO kv_state (key, value_json, updated_at, ttl_sec)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at,
                ttl_sec = excluded.ttl_sec
            """,
            (key, payload, now_iso, ttl_val),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def kv_delete(key: str, db_path: str | Path | None = None) -> bool:
    """Delete key from kv_state."""
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM kv_state WHERE key = ?", (key,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def kv_list(prefix: str = "", db_path: str | Path | None = None) -> list[dict]:
    """List keys matching optional prefix."""
    conn = _connect(db_path)
    try:
        if prefix:
            rows = conn.execute(
                "SELECT key, value_json, updated_at, ttl_sec FROM kv_state WHERE key LIKE ? ORDER BY key",
                (prefix + "%",),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT key, value_json, updated_at, ttl_sec FROM kv_state ORDER BY key"
            ).fetchall()
    finally:
        conn.close()
    out = []
    for k, vj, ua, ttl in rows:
        try:
            val = json.loads(vj)
        except Exception:
            val = vj
        out.append({"key": k, "value": val, "updated_at": ua, "ttl_sec": ttl})
    return out


def record_collector_heartbeat(
    source: str,
    fetched_count: int,
    error: str | None = None,
    db_path: str | Path | None = None,
) -> dict:
    """Record 0-token collector heartbeat in kv_state (`collector:hb:<source>`)."""
    key = f"collector:hb:{source}"
    prev = kv_get(key, default={}, db_path=db_path)
    if not isinstance(prev, dict):
        prev = {}
    now_iso = _now_iso()
    cnt = max(0, int(fetched_count or 0))
    if cnt > 0:
        last_ok_ts = now_iso
        consec_zero = 0
        last_error = str(error)[:200] if error else ""
    else:
        last_ok_ts = prev.get("last_ok_ts") or ""
        consec_zero = int(prev.get("consecutive_zero_count") or 0) + 1
        last_error = str(error)[:200] if error else prev.get("last_error") or "fetched_count=0"
    rec = {
        "source": source,
        "last_run_ts": now_iso,
        "last_ok_ts": last_ok_ts,
        "fetched_count": cnt,
        "consecutive_zero_count": consec_zero,
        "last_error": last_error,
    }
    kv_set(key, rec, db_path=db_path)
    return rec


def selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        db = td_path / "test_state.db"
        fb = td_path / "legacy.json"
        fb.write_text(json.dumps({"legacy": True, "count": 7}), encoding="utf-8")

        mode = ensure_schema(db)
        assert mode.lower() == "wal", f"expected wal, got {mode}"
        # Fallback when key absent
        assert kv_get("missing:key", fallback_json_path=fb, db_path=db) == {"legacy": True, "count": 7}
        # Set and get
        assert kv_set("test:alpha", {"ok": True, "n": 42}, db_path=db) is True
        assert kv_get("test:alpha", fallback_json_path=fb, db_path=db) == {"ok": True, "n": 42}
        # List
        items = kv_list("test:", db_path=db)
        assert len(items) == 1 and items[0]["key"] == "test:alpha"
        # TTL expiry falls back
        assert kv_set("test:ttl", {"fresh": True}, ttl_sec=1, db_path=db) is True
        time.sleep(1.2)
        assert kv_get("test:ttl", default={"expired": True}, db_path=db) == {"expired": True}
        # Delete
        assert kv_delete("test:alpha", db_path=db) is True
        assert kv_get("test:alpha", default=None, db_path=db) is None
        # Heartbeat contract
        hb1 = record_collector_heartbeat("naver_cafe", 0, error="cookie expired", db_path=db)
        assert hb1["consecutive_zero_count"] == 1 and hb1["last_ok_ts"] == ""
        hb2 = record_collector_heartbeat("naver_cafe", 0, error="cookie expired", db_path=db)
        assert hb2["consecutive_zero_count"] == 2
        hb3 = record_collector_heartbeat("naver_cafe", 5, db_path=db)
        assert hb3["consecutive_zero_count"] == 0 and hb3["last_ok_ts"] != ""
    print("KV_STATE_SELFTEST_OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Manage kv_state in ~/.hermes/state.db")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--db", default=None)
    sub = ap.add_subparsers(dest="cmd")

    p_get = sub.add_parser("get")
    p_get.add_argument("key")
    p_get.add_argument("--fallback", default=None)

    p_set = sub.add_parser("set")
    p_set.add_argument("key")
    p_set.add_argument("value_json")
    p_set.add_argument("--ttl", type=int, default=None)

    p_del = sub.add_parser("del")
    p_del.add_argument("key")

    p_list = sub.add_parser("list")
    p_list.add_argument("--prefix", default="")

    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.cmd == "get":
        val = kv_get(args.key, fallback_json_path=args.fallback, db_path=args.db)
        print(json.dumps(val, ensure_ascii=False))
        return 0
    if args.cmd == "set":
        val = json.loads(args.value_json)
        kv_set(args.key, val, ttl_sec=args.ttl, db_path=args.db)
        print("OK")
        return 0
    if args.cmd == "del":
        print("DELETED" if kv_delete(args.key, db_path=args.db) else "NOT_FOUND")
        return 0
    if args.cmd == "list":
        print(json.dumps(kv_list(args.prefix, db_path=args.db), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
