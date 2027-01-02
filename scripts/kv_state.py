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


def kv_guard_enabled(env=None) -> bool:
    """270102 SEC⑤ 스위치. KV_STATE_GUARD_V1=0 이면 write-if-changed·충돌 검사 비활성(1초 롤백)."""
    _env = env if env is not None else os.environ
    return str(_env.get("KV_STATE_GUARD_V1", "1")).strip() != "0"


def _db_file_path(db_path: str | Path | None = None) -> Path:
    return Path(db_path) if db_path else DEFAULT_DB_PATH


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
    """Write key -> JSON value into kv_state.

    270102 SEC⑤(KV_STATE_GUARD_V1): 이미 저장된 값·TTL 이 그대로면 UPSERT 를 건너뛴다(write if changed).
    단, 양수 TTL 은 호출할 때마다 만료시각을 갱신하는 계약이므로 같은 값이라도 쓴다.
    반환값(bool)과 시그니처는 예전 그대로다. KV_STATE_GUARD_V1=0 이면 항상 쓴다(롤백).
    """
    payload = json.dumps(value, ensure_ascii=False)
    now_iso = _now_iso()
    ttl_val = int(ttl_sec) if ttl_sec is not None else None
    conn = _connect(db_path)
    try:
        if kv_guard_enabled() and (ttl_val is None or ttl_val <= 0):
            row = conn.execute(
                "SELECT value_json, ttl_sec FROM kv_state WHERE key = ?", (key,)
            ).fetchone()
            if row is not None and row[0] == payload and (row[1] is None or int(row[1]) <= 0):
                return True  # 동일 값 · 비TTL → 불필요 저장 생략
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


