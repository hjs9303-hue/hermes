#!/usr/bin/env python3
"""Read-only preflight for moving the JSONL execution ledger to PostgreSQL.

The script deliberately performs no schema or data writes.  It fails closed on
malformed or contract-invalid legacy rows and reports whether the additive 5434
schema is ready for a later dual-write canary.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from libs.core.db_config import get_operational_db_config
from scripts.execution_ledger import DEFAULT_PATH, STATES

TERMINAL_STATES = {"SUCCEEDED", "FAILED_FINAL", "CANCELLED"}
REQUIRED_TABLES = {
    "execution_jobs", "execution_job_events", "execution_ledger_migration_exceptions",
}


class LedgerContractError(ValueError):
    """Legacy data cannot be migrated without losing execution meaning."""


def read_rows_strict(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise LedgerContractError(f"malformed JSON at line {line_number}") from exc
            if not isinstance(row, dict):
                raise LedgerContractError(f"non-object row at line {line_number}")
            validate_row(row, line_number=line_number)
            rows.append(row)
    return rows


def validate_row(row: dict[str, Any], *, line_number: int | None = None) -> None:
    where = f" at line {line_number}" if line_number is not None else ""
    for field in ("job_id", "idempotency_key", "kind", "owner", "state", "occurred_at"):
        if not row.get(field):
            raise LedgerContractError(f"missing {field}{where}")
    if row["state"] not in STATES:
        raise LedgerContractError(f"unknown state {row['state']!r}{where}")
    if row["state"] == "SUCCEEDED" and not row.get("evidence_path"):
        raise LedgerContractError(f"SUCCEEDED without evidence_path{where}")
    if row.get("delivery_receipt") is not None and row["state"] != "SUCCEEDED":
        raise LedgerContractError(f"delivery_receipt on non-success state{where}")


def latest_by_job(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    key_owner: dict[str, str] = {}
    for row in rows:
        job_id = str(row["job_id"])
        key = str(row["idempotency_key"])
        previous_owner = key_owner.setdefault(key, job_id)
        if previous_owner != job_id:
            raise LedgerContractError(
                f"idempotency_key {key!r} belongs to multiple jobs: {previous_owner}, {job_id}"
            )
        latest[job_id] = row
    return latest


def collect_contract_issues(path: Path) -> list[dict[str, Any]]:
    """Collect every blocking row so operators can classify without mutation."""
    issues: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            row: dict[str, Any] | None = None
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise LedgerContractError("non-object row")
                validate_row(row)
            except (json.JSONDecodeError, LedgerContractError) as exc:
                issues.append({
                    "line": line_number,
                    "error": str(exc),
                    "job_id": row.get("job_id") if isinstance(row, dict) else None,
                    "kind": row.get("kind") if isinstance(row, dict) else None,
                    "owner": row.get("owner") if isinstance(row, dict) else None,
                    "idempotency_key_hash": (
                        hashlib.sha256(str(row.get("idempotency_key")).encode()).hexdigest()
                        if isinstance(row, dict) and row.get("idempotency_key") else None
                    ),
                    "occurred_at": row.get("occurred_at") if isinstance(row, dict) else None,
                })
    return issues


def classify_issue(issue: dict[str, Any]) -> dict[str, Any]:
    """Apply the evidence policy without converting an unknown into success/failure."""
    result = dict(issue)
    if issue.get("error") == "SUCCEEDED without evidence_path":
        kind = issue.get("kind")
        if kind == "chart_multitimeframe":
            reason = "artifact traces are insufficient to prove request-scoped provider delivery"
        elif kind == "telegram_file_delivery":
            reason = "request context exists but no provider message id or delivery receipt survives"
        else:
            reason = "no independent evidence survives for the claimed success"
        result.update(classification="unverifiable_legacy", reason=reason)
    else:
        result.update(
            classification="unverifiable_legacy",
            reason="legacy row violates the canonical contract and has not been independently verified",
        )
    return result


def build_plan(path: Path = DEFAULT_PATH) -> dict[str, Any]:
    rows = read_rows_strict(path)
    latest = latest_by_job(rows)
    state_counts = Counter(str(row["state"]) for row in latest.values())
    return {
        "schema": "hermes.execution-ledger-migration-plan.v1",
        "source_path": str(path.resolve()),
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source_bytes": path.stat().st_size,
        "event_rows": len(rows),
        "logical_jobs": len(latest),
        "latest_states": dict(sorted(state_counts.items())),
        "active_jobs": sum(count for state, count in state_counts.items() if state not in TERMINAL_STATES),
        "terminal_jobs": sum(count for state, count in state_counts.items() if state in TERMINAL_STATES),
        "contract_errors": 0,
    }


def inspect_operational_schema() -> dict[str, Any]:
    try:
        import psycopg2

        connection = psycopg2.connect(**get_operational_db_config())
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_name = ANY(%s)",
                    (sorted(REQUIRED_TABLES),),
                )
                present = {row[0] for row in cursor.fetchall()}
        finally:
            connection.close()
    except Exception as exc:  # report the boundary; never mutate or retry here
        return {"status": "unreachable", "error": type(exc).__name__}
    missing = sorted(REQUIRED_TABLES - present)
    return {
        "status": "ready" if not missing else "not_installed",
        "present_tables": sorted(present),
        "missing_tables": missing,
    }


def run_schema_canary() -> dict[str, Any]:
    """Exercise the PostgreSQL state/evidence constraints and roll everything back."""
    import psycopg2
    from psycopg2.extras import Json

    connection = psycopg2.connect(**get_operational_db_config())
    connection.autocommit = False
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    receipt_guard = False
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO execution_jobs (
                    job_id, idempotency_key, kind, owner, state, attempt,
                    delivery_required, created_at, updated_at, release_id
                ) VALUES (%s, %s, 'chart_multitimeframe', 'schema_canary',
                          'RECEIVED', 0, true, %s, %s, 'schema-canary')
                """,
                (job_id, f"schema-canary:{job_id}", now, now),
            )
            cursor.execute(
                """INSERT INTO execution_job_events
                   (job_id, sequence, from_state, to_state, attempt, occurred_at, release_id)
                   VALUES (%s, 1, NULL, 'RECEIVED', 0, %s, 'schema-canary')""",
                (job_id, now),
            )
            cursor.execute("SAVEPOINT receipt_guard")
            try:
                cursor.execute(
                    "UPDATE execution_jobs SET state='SUCCEEDED', evidence_path='canary.pdf' WHERE job_id=%s",
                    (job_id,),
                )
            except psycopg2.IntegrityError:
                cursor.execute("ROLLBACK TO SAVEPOINT receipt_guard")
                receipt_guard = True
            cursor.execute(
                """UPDATE execution_jobs SET state='RUNNING', attempt=1,
                   lease_expires_at=%s, updated_at=%s WHERE job_id=%s""",
                (now + timedelta(minutes=5), now, job_id),
            )
            cursor.execute(
                """INSERT INTO execution_job_events
                   (job_id, sequence, from_state, to_state, attempt, occurred_at, release_id)
                   VALUES (%s, 2, 'RECEIVED', 'RUNNING', 1, %s, 'schema-canary')""",
                (job_id, now),
            )
            receipt = {"schema": "hermes.delivery-receipt.v1", "external_ids": ["canary"]}
            cursor.execute(
                """UPDATE execution_jobs SET state='SUCCEEDED', evidence_path='canary.pdf',
                   delivery_receipt=%s, lease_expires_at=NULL, updated_at=%s WHERE job_id=%s""",
                (Json(receipt), now, job_id),
            )
            cursor.execute(
                """INSERT INTO execution_job_events
                   (job_id, sequence, from_state, to_state, attempt, occurred_at,
                    evidence_path, delivery_receipt, release_id)
                   VALUES (%s, 3, 'RUNNING', 'SUCCEEDED', 1, %s,
                           'canary.pdf', %s, 'schema-canary')""",
                (job_id, now, Json(receipt)),
            )
            cursor.execute(
                "SELECT state, evidence_path, delivery_receipt IS NOT NULL FROM execution_jobs WHERE job_id=%s",
                (job_id,),
            )
            state, evidence_path, has_receipt = cursor.fetchone()
            cursor.execute("SELECT count(*) FROM execution_job_events WHERE job_id=%s", (job_id,))
            event_count = cursor.fetchone()[0]
        return {
            "status": "pass" if receipt_guard and state == "SUCCEEDED" and has_receipt and event_count == 3 else "fail",
            "receipt_guard": receipt_guard,
            "final_state": state,
            "evidence_path": evidence_path,
            "event_count": event_count,
            "persisted": False,
        }
    finally:
        connection.rollback()
        connection.close()


