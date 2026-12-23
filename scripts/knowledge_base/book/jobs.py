"""Persistent book-workflow job ledger.

The Telegram adapter may lose asyncio tasks during a restart, but the job
record remains available for recovery and diagnostics.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
import hashlib
from pathlib import Path

_PATH = Path("/home/fred9303/.hermes/runtime/book_jobs.sqlite3")
MAX_CONCURRENT_REPORTS = 2


def _connect() -> sqlite3.Connection:
    _PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS book_jobs (
        job_id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, kind TEXT NOT NULL,
        title TEXT NOT NULL, status TEXT NOT NULL, progress TEXT NOT NULL,
        payload TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL, updated_at REAL NOT NULL
    )""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(book_jobs)")}
    if "lease_until" not in columns:
        conn.execute("ALTER TABLE book_jobs ADD COLUMN lease_until REAL NOT NULL DEFAULT 0")
    conn.execute("""CREATE TABLE IF NOT EXISTS book_execution_slots (
        slot INTEGER PRIMARY KEY, job_id TEXT NOT NULL UNIQUE,
        lease_until REAL NOT NULL, acquired_at REAL NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS book_request_flights (
        request_key TEXT PRIMARY KEY, leader_job_id TEXT NOT NULL,
        lease_until REAL NOT NULL
    )""")
    conn.commit()
    return conn


def create(chat_id: str | int, kind: str, title: str, payload: dict | None = None) -> str:
    job_id = uuid.uuid4().hex
    now = time.time()
    with _connect() as conn:
        conn.execute("INSERT INTO book_jobs (job_id, chat_id, kind, title, status, progress, payload, error, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (job_id, str(chat_id), kind, title, "queued", "접수", json.dumps(payload or {}, ensure_ascii=False), "", now, now))
    return job_id


def update(job_id: str, status: str, progress: str, error: str = "") -> None:
    with _connect() as conn:
        # A worker lease protects only live work.  Keeping it after a terminal
        # or review outcome makes a corrected request look busy until the
        # timeout expires, even though no process owns it anymore.
        release_lease = status not in {"running", "web_running"}
        conn.execute(
            "UPDATE book_jobs SET status=?, progress=?, error=?, "
            "lease_until=CASE WHEN ? THEN 0 ELSE lease_until END, updated_at=? WHERE job_id=?",
            (status, progress, error, release_lease, time.time(), job_id),
        )


def cancel_for_chat(chat_id: str | int, profile: str = "") -> None:
    """Mark any pending or awaiting jobs for the chat as cancelled."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT job_id, payload FROM book_jobs WHERE chat_id=? AND status IN ('queued', 'running', 'awaiting_material')",
            (str(chat_id),)
        ).fetchall()
        requested_profile = str(profile or "").strip()
        for job_id, raw_payload in rows:
            try:
                payload = json.loads(raw_payload or "{}")
            except json.JSONDecodeError:
                payload = {}
            row_profile = str(payload.get("profile") or "").strip()
            if requested_profile and row_profile and row_profile != requested_profile:
                continue
            conn.execute(
                "UPDATE book_jobs SET status='cancelled', progress='취소됨', updated_at=? WHERE job_id=?",
                (time.time(), job_id),
            )
        conn.commit()


def latest_awaiting_material(chat_id: str | int, profile: str = "") -> dict | None:
    """Return only the latest workflow when it is still waiting for material.

    Looking at the latest job first prevents an old waiting row from reviving
    after the user has already started or completed a newer Book request.
    Older rows predate profile-scoped payloads; they are accepted only as a
    compatibility fallback for the same Telegram chat.
    """
    with _connect() as conn:
        rows = conn.execute(
            "SELECT job_id,title,status,payload,created_at FROM book_jobs "
            "WHERE chat_id=? AND kind='report_generation' ORDER BY created_at DESC LIMIT 20",
            (str(chat_id),),
        ).fetchall()
    requested_profile = str(profile or "").strip()
    for job_id, title, status, raw_payload, created_at in rows:
        try:
            payload = json.loads(raw_payload or "{}")
        except json.JSONDecodeError:
            payload = {}
        row_profile = str(payload.get("profile") or "").strip()
        if requested_profile and row_profile and row_profile != requested_profile:
            continue
        if status != "awaiting_material":
            return None
        return {
            "job_id": job_id,
            "title": title,
            "status": status,
            "created_at": created_at,
            "payload": payload,
        }
    return None


