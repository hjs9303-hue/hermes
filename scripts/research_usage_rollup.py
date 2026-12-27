#!/usr/bin/env python3
"""research.db usage daily observation: no raw deletion or schema change.

Default read-only counts; --apply preserves history and advances recent observed
raw-key counts monotonically. Existing history overlap is not an exact aggregate.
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
from typing import Any, Mapping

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
    """No-loss containment: recent raw-count lower bounds, no historical merge."""
    if os.environ.get("RESEARCH_USAGE_ROLLUP_V1", "1") == "0":
        return {"ok": True, "status": "SKIPPED_ENV0", "deleted_rows": 0, "vacuumed": False, "aggregate_exact": False}
    if not db_path.is_file():
        raise FileNotFoundError(f"DB not found: {db_path}")
    if type(days) is not int or days <= 0:
        raise ValueError("positive native integer days required")
    as_of = datetime.datetime.now().astimezone()
    today = as_of.date().isoformat()
    recent_start = (as_of.date() - datetime.timedelta(days=1)).isoformat()
    tomorrow = (as_of.date() + datetime.timedelta(days=1)).isoformat()
    cutoff = (as_of.date() - datetime.timedelta(days=days)).isoformat()
    offset = as_of.strftime("%z")
    offset = offset[:3] + ":" + offset[3:] if len(offset) == 5 else ""
    mode = "rw" if apply is True else "ro"
    conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=5.0)
    result = {"ok": False, "mode": "apply" if apply is True else "dry_run",
              "db_path": str(db_path), "cutoff_day": cutoff, "days_protected": days,
              "as_of": as_of.isoformat(), "recent_start_day": recent_start, "recent_end_day": today,
              "deleted_rows": 0, "vacuumed": False, "aggregate_exact": False,
              "integrity_check": "not_run_no_raw_mutation", "retention": "raw_preserved",
              "inserted_observed_buckets": 0, "increased_observed_buckets": 0, "equal_observed_buckets": 0,
              "ambiguous_buckets": 0, "invalid_buckets": 0, "summary_only_buckets": 0,
              "lossless_rollup_v1": _flag_enabled("LOSSLESS_ROLLUP_V1", default="1"),
              "historical_scope": "before recent_start retained; not compared"}
    deadline = time.monotonic() + 5.0
    try:
        conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
        conn.execute("BEGIN IMMEDIATE" if apply is True else "BEGIN")
        total, old_count = conn.execute(
            "SELECT COUNT(*),COALESCE(SUM(CASE WHEN substr(ts,1,10)<? THEN 1 ELSE 0 END),0) FROM usage",
            (cutoff,)).fetchone()
        result.update(orig_total=total, old_rows_eligible=old_count,
                      recent_rows_protected=total-old_count,
                      age_scope_note="lexical non-old count includes unclassified timestamps; all raw rows preserved; no complete age classification")
        has_summary = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_daily_summary'").fetchone())
        result["existing_summary_sum"] = conn.execute("SELECT COALESCE(SUM(total_count),0) FROM usage_daily_summary").fetchone()[0] if has_summary else None
        if apply is not True:
            result.update(ok=True,status="DRY_RUN_RAW_COUNTS_NO_EXACT_AGGREGATE")
            conn.rollback()
            return result
        if not has_summary or not offset or conn.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='usage_daily_summary' LIMIT 1").fetchone():
            result["status"]="HOLD_EXISTING_SUMMARY_SCOPE_OR_TRIGGER"
            conn.rollback()
            return result
        # Complete recent-day raw groups, never a partial tail or cross-day sum.
        # Existing MAX projection is a lower bound; uncertain history stays untouched.
        groups = conn.execute("""SELECT substr(ts,1,10),path,outcome,COUNT(*),
            SUM(CASE WHEN typeof(ts)='text' AND substr(ts,1,10) IN (?,?)
                AND substr(ts,-6)=? AND julianday(ts) IS NOT NULL
                AND julianday(ts)<=julianday(?) THEN 0 ELSE 1 END)
            FROM usage WHERE ts>=? AND ts<? GROUP BY substr(ts,1,10),path,outcome""",
            (recent_start,today,offset,as_of.isoformat(),recent_start,tomorrow)).fetchall()
        raw_keys={(day,app,event) for day,app,event,n,invalid in groups}
        for (day,app,event) in conn.execute("SELECT day,app,event_type FROM usage_daily_summary WHERE day>=? AND day<=?",
                                           (recent_start,today)):
            if (day,app,event) not in raw_keys:
                result["summary_only_buckets"]+=1
        for day,app,event,n,invalid in groups:
            if (day not in (recent_start,today) or type(app) is not str or not app.strip()
                    or type(event) is not str or not event.strip()
                    or type(n) is not int or n<=0 or invalid!=0):
                result["invalid_buckets"]+=1
                continue
            existing=conn.execute("SELECT total_count FROM usage_daily_summary WHERE day=? AND app=? AND event_type=?",
                                  (day,app,event)).fetchone()
            if existing is None:
                conn.execute("INSERT INTO usage_daily_summary(day,app,event_type,total_count) VALUES(?,?,?,?)",
                             (day,app,event,n))
                check=conn.execute("SELECT total_count FROM usage_daily_summary WHERE day=? AND app=? AND event_type=?",
                                   (day,app,event)).fetchone()
                if check is None or type(check[0]) is not int or check[0]!=n:
                    raise RuntimeError("inserted observed bucket readback failed")
                result["inserted_observed_buckets"]+=1
            elif type(existing[0]) is int and existing[0]==n:
                result["equal_observed_buckets"]+=1
            elif type(existing[0]) is int and 0<=existing[0]<n:
                # Normal observation increase: max(old, raw), never add or decrease.
                cur=conn.execute("UPDATE usage_daily_summary SET total_count=? WHERE day=? AND app=? AND event_type=? AND total_count=?",
                                 (n,day,app,event,existing[0]))
                check=conn.execute("SELECT total_count FROM usage_daily_summary WHERE day=? AND app=? AND event_type=?",
                                   (day,app,event)).fetchone()
                if cur.rowcount!=1 or check is None or type(check[0]) is not int or check[0]!=n:
                    raise RuntimeError("advanced observed bucket readback failed")
                result["increased_observed_buckets"]+=1
            else:
                # Reverse/malformed counts may include disjoint history; preserve both.
                result["ambiguous_buckets"]+=1
        result["new_summary_sum"]=conn.execute("SELECT COALESCE(SUM(total_count),0) FROM usage_daily_summary").fetchone()[0]
        result["summary_note"]="stored lower-bound projection only, not exact global aggregate or verified reuse"
        partial=bool(result["invalid_buckets"] or result["ambiguous_buckets"] or result["summary_only_buckets"])
        result.update(ok=not partial,status="CONTAINMENT_PARTIAL_AMBIGUOUS" if partial else "CONTAINMENT_OBSERVED_KEYS")
        conn.commit()
        # PATCH_C2 Part A wired to this existing --apply caller (261227-223):
        # additive WAL ledger on top of the MAX projection above. Rollback:
        # LOSSLESS_ROLLUP_V1=0 -> skip this block (old MAX-only behaviour).
        if _flag_enabled("LOSSLESS_ROLLUP_V1", default="1"):
            deadline = time.monotonic() + 120.0  # fresh bound for the additive phase
            init_lossless_rollup_schema(conn)
            lossless = ingest_recent_usage_lossless(
                conn,
                recent_start=recent_start,
                window_end=tomorrow,
                today=today,
                offset=offset,
                as_of_iso=as_of.isoformat(),
            )
            result["lossless_rollup"] = lossless
            if lossless["conflicts"] or lossless["error"]:
                result["ok"] = False
                result["status"] = ("HOLD_LOSSLESS_CONFLICT" if lossless["conflicts"]
                                    else "HOLD_LOSSLESS_ERROR")
        else:
            result["lossless_rollup"] = {"enabled": False, "status": "ROLLBACK_NOOP"}
        return result
    except sqlite3.OperationalError:
        conn.rollback()
        result["inserted_observed_buckets"]=0
        result["increased_observed_buckets"]=0
        result.update(ok=False,status="HOLD_BOUNDED_READ_OR_LOCK_UNKNOWN")
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# PATCH_C2_LOSSLESS_ROLLUP_AND_SKILL_INDEX_V1_20261227 (261227-223)
# Part A - lossless additive research_usage rollup: WAL ingestion, SHA-256
#   payload_hash dedupe (identical replay -> DUPLICATE_IGNORED), late/out-of-order
#   additive bucket sums with min/max timestamps, conflicting payload ->
#   HOLD_CONFLICT (zero overwrite). Rollback flag LOSSLESS_ROLLUP_V1=0 ->
#   safe ROLLBACK_NOOP, zero DELETE/VACUUM. Default ON so the existing daily
#   --apply caller (timer_hub research-usage-rollup) gets the lossless ledger
#   right away without extra config; the MAX projection above stays untouched.
#   Live mapping: bucket_key = "day|app|event_type" over usage_daily_summary,
#   source_event_id = "usage:<usage.id>" for raw rows; tables live in the same
#   research.db (no new DB, no folder).
# Part B - fail-closed canonical asset lookup over a skills/checkers registry
#   (Mapping or JSON path). Reference lookups never increment verified_reuse.
#   Rollback flag ASSET_LOOKUP_INDEX_V1 (default "0" -> safe ROLLBACK_NOOP).
# ---------------------------------------------------------------------------


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _canonical_payload_hash(payload: Mapping[str, Any]) -> str:
    normalized = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _flag_enabled(
    env_name: str, explicit_flag: str | int | bool | None = None, default: str = "0"
) -> bool:
    if explicit_flag is None:
        raw = os.environ.get(env_name, default)
    elif isinstance(explicit_flag, bool):
        return explicit_flag
    else:
        raw = str(explicit_flag)
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def init_lossless_rollup_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS research_usage_events (
            source_event_id TEXT PRIMARY KEY,
            bucket_key      TEXT NOT NULL,
            asset_id        TEXT NOT NULL,
            event_ts        TEXT NOT NULL,
            delta_count     INTEGER NOT NULL,
            payload_hash    TEXT NOT NULL,
            payload_json    TEXT NOT NULL,
            ingested_at     TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS research_usage_rollup (
            bucket_key      TEXT PRIMARY KEY,
            asset_id        TEXT NOT NULL,
            total_count     INTEGER NOT NULL DEFAULT 0,
            bucket_revision INTEGER NOT NULL DEFAULT 0,
            first_seen_at   TEXT NOT NULL,
            last_event_at   TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS research_usage_conflicts (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            source_event_id TEXT NOT NULL,
            existing_hash   TEXT NOT NULL,
            incoming_hash   TEXT NOT NULL,
            status          TEXT NOT NULL,
            detected_at     TEXT NOT NULL
        );
        """
    )
    conn.commit()


