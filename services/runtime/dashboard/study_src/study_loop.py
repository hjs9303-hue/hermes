# -*- coding: utf-8 -*-
"""공부앱 단일 출석부(study_events·취약점수) 및 4대 복리 폐루프 코어 (261221-STUDY-LOOP1)."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "study_review.db"


def is_enabled() -> bool:
    return os.environ.get("STUDY_LOOP_V1", "1").strip() != "0"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(db_path) if db_path else DEFAULT_DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def ensure_schema(con: sqlite3.Connection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS study_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            device_id TEXT NOT NULL DEFAULT 'default',
            event_type TEXT NOT NULL,
            item_id TEXT NOT NULL DEFAULT '',
            concept_key TEXT NOT NULL DEFAULT '',
            is_correct INTEGER,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            meta_json TEXT NOT NULL DEFAULT '{}'
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS study_concept_weights (
            concept_key TEXT PRIMARY KEY,
            weak_score REAL NOT NULL DEFAULT 0.0,
            last_ts TEXT NOT NULL,
            streak_ok INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    _cols = {r[1] for r in con.execute("PRAGMA table_info(study_events)")}
    if "idempotency_key" not in _cols:
        con.execute("ALTER TABLE study_events ADD COLUMN idempotency_key TEXT")
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_study_events_idem ON study_events(idempotency_key) "
        "WHERE idempotency_key IS NOT NULL AND idempotency_key <> ''"
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_study_events_ts ON study_events(ts)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_study_events_concept ON study_events(concept_key)")


def _decayed_score(raw_score: float, last_ts: str, now_dt: datetime) -> float:
    prev_dt = _parse_iso(last_ts)
    if prev_dt is None:
        return max(0.0, min(100.0, float(raw_score)))
    days = max(0.0, (now_dt - prev_dt).total_seconds() / 86400.0)
    val = float(raw_score) * (0.95 ** days)
    return max(0.0, min(100.0, round(val, 2)))


def record_event(payload: dict[str, Any], db_path: Path | str | None = None) -> dict[str, Any]:
    if not is_enabled():
        return {"ok": True, "enabled": False, "reason": "STUDY_LOOP_V1=0"}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    event_type = str(payload.get("event_type") or "").strip()[:40]
    if not event_type:
        return {"ok": False, "error": "missing_event_type"}

    ts = str(payload.get("ts") or _now_iso())[:40]
    now_dt = _parse_iso(ts) or datetime.now(timezone.utc)
    device_id = str(payload.get("device_id") or "default")[:64]
    item_id = str(payload.get("item_id") or "")[:80]
    concept_key = str(payload.get("concept_key") or "").strip()[:120]

    raw_corr = payload.get("is_correct")
    is_correct: int | None = None
    if raw_corr is not None:
        is_correct = 1 if bool(raw_corr) and str(raw_corr).lower() not in ("0", "false") else 0

    try:
        duration_ms = max(0, int(payload.get("duration_ms") or 0))
    except (TypeError, ValueError):
        duration_ms = 0

    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    meta_json = json.dumps(meta, ensure_ascii=False)[:2000]
    mode = str(meta.get("mode") or payload.get("mode") or "").lower()
    is_cbt = event_type == "cbt" or mode == "cbt"

    idem = str(payload.get("idempotency_key") or "").strip()[:120]

    with _connect(db_path) as con:
        ensure_schema(con)
        if idem:
            _dup = con.execute("SELECT id FROM study_events WHERE idempotency_key = ?", (idem,)).fetchone()
            if _dup:
                return {"ok": True, "enabled": True, "duplicate": True,
                        "event_id": int(_dup["id"]), "concept_key": concept_key}
        cur = con.execute(
            """
            INSERT INTO study_events (ts, device_id, event_type, item_id, concept_key, is_correct, duration_ms, meta_json, idempotency_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, device_id, event_type, item_id, concept_key, is_correct, duration_ms, meta_json, idem or None),
        )
        event_id = int(cur.lastrowid or 0)

        new_score = None
        streak_ok = 0
        if concept_key:
            row = con.execute(
                "SELECT weak_score, last_ts, streak_ok FROM study_concept_weights WHERE concept_key = ?",
                (concept_key,),
            ).fetchone()
            base_score = _decayed_score(row["weak_score"], row["last_ts"], now_dt) if row else 0.0
            streak_ok = int(row["streak_ok"]) if row else 0

            delta = 0.0
            if event_type in ("attempt", "quiz", "cbt"):
                if is_correct == 0:
                    delta += 22.0
                    streak_ok = 0
                elif is_correct == 1:
                    if is_cbt:
                        delta += 0.0
                    else:
                        if duration_ms >= 60000:
                            delta += 4.0
                        streak_ok += 1
                        if streak_ok >= 3:
                            delta -= 20.0
                            streak_ok = 0
            elif event_type == "term_tap":
                delta += 8.0
            elif event_type == "tts_replay":
                delta += 3.0
            elif event_type == "twin_pass":
                delta -= 15.0

            new_score = max(0.0, min(100.0, round(base_score + delta, 2)))
            now_s = _now_iso()
            con.execute(
                """
                INSERT INTO study_concept_weights (concept_key, weak_score, last_ts, streak_ok, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(concept_key) DO UPDATE SET
                    weak_score = excluded.weak_score,
                    last_ts = excluded.last_ts,
                    streak_ok = excluded.streak_ok,
                    updated_at = excluded.updated_at
                """,
                (concept_key, new_score, ts, streak_ok, now_s),
            )
        con.commit()

    return {
        "ok": True,
        "enabled": True,
        "event_id": event_id,
        "concept_key": concept_key,
        "weak_score": new_score,
        "streak_ok": streak_ok,
    }


def get_weak_concepts(limit: int = 10, db_path: Path | str | None = None) -> dict[str, Any]:
    if not is_enabled():
        return {"ok": True, "enabled": False, "items": [], "reason": "STUDY_LOOP_V1=0"}

    lim = max(1, min(100, int(limit or 10)))
    now_dt = datetime.now(timezone.utc)
    with _connect(db_path) as con:
        ensure_schema(con)
        rows = con.execute(
            "SELECT concept_key, weak_score, last_ts, streak_ok, updated_at FROM study_concept_weights"
        ).fetchall()

    items = []
    for r in rows:
        decayed = _decayed_score(r["weak_score"], r["last_ts"], now_dt)
        if decayed <= 0.0:
            continue
        items.append({
            "concept_key": r["concept_key"],
            "weak_score": decayed,
            "raw_score": round(float(r["weak_score"]), 2),
            "streak_ok": int(r["streak_ok"]),
            "last_ts": r["last_ts"],
        })
    items.sort(key=lambda x: x["weak_score"], reverse=True)
    return {"ok": True, "enabled": True, "count": len(items[:lim]), "items": items[:lim]}