def checkpoint(job_id: str, stage: str, result: dict | None = None) -> None:
    """Persist a restart-safe stage result without changing the job contract."""
    with _connect() as conn:
        row = conn.execute("SELECT payload FROM book_jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return
        payload = json.loads(row[0] or "{}")
        stages = payload.setdefault("stages", {})
        stages[stage] = {"completed": True, "result": result or {}, "updated_at": time.time()}
        conn.execute("UPDATE book_jobs SET payload=?, updated_at=? WHERE job_id=?",
                     (json.dumps(payload, ensure_ascii=False), time.time(), job_id))


def completed_stages(job_id: str) -> dict:
    with _connect() as conn:
        row = conn.execute("SELECT payload FROM book_jobs WHERE job_id=?", (job_id,)).fetchone()
    if not row:
        return {}
    return (json.loads(row[0] or "{}").get("stages") or {})


def claim_execution_slot(job_id: str, seconds: int = 600) -> int | None:
    """Reserve one global report-generation slot across every bot process."""
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM book_execution_slots WHERE lease_until < ?", (now,))
        existing = conn.execute("SELECT slot FROM book_execution_slots WHERE job_id=?", (job_id,)).fetchone()
        if existing:
            conn.execute("UPDATE book_execution_slots SET lease_until=? WHERE job_id=?", (now + seconds, job_id))
            conn.commit()
            return int(existing[0])
        occupied = {int(row[0]) for row in conn.execute("SELECT slot FROM book_execution_slots")}
        slot = next((number for number in range(1, MAX_CONCURRENT_REPORTS + 1) if number not in occupied), None)
        if slot is None:
            conn.commit()
            return None
        conn.execute("INSERT INTO book_execution_slots(slot, job_id, lease_until, acquired_at) VALUES (?, ?, ?, ?)",
                     (slot, job_id, now + seconds, now))
        conn.commit()
        return slot


def release_execution_slot(job_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM book_execution_slots WHERE job_id=?", (job_id,))


def refresh_execution_slot(job_id: str, seconds: int = 600) -> bool:
    """Keep a long-running report from losing its global slot lease."""
    with _connect() as conn:
        cur = conn.execute("UPDATE book_execution_slots SET lease_until=? WHERE job_id=?", (time.time() + seconds, job_id))
        return cur.rowcount == 1


def stage_timeline(job_id: str) -> list[dict]:
    """Return persisted stage timestamps and elapsed time since the prior stage."""
    stages = completed_stages(job_id)
    ordered = sorted(
        ((name, value) for name, value in stages.items() if isinstance(value, dict) and value.get("updated_at")),
        key=lambda item: float(item[1]["updated_at"]),
    )
    previous = None
    result = []
    for name, value in ordered:
        updated_at = float(value["updated_at"])
        result.append({"stage": name, "updated_at": updated_at,
                       "elapsed_seconds": round(updated_at - previous, 3) if previous else 0.0})
        previous = updated_at
    return result


def queue_position(job_id: str) -> int:
    """Return the stable FIFO position among report jobs waiting for a slot."""
    with _connect() as conn:
        row = conn.execute("SELECT created_at FROM book_jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return 0
        return int(conn.execute(
            "SELECT COUNT(*) FROM book_jobs WHERE kind='report_generation' AND status='queued' AND created_at <= ?",
            (row[0],),
        ).fetchone()[0])


def request_key(title: str, mode: str, candidate_url: str = "", source_material: str = "", user_id: str = "") -> str:
    raw = "|".join((str(title).casefold().strip(), str(mode).casefold().strip(), str(candidate_url).strip(), hashlib.sha256(str(source_material).encode("utf-8")).hexdigest() if source_material else ""))
    return hashlib.sha256((raw + "|" + str(user_id)).encode("utf-8")).hexdigest()[:32]


def claim_request_flight(key: str, job_id: str, seconds: int = 900) -> tuple[bool, str]:
    """Make identical report requests share the first in-flight generation."""
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM book_request_flights WHERE lease_until < ?", (now,))
        row = conn.execute("SELECT leader_job_id FROM book_request_flights WHERE request_key=?", (key,)).fetchone()
        if row:
            conn.commit()
            return False, str(row[0])
        conn.execute("INSERT INTO book_request_flights(request_key, leader_job_id, lease_until) VALUES (?, ?, ?)", (key, job_id, now + seconds))
        conn.commit()
        return True, job_id


def release_request_flight(key: str, job_id: str) -> None:
    """Release only the leader's flight so a failed request is immediately retryable."""
    with _connect() as conn:
        conn.execute("DELETE FROM book_request_flights WHERE request_key=? AND leader_job_id=?", (key, job_id))


def job_status(job_id: str) -> tuple[str, str]:
    with _connect() as conn:
        row = conn.execute("SELECT status, error FROM book_jobs WHERE job_id=?", (job_id,)).fetchone()
    return (str(row[0]), str(row[1])) if row else ("missing", "")


def claim(job_id: str, seconds: int = 300) -> bool:
    """Acquire a restart-safe lease so two workers cannot resume one job."""
    now = time.time()
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE book_jobs SET lease_until=?, updated_at=? WHERE job_id=? AND (lease_until < ? OR lease_until IS NULL)",
            (now + seconds, now, job_id, now),
        )
        return cur.rowcount == 1


def recoverable() -> list[dict]:
    with _connect() as conn:
        now = time.time()
        rows = conn.execute("SELECT job_id, chat_id, kind, title, status, progress, payload FROM book_jobs WHERE status IN ('queued','running') AND (lease_until < ? OR lease_until IS NULL)", (now,)).fetchall()
    return [{"job_id": r[0], "chat_id": r[1], "kind": r[2], "title": r[3], "status": r[4], "progress": r[5], "payload": json.loads(r[6] or "{}")} for r in rows]


def nas_jobs() -> list[dict]:
    """Return NAS-import jobs regardless of their current workflow state.

    NAS files are immutable user material.  A source that has already been
    checked must not be re-created as a fresh queue item on every timer run.
    """
    with _connect() as conn:
        rows = conn.execute(
            "SELECT job_id, chat_id, kind, title, status, progress, payload "
            "FROM book_jobs WHERE kind='report_generation'"
        ).fetchall()
    result = []
    for row in rows:
        payload = json.loads(row[6] or "{}")
        if payload.get("nas_filepath"):
            result.append({
                "job_id": row[0], "chat_id": row[1], "kind": row[2],
                "title": row[3], "status": row[4], "progress": row[5],
                "payload": payload,
            })
    return result