def upsert_lossless_usage_event(
    conn: sqlite3.Connection,
    *,
    source_event_id: str,
    bucket_key: str,
    asset_id: str,
    event_ts: str,
    delta_count: int = 1,
    metadata: Mapping[str, Any] | None = None,
    flag: str | int | bool | None = None,
) -> dict[str, Any]:
    # 1-second rollback: LOSSLESS_ROLLUP_V1=0 -> ROLLBACK_NOOP. Default ON so
    # the existing --apply caller benefits without extra configuration.
    if not _flag_enabled("LOSSLESS_ROLLUP_V1", flag, default="1"):
        return {
            "status": "ROLLBACK_NOOP",
            "applied": False,
            "source_event_id": source_event_id,
            "bucket_key": bucket_key,
            "delete_count": 0,
        }

    if not source_event_id or not bucket_key or not asset_id or not event_ts:
        raise ValueError("source_event_id, bucket_key, asset_id, and event_ts are required")
    if delta_count < 0:
        raise ValueError("delta_count must be non-negative for lossless additive rollup")

    canonical_payload = {
        "source_event_id": source_event_id,
        "bucket_key": bucket_key,
        "asset_id": asset_id,
        "event_ts": event_ts,
        "delta_count": delta_count,
        "metadata": dict(metadata) if metadata else {},
    }
    payload_hash = _canonical_payload_hash(canonical_payload)
    payload_json = json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False)
    now_iso = _utc_now_iso()

    conn.execute("BEGIN IMMEDIATE;")
    try:
        existing = conn.execute(
            "SELECT payload_hash, bucket_key FROM research_usage_events WHERE source_event_id = ?;",
            (source_event_id,),
        ).fetchone()

        if existing is not None:
            existing_hash, existing_bucket = existing[0], existing[1]
            if existing_hash == payload_hash:
                rollup_row = conn.execute(
                    "SELECT total_count, bucket_revision FROM research_usage_rollup WHERE bucket_key = ?;",
                    (existing_bucket,),
                ).fetchone()
                conn.commit()
                return {
                    "status": "DUPLICATE_IGNORED",
                    "applied": False,
                    "double_count_prevented": True,
                    "source_event_id": source_event_id,
                    "bucket_key": existing_bucket,
                    "total_count": rollup_row[0] if rollup_row else None,
                    "bucket_revision": rollup_row[1] if rollup_row else None,
                }

            conn.execute(
                """
                INSERT INTO research_usage_conflicts
                    (source_event_id, existing_hash, incoming_hash, status, detected_at)
                VALUES (?, ?, ?, 'HOLD_CONFLICT', ?);
                """,
                (source_event_id, existing_hash, payload_hash, now_iso),
            )
            conn.commit()
            return {
                "status": "HOLD_CONFLICT",
                "applied": False,
                "conflict": True,
                "source_event_id": source_event_id,
                "bucket_key": existing_bucket,
                "existing_hash": existing_hash,
                "incoming_hash": payload_hash,
            }

        conn.execute(
            """
            INSERT INTO research_usage_events
                (source_event_id, bucket_key, asset_id, event_ts, delta_count,
                 payload_hash, payload_json, ingested_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (source_event_id, bucket_key, asset_id, event_ts, delta_count,
             payload_hash, payload_json, now_iso),
        )

        prev_rollup = conn.execute(
            """
            SELECT total_count, bucket_revision, first_seen_at, last_event_at
            FROM research_usage_rollup WHERE bucket_key = ?;
            """,
            (bucket_key,),
        ).fetchone()

        if prev_rollup is None:
            is_late = False
            conn.execute(
                """
                INSERT INTO research_usage_rollup
                    (bucket_key, asset_id, total_count, bucket_revision,
                     first_seen_at, last_event_at, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, ?);
                """,
                (bucket_key, asset_id, delta_count, event_ts, event_ts, now_iso),
            )
            new_total, new_rev = delta_count, 1
        else:
            prev_total, prev_rev, prev_first, prev_last = prev_rollup
            is_late = event_ts < prev_last
            new_total = prev_total + delta_count
            new_rev = prev_rev + 1
            new_first = event_ts if event_ts < prev_first else prev_first
            new_last = event_ts if event_ts > prev_last else prev_last
            conn.execute(
                """
                UPDATE research_usage_rollup
                SET total_count     = total_count + ?,
                    bucket_revision = bucket_revision + 1,
                    first_seen_at   = ?,
                    last_event_at   = ?,
                    updated_at      = ?
                WHERE bucket_key = ?;
                """,
                (delta_count, new_first, new_last, now_iso, bucket_key),
            )

        conn.commit()
        return {
            "status": "APPLIED_LATE" if is_late else "APPLIED",
            "applied": True,
            "is_late_event": is_late,
            "source_event_id": source_event_id,
            "bucket_key": bucket_key,
            "total_count": new_total,
            "bucket_revision": new_rev,
        }
    except Exception:
        conn.rollback()
        raise


def ingest_recent_usage_lossless(
    conn: sqlite3.Connection,
    *,
    recent_start: str,
    window_end: str,
    today: str,
    offset: str,
    as_of_iso: str,
    flag: str | int | bool | None = None,
) -> dict[str, Any]:
    """Feed recent raw `usage` rows into the additive WAL rollup ledger.

    The MAX projection in run_rollup stays as the lower-bound protection; this
    puts the exact lossless ledger on top of it. One raw usage row = one event
    (source_event_id = "usage:<id>"), so an identical replay is
    DUPLICATE_IGNORED (zero double count), an out-of-order row is APPLIED_LATE
    into its original bucket with bucket_revision + 1, and a conflicting
    payload for the same row id is HOLD_CONFLICT (zero overwrite).
    """
    summary: dict[str, Any] = {
        "enabled": _flag_enabled("LOSSLESS_ROLLUP_V1", flag, default="1"),
        "applied": 0,
        "late": 0,
        "duplicates": 0,
        "conflicts": 0,
        "skipped_invalid": 0,
        "error": None,
    }
    if not summary["enabled"]:
        return summary
    try:
        as_of_dt = datetime.datetime.fromisoformat(as_of_iso)
    except (TypeError, ValueError):
        summary["error"] = "invalid_as_of_iso"
        return summary
    rows = conn.execute(
        "SELECT id, path, outcome, ts, subject_key, ticket_id FROM usage WHERE ts>=? AND ts<?",
        (recent_start, window_end),
    ).fetchall()
    for rid, path, outcome, ts, subject_key, ticket_id in rows:
        if (type(ts) is not str or not ts.strip() or ts[:10] not in (recent_start, today)
                or not offset or ts[-len(offset):] != offset
                or type(path) is not str or not path.strip()
                or type(outcome) is not str or not outcome.strip()):
            summary["skipped_invalid"] += 1
            continue
        try:
            parsed = datetime.datetime.fromisoformat(ts)
        except (TypeError, ValueError):
            summary["skipped_invalid"] += 1
            continue
        if parsed.tzinfo is None or parsed > as_of_dt:
            summary["skipped_invalid"] += 1
            continue
        bucket_key = f"{ts[:10]}|{path}|{outcome}"
        try:
            res = upsert_lossless_usage_event(
                conn,
                source_event_id=f"usage:{rid}",
                bucket_key=bucket_key,
                asset_id=path,
                event_ts=ts,
                delta_count=1,
                metadata={"subject_key": subject_key, "ticket_id": ticket_id},
                flag=flag,
            )
        except sqlite3.Error as exc:
            summary["error"] = f"{type(exc).__name__}: {exc}"
            break
        status = res.get("status")
        if status == "APPLIED":
            summary["applied"] += 1
        elif status == "APPLIED_LATE":
            summary["applied"] += 1
            summary["late"] += 1
        elif status == "DUPLICATE_IGNORED":
            summary["duplicates"] += 1
        elif status == "HOLD_CONFLICT":
            summary["conflicts"] += 1
    return summary


def _load_registry_fail_closed(
    registry: Mapping[str, Any] | str | Path | None,
) -> tuple[dict[str, list[dict[str, Any]]] | None, str | None]:
    if registry is None:
        return None, "registry_missing"

    if isinstance(registry, Mapping):
        data: Any = registry
    elif isinstance(registry, (str, Path)):
        try:
            raw_text = Path(registry).read_text(encoding="utf-8")
        except OSError as exc:
            return None, f"registry_unreadable:{type(exc).__name__}"
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return None, f"registry_corrupt_json:{exc.msg}"
    else:
        return None, f"registry_invalid_type:{type(registry).__name__}"

    if not isinstance(data, Mapping):
        return None, "registry_root_not_object"

    skills = data.get("skills")
    checkers = data.get("checkers")
    if not isinstance(skills, list) or not isinstance(checkers, list):
        return None, "registry_schema_invalid"

    return {"skills": list(skills), "checkers": list(checkers)}, None


def resolve_canonical_assets(
    query: str,
    registry: Mapping[str, Any] | str | Path | None,
    *,
    kind: str | None = None,
    mode: str = "reference",
    flag: str | int | bool | None = None,
) -> dict[str, Any]:
    if not _flag_enabled("ASSET_LOOKUP_INDEX_V1", flag):
        return {
            "status": "ROLLBACK_NOOP",
            "query": query,
            "hits": [],
            "verified_reuse_incremented": False,
        }

    loaded, err = _load_registry_fail_closed(registry)
    if err is not None or loaded is None:
        return {
            "status": "UNKNOWN",
            "reason": err or "registry_unavailable",
            "query": query,
            "hits": [],
            "overwrite_prevented": True,
            "verified_reuse_incremented": False,
        }

    needle = (query or "").strip().lower()
    if not needle:
        return {
            "status": "EMPTY_QUERY",
            "query": query,
            "hits": [],
            "verified_reuse_incremented": False,
        }

    if kind == "skill":
        buckets = [("skill", loaded["skills"])]
    elif kind == "checker":
        buckets = [("checker", loaded["checkers"])]
    else:
        buckets = [("skill", loaded["skills"]), ("checker", loaded["checkers"])]

    hits: list[dict[str, Any]] = []
    for asset_kind, entries in buckets:
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            asset_id = str(entry.get("id", "")).strip()
            name = str(entry.get("name", "")).strip()
            aliases = [str(a).strip() for a in entry.get("aliases", []) if a]
            keywords = [str(k).strip() for k in entry.get("keywords", []) if k]

            id_low = asset_id.lower()
            name_low = name.lower()
            alias_lows = [a.lower() for a in aliases]
            keyword_lows = [k.lower() for k in keywords]

            match_type: str | None = None
            if needle == id_low:
                match_type = "exact_id"
            elif needle in alias_lows or needle == name_low:
                match_type = "alias"
            elif any(needle == kw or needle in kw for kw in keyword_lows) or needle in name_low or needle in id_low:
                match_type = "keyword"

            if match_type is not None:
                hits.append({
                    "kind": asset_kind,
                    "id": asset_id,
                    "name": name,
                    "match_type": match_type,
                    "reference_declared": bool(entry.get("reference_declared", True)),
                    "verified_reuse": int(entry.get("verified_reuse", 0)),
                    "lookup_mode": mode,
                    "verified_reuse_incremented": False,
                })

    order = {"exact_id": 0, "alias": 1, "keyword": 2}
    hits.sort(key=lambda h: (order.get(h["match_type"], 9), h["kind"], h["id"]))

    return {
        "status": "OK" if hits else "NO_MATCH",
        "query": query,
        "hit_count": len(hits),
        "hits": hits,
        "verified_reuse_incremented": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Roll up research.db usage rows older than N days.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--apply", action="store_true", help="Observe current raw keys without deleting or overwriting history.")
    args = parser.parse_args()

    res = run_rollup(args.db, args.days, args.backup_dir, args.apply)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") is True else 2


if __name__ == "__main__":
    raise SystemExit(main())

