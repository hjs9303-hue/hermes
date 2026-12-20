#!/usr/bin/env python3
"""PostgreSQL shadow writer for the canonical file execution ledger."""
from __future__ import annotations

import os
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Any


DELIVERY_REQUIRED_KINDS = {"chart_multitimeframe", "telegram_file_delivery"}


def _timestamp(value: Any) -> datetime:
    parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def mirror_snapshot(row: dict[str, Any], *, connection=None, source_sequence=None) -> dict[str, Any]:
    """Atomically mirror one already-durable JSONL snapshot into DB 5434.

    The JSONL writer remains authoritative during the transition. Replaying the
    exact same snapshot is idempotent; a changed snapshot appends one DB event.
    """
    if connection is None or source_sequence is None or source_sequence < 1:
        raise ValueError("ordered replay transaction and positive source_sequence required")
    import psycopg2
    from psycopg2.extras import Json

    from libs.core.db_config import get_operational_db_config

    occurred_at = _timestamp(row["occurred_at"])
    state = str(row["state"])
    delivery_required = str(row.get("kind")) in DELIVERY_REQUIRED_KINDS
    receipt = row.get("delivery_receipt")
    lease_expires_at = None
    if state == "RUNNING":
        lease_seconds = int(os.getenv("HERMES_EXECUTION_LEASE_SECONDS", "1800"))
        lease_expires_at = occurred_at + timedelta(seconds=lease_seconds)
    release_id = os.getenv("HERMES_RELEASE_ID") or None

    owns_connection = connection is None
    connection = connection or psycopg2.connect(
        **get_operational_db_config(), connect_timeout=3,
        options="-c statement_timeout=3000 -c lock_timeout=2000",
    )
    try:
        with connection if owns_connection else nullcontext():
            with connection.cursor() as cursor:
                # A row lock cannot protect a job that has not been inserted
                # yet. This transaction-scoped lock serializes first writers
                # without holding the canonical JSONL file lock during DB I/O.
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (str(row["job_id"]),),
                )
                cursor.execute(
                    "SELECT state, updated_at FROM execution_jobs WHERE job_id = %s FOR UPDATE",
                    (row["job_id"],),
                )
                current = cursor.fetchone()
                if source_sequence is not None:
                    cursor.execute(
                        "SELECT sequence, to_state, attempt, occurred_at, evidence_path, "
                        "failure_class, detail, delivery_receipt, source_payload FROM execution_job_events "
                        "WHERE job_id=%s ORDER BY sequence", (row["job_id"],),
                    )
                    history = cursor.fetchall()
                    expected = (source_sequence, state, int(row.get("attempt", 0)),
                                occurred_at, row.get("evidence_path"), row.get("failure_class"),
                                row.get("detail"), receipt, row)
                    if source_sequence <= len(history):
                        if tuple(history[source_sequence - 1]) != expected:
                            raise ValueError("event_content_conflict: reconciliation required")
                        return {"status": "idempotent", "job_id": row["job_id"], "state": state}
                    if source_sequence != len(history) + 1:
                        raise ValueError("event_sequence_gap")
                    if current is None and (source_sequence != 1 or state != "RECEIVED"):
                        raise ValueError("missing_initial_received_event")
                    if current is not None:
                        from scripts.execution_ledger import ALLOWED
                        if state != current[0] and state not in ALLOWED.get(current[0], set()):
                            raise ValueError("invalid_source_transition")

                if current is None:
                    sequence = 1
                    from_state = None
                    cursor.execute(
                        """
                        INSERT INTO execution_jobs (
                            job_id, idempotency_key, kind, owner, source_hash,
                            deadline, state, attempt, lease_expires_at, worker_pid,
                            retry_of, retry_number, evidence_path, failure_class,
                            detail, delivery_required, delivery_receipt, release_id,
                            created_at, updated_at
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        """,
                        (
                            row["job_id"], row["idempotency_key"], row["kind"], row["owner"],
                            row.get("source_hash"), row.get("deadline"), state,
                            int(row.get("attempt", 0)), lease_expires_at, row.get("pid"),
                            row.get("retry_of"), row.get("retry_number"), row.get("evidence_path"),
                            row.get("failure_class"), row.get("detail"), delivery_required,
                            Json(receipt) if receipt is not None else None, release_id,
                            occurred_at, occurred_at,
                        ),
                    )
                else:
                    from_state = current[0]
                    cursor.execute(
                        "SELECT COALESCE(MAX(sequence), 0) + 1 FROM execution_job_events WHERE job_id = %s",
                        (row["job_id"],),
                    )
                    sequence = int(cursor.fetchone()[0])
                    cursor.execute(
                        """
                        UPDATE execution_jobs SET
                            state = %s, attempt = %s, lease_expires_at = %s,
                            worker_pid = %s, evidence_path = %s, failure_class = %s,
                            detail = %s, delivery_required = %s, delivery_receipt = %s,
                            release_id = %s, updated_at = %s
                        WHERE job_id = %s
                        """,
                        (
                            state, int(row.get("attempt", 0)), lease_expires_at, row.get("pid"),
                            row.get("evidence_path"), row.get("failure_class"), row.get("detail"),
                            delivery_required, Json(receipt) if receipt is not None else None,
                            release_id, occurred_at, row["job_id"],
                        ),
                    )

                cursor.execute(
                    """
                    INSERT INTO execution_job_events (
                        job_id, sequence, from_state, to_state, attempt, occurred_at,
                        evidence_path, failure_class, detail, delivery_receipt, release_id
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        row["job_id"], sequence, from_state, state,
                        int(row.get("attempt", 0)), occurred_at, row.get("evidence_path"),
                        row.get("failure_class"), row.get("detail"),
                        Json(receipt) if receipt is not None else None, release_id,
                    ),
                )
                if source_sequence is not None:
                    cursor.execute(
                        "UPDATE execution_job_events SET source_payload=%s "
                        "WHERE job_id=%s AND sequence=%s",
                        (Json(row), row["job_id"], sequence),
                    )
        return {"status": "mirrored", "job_id": row["job_id"], "state": state, "sequence": sequence}
    finally:
        if owns_connection:
            connection.close()


def compare_recorded_jobs(path, kind="chart_multitimeframe"):
    """Read-only diagnostic of mirrored jobs; zero samples never means pass.

    This checks the DB cohort only, not rollout coverage. Concurrent writes may
    cause transient mismatches; use a settled cohort for an acceptance decision.
    """
    import json
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from libs.core.db_config import get_operational_db_config

    connection = psycopg2.connect(
        **get_operational_db_config(), connect_timeout=3,
        options="-c statement_timeout=3000 -c lock_timeout=2000",
    )
    try:
        connection.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                "SELECT j.job_id::text, j.state, j.attempt, j.evidence_path, "
                "j.delivery_receipt, j.updated_at, "
                "(SELECT count(*) FROM execution_job_events e WHERE e.job_id=j.job_id) AS events "
                "FROM execution_jobs j WHERE kind=%s", (kind,),
            )
            jobs = {row["job_id"]: dict(row) for row in cursor.fetchall()}
    finally:
        connection.close()
    latest, counts = {}, {}
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("not an object")
            except (ValueError, TypeError) as exc:
                raise ValueError(f"invalid ledger row at line {number}") from exc
            job_id = row.get("job_id")
            if job_id in jobs:
                latest[job_id] = row
                counts[job_id] = counts.get(job_id, 0) + 1
    mismatches = []
    for job_id, db in jobs.items():
        row = latest.get(job_id)
        fields = []
        if row is None:
            fields.append("missing_file_job")
        else:
            for field in ("state", "attempt", "evidence_path", "delivery_receipt"):
                if row.get(field) != db[field]:
                    fields.append(field)
            if _timestamp(row["occurred_at"]) != db["updated_at"]:
                fields.append("updated_at")
            if counts[job_id] != db["events"]:
                fields.append("event_count")
        if fields:
            mismatches.append({"job_id": job_id, "fields": fields})
    return {
        "status": "no_samples" if not jobs else ("mismatch" if mismatches else "matched"),
        "scope": "mirrored_jobs_only; not rollout coverage or event-content proof",
        "sample_jobs": len(jobs), "mismatches": mismatches,
    }


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Read-only shadow ledger comparison")
    parser.add_argument("--path", type=Path, required=True)
    args = parser.parse_args()
    report = compare_recorded_jobs(args.path)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["status"] == "matched" else 1)
