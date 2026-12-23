#!/usr/bin/env python3
"""Read-only projections for doctor and dashboard.

The projection layer deliberately never repairs state. It turns the runtime
manifest and append-only execution ledger into comparable health facts.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scripts.execution_ledger import latest_jobs
from scripts.runtime_manifest import EXPECTED_RUNTIME_UNITS

ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[1])).resolve()
MANIFEST_PATH = ROOT / "runtime" / "continuity" / "runtime_manifest.json"
RUNTIME_MANIFEST_REFRESH_INTERVAL_SECONDS = 1800
RUNTIME_MANIFEST_MAX_AGE_SECONDS = 2700


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _age_seconds(value: str | None) -> float | None:
    parsed = _parse_datetime(value)
    return max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds()) if parsed else None


def _valid_until(value: str | None, lifetime_seconds: int) -> str | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    return (parsed + timedelta(seconds=lifetime_seconds)).isoformat()


def runtime_projection() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"status": "MISSING", "path": str(MANIFEST_PATH), "detail": "runtime manifest missing"}
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        generated_at = data.get("generated_at") or data.get("captured_at")
        age = _age_seconds(generated_at)
        units = data.get("systemd_user_units", data.get("units", []))
        unit_by_name = {
            str(unit.get("unit")): unit
            for unit in units
            if isinstance(unit, dict) and unit.get("unit")
        }
        expected = set(EXPECTED_RUNTIME_UNITS)
        missing_units = sorted(expected - set(unit_by_name))
        unhealthy_units = []
        for unit_name in sorted(expected & set(unit_by_name)):
            unit = unit_by_name[unit_name]
            if unit.get("query_rc") != 0 or unit.get("ActiveState") != "active":
                unhealthy_units.append({
                    "unit": unit_name,
                    "active_state": unit.get("ActiveState"),
                    "sub_state": unit.get("SubState"),
                    "result": unit.get("Result"),
                    "query_rc": unit.get("query_rc"),
                })
        reasons = []
        if age is None:
            reasons.append("manifest timestamp missing or invalid")
        elif age > RUNTIME_MANIFEST_MAX_AGE_SECONDS:
            reasons.append("runtime manifest freshness expired")
        if missing_units:
            reasons.append(f"expected runtime units missing={len(missing_units)}")
        if unhealthy_units:
            reasons.append(f"expected runtime units unhealthy={len(unhealthy_units)}")
        status = "OK"
        if missing_units or unhealthy_units:
            status = "DEGRADED"
        elif age is None or age > RUNTIME_MANIFEST_MAX_AGE_SECONDS:
            status = "STALE"
        return {
            "status": status,
            "path": str(MANIFEST_PATH),
            "observed_at": generated_at,
            "valid_until": _valid_until(generated_at, RUNTIME_MANIFEST_MAX_AGE_SECONDS),
            "age_seconds": age,
            "freshness_seconds": RUNTIME_MANIFEST_MAX_AGE_SECONDS,
            "is_fresh": age is not None and age <= RUNTIME_MANIFEST_MAX_AGE_SECONDS,
            "reasons": reasons,
            "units": len(units),
            "expected_units": len(expected),
            "missing_units": missing_units,
            "unhealthy_units": unhealthy_units,
            "processes": len(data.get("hermes_processes", data.get("processes", []))),
        }
    except Exception as exc:
        return {"status": "INVALID", "path": str(MANIFEST_PATH), "detail": str(exc)}


def execution_projection(stale_running_seconds: int = 3600) -> dict[str, Any]:
    # Keep compatibility with read-only callers/tests that provide the legacy
    # dictionary-only projection input while production requests integrity
    # metadata from the same ledger scan.
    try:
        loaded = latest_jobs(include_integrity=True)
    except TypeError:
        loaded = latest_jobs()
    if isinstance(loaded, tuple):
        latest, integrity = loaded
    else:
        latest = loaded
        integrity = {"invalid_row_count": 0, "invalid_rows": []}
    counts: dict[str, int] = {}
    stale_running: list[dict[str, Any]] = []
    review_required = []
    started_requests = {job.get("request_id") for job in latest.values()
                        if job.get("kind") == "chart_multitimeframe"}
    for job in latest.values():
        state = str(job.get("state", "UNKNOWN"))
        counts[state] = counts.get(state, 0) + 1
        if job.get("delivery_pending") or (job.get("kind") == "telegram_chart_request"
                                           and job.get("request_id") not in started_requests):
            review_required.append({
                "job_id": job.get("job_id"), "kind": job.get("kind"),
                "reason": "delivery_unconfirmed" if job.get("delivery_pending") else "request_not_started",
                "age_seconds": _age_seconds(job.get("occurred_at")),
                "evidence_path": job.get("evidence_path"),
                "automatic_resend_allowed": False,
                "file_deliveries": [
                    {"artifact_id": key, "status": value.get("status"),
                     "message_id": value.get("message_id")}
                    for key, value in job.get("delivery_files", {}).items()
                ],
            })
        if state == "RUNNING":
            age = _age_seconds(job.get("occurred_at"))
            if age is not None and age > stale_running_seconds:
                stale_running.append({
                    "job_id": job.get("job_id"),
                    "kind": job.get("kind"),
                    "owner": job.get("owner"),
                    "age_seconds": round(age, 1),
                })
    for invalid in integrity["invalid_rows"]:
        review_required.append({
            "job_id": None,
            "kind": "execution_ledger",
            "reason": "ledger_row_invalid",
            "line": invalid["line"],
            "error": invalid["error"],
            "age_seconds": None,
            "evidence_path": None,
            "automatic_resend_allowed": False,
            "file_deliveries": [],
        })
    # FAILED_FINAL is a terminal, auditable outcome, not an active blocker.
    # Treating historical terminal rows as a live outage made the doctor
    # contradict the queue's terminal-state contract.
    terminal_failed_final = counts.get("FAILED_FINAL", 0)
    blocking = len({item["job_id"] for item in stale_running + review_required if item["job_id"]}) + integrity["invalid_row_count"]
    observed_values = [
        str(job.get("occurred_at"))
        for job in latest.values()
        if _parse_datetime(job.get("occurred_at")) is not None
    ]
    observed_at = max(observed_values, key=lambda value: _parse_datetime(value)) if observed_values else None
    return {
        "status": "DEGRADED" if blocking else "OK",
        "observed_at": observed_at,
        "evidence_type": "append_only_execution_ledger",
        "reasons": ([f"stale running jobs={len(stale_running)}"] if stale_running else [])
                   + ([f"review required jobs={len(review_required)}"] if review_required else [])
                   + ([f"invalid ledger rows={integrity['invalid_row_count']}"] if integrity["invalid_row_count"] else []),
        "review_required": review_required,
        "job_count": len(latest),
        "by_state": counts,
        "stale_running": stale_running,
        "blocking_count": blocking,
        "terminal_failed_final": terminal_failed_final,
        "ledger_integrity": integrity,
    }


def control_plane_projection() -> dict[str, Any]:
    runtime = runtime_projection()
    execution = execution_projection()
    status = "OK"
    reasons = [
        f"runtime:{reason}" for reason in runtime.get("reasons", [])
    ] + [
        f"execution:{reason}" for reason in execution.get("reasons", [])
    ]
    if runtime.get("status") in {"MISSING", "INVALID", "DEGRADED"} or execution["status"] == "DEGRADED":
        status = "DEGRADED"
    elif runtime.get("status") == "STALE":
        status = "STALE"
    return {
        "status": status,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "reasons": reasons,
        "runtime": runtime,
        "execution": execution,
    }