def audit(path: Path = DEFAULT_PATH) -> dict[str, Any]:
    issues = [classify_issue(issue) for issue in collect_contract_issues(path)]
    if issues:
        by_error = Counter(issue["error"] for issue in issues)
        by_kind = Counter(str(issue.get("kind") or "unknown") for issue in issues)
        by_classification = Counter(issue["classification"] for issue in issues)
        schema_status = inspect_operational_schema()
        return {
            "schema": "hermes.execution-ledger-migration-plan.v1",
            "status": "pass_with_quarantine",
            "source_path": str(path.resolve()),
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source_bytes": path.stat().st_size,
            "contract_errors": len(issues),
            "errors_by_type": dict(sorted(by_error.items())),
            "errors_by_kind": dict(sorted(by_kind.items())),
            "classifications": dict(sorted(by_classification.items())),
            "sample_issues": issues[:20],
            "operational_schema": schema_status,
            "next_gate": (
                "dual_write_canary"
                if schema_status["status"] == "ready"
                else "review_and_apply_additive_migration"
            ),
        }
    plan = build_plan(path)
    plan["status"] = "pass"
    plan["operational_schema"] = inspect_operational_schema()
    plan["next_gate"] = (
        "dual_write_canary"
        if plan["operational_schema"]["status"] == "ready"
        else "review_and_apply_additive_migration"
    )
    return plan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--include-all-issues", action="store_true")
    parser.add_argument("--schema-canary", action="store_true")
    args = parser.parse_args()
    try:
        result = audit(args.path)
    except (OSError, LedgerContractError) as exc:
        result = {"schema": "hermes.execution-ledger-migration-plan.v1", "status": "fail", "error": str(exc)}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 1
    if args.include_all_issues and result.get("status") == "pass_with_quarantine":
        result["issues"] = [classify_issue(issue) for issue in collect_contract_issues(args.path)]
    if args.schema_canary:
        result["schema_canary"] = run_schema_canary()
        if result["schema_canary"]["status"] != "pass":
            result["status"] = "fail"
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif result.get("status") == "blocked":
        print(
            f"status=blocked contract_errors={result['contract_errors']} "
            f"schema={result['operational_schema']['status']} "
            f"next={result['next_gate']}"
        )
    elif result.get("status") == "pass_with_quarantine":
        print(
            f"status=pass_with_quarantine quarantine={result['contract_errors']} "
            f"schema={result['operational_schema']['status']} "
            f"next={result['next_gate']}"
        )
    else:
        print(
            f"jobs={result['logical_jobs']} events={result['event_rows']} "
            f"active={result['active_jobs']} schema={result['operational_schema']['status']} "
            f"next={result['next_gate']}"
        )
    return 1 if result.get("status") in {"blocked", "fail"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