def kv_get_meta(key: str, db_path: str | Path | None = None) -> dict | None:
    """키의 버전(updated_at)·TTL·DB 파일 mtime 메타만 읽는다(읽기 전용 · 값은 안 돌려줌)."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT value_json, updated_at, ttl_sec FROM kv_state WHERE key = ?", (key,)
        ).fetchone()
    finally:
        conn.close()
    p = _db_file_path(db_path)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = None
    if row is None:
        return None
    value_json, updated_at, ttl_sec = row
    dt = _parse_iso(updated_at)
    age = None if dt is None else max(0.0, (_now_dt() - dt).total_seconds())
    expired = bool(ttl_sec is not None and int(ttl_sec) > 0 and age is not None and age > int(ttl_sec))
    return {
        "key": key, "updated_at": updated_at, "ttl_sec": ttl_sec,
        "age_sec": None if age is None else round(age, 1),
        "ttl_expired": expired, "db_mtime": mtime,
    }


def kv_check_state(
    key: str,
    *,
    seen_updated_at: str | None = None,
    max_age_sec: float | None = None,
    expected_db_mtime: float | None = None,
    db_path: str | Path | None = None,
) -> dict:
    """동시 기록 충돌(버전 불일치)·오래된 상태(updated_at 경과/mtime 변화) 검사 헬퍼(읽기 전용).

    - seen_updated_at: 호출자가 마지막으로 본 updated_at(버전). 다르거나 행이 사라졌으면 conflict=True.
    - max_age_sec: updated_at 이후 이 시간을 넘었거나 행이 없으면 stale=True.
    - expected_db_mtime: 그때 본 DB 파일 mtime. 지금 mtime 과 다르면 db_changed=True(다른 기록자 있었음).
    - 강제 차단하지 않는다 — 판정만 돌려준다. KV_STATE_GUARD_V1=0 이면 enabled=False.
    """
    if not kv_guard_enabled():
        return {"enabled": False, "ok": False, "read_only": True,
                "reason": "KV_STATE_GUARD_V1=0 (롤백)", "key": key}
    meta = kv_get_meta(key, db_path=db_path)
    exists = meta is not None
    cur_ver = meta["updated_at"] if exists else None
    conflict = bool(seen_updated_at is not None and (not exists or str(cur_ver) != str(seen_updated_at)))
    age = meta["age_sec"] if exists else None
    if max_age_sec is None:
        stale = False
    else:
        stale = bool(not exists or age is None or float(age) > float(max_age_sec))
    db_mtime = meta["db_mtime"] if exists else None
    if db_mtime is None:
        try:
            db_mtime = _db_file_path(db_path).stat().st_mtime
        except OSError:
            db_mtime = None
    db_changed = None
    if expected_db_mtime is not None and db_mtime is not None:
        db_changed = abs(float(db_mtime) - float(expected_db_mtime)) > 1e-6
    return {
        "enabled": True, "ok": True, "read_only": True, "key": key,
        "exists": exists, "conflict": conflict, "stale": stale,
        "current_updated_at": cur_ver, "seen_updated_at": seen_updated_at,
        "age_sec": age, "db_mtime": db_mtime, "db_changed": db_changed,
        "ttl_expired": bool(meta["ttl_expired"]) if exists else None,
    }


def kv_compare_and_set(
    key: str,
    value,
    expected_updated_at: str | None = None,
    ttl_sec: int | None = None,
    db_path: str | Path | None = None,
) -> dict:
    """버전이 일치할 때만 쓰는 조건부 저장(CAS) — 동시 기록 충돌을 호출자가 안전하게 감지한다.

    expected_updated_at=None 이면 '키가 아직 없어야 함(신규 생성)' 을 뜻한다.
    반환: {enabled, ok, conflict, written, current_updated_at, expected_updated_at, updated_at}.
    KV_STATE_GUARD_V1=0 이면 조건 없이 kv_set 으로 폴백한다(롤백).
    """
    if not kv_guard_enabled():
        return {"enabled": False, "ok": bool(kv_set(key, value, ttl_sec=ttl_sec, db_path=db_path)),
                "conflict": False, "written": True,
                "current_updated_at": None, "expected_updated_at": expected_updated_at,
                "updated_at": None}
    payload = json.dumps(value, ensure_ascii=False)
    now_iso = _now_iso()
    ttl_val = int(ttl_sec) if ttl_sec is not None else None
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT updated_at FROM kv_state WHERE key = ?", (key,)
        ).fetchone()
        cur = row[0] if row is not None else None
        mismatch = (expected_updated_at is None and cur is not None) or \
                   (expected_updated_at is not None and (cur is None or str(cur) != str(expected_updated_at)))
        if mismatch:
            conn.rollback()
            return {"enabled": True, "ok": False, "conflict": True, "written": False,
                    "current_updated_at": cur, "expected_updated_at": expected_updated_at,
                    "updated_at": cur}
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
        return {"enabled": True, "ok": True, "conflict": False, "written": True,
                "current_updated_at": cur, "expected_updated_at": expected_updated_at,
                "updated_at": now_iso}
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
        # 270102 SEC⑤: write if changed — 같은 값 재저장은 updated_at 을 안 바꿈
        assert kv_set("test:same", {"v": 1}, db_path=db) is True
        _m1 = kv_get_meta("test:same", db_path=db)
        time.sleep(0.01)
        assert kv_set("test:same", {"v": 1}, db_path=db) is True
        _m2 = kv_get_meta("test:same", db_path=db)
        assert _m1["updated_at"] == _m2["updated_at"], "same value must skip write"
        # 버전 충돌·오래된 상태 검사
        _chk = kv_check_state("test:same", seen_updated_at="1999-01-01T00:00:00+09:00", max_age_sec=-1.0, db_path=db)
        assert _chk["enabled"] and _chk["conflict"] is True and _chk["stale"] is True
        # CAS: 맞는 버전이면 쓰고, 다른 버전이면 충돌
        _cas1 = kv_compare_and_set("test:cas", {"n": 1}, expected_updated_at=None, db_path=db)
        assert _cas1["ok"] and _cas1["written"]
        _cas2 = kv_compare_and_set("test:cas", {"n": 2}, expected_updated_at="1999-01-01T00:00:00+09:00", db_path=db)
        assert _cas2["conflict"] is True and not _cas2["written"]
        _cas3 = kv_compare_and_set("test:cas", {"n": 3}, expected_updated_at=_cas1["updated_at"], db_path=db)
        assert not _cas3["conflict"] and kv_get("test:cas", db_path=db) == {"n": 3}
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
