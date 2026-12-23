#!/usr/bin/env python3
"""Reconcile news execution evidence with the authoritative queue state.

This is intentionally one-way: it never changes the queue.  It only closes
ledger records when the database already proves a terminal queue outcome.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config
from scripts.execution_ledger import DEFAULT_PATH, latest_jobs, transition


def reconcile(*, execute: bool, path: Path = DEFAULT_PATH) -> dict[str, int]:
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT raw_news_id, status, COALESCE(last_error, '')
                FROM news_queue
                WHERE status IN ('COMPLETED', 'FAILED_FINAL')
            """)
            rows = cur.fetchall()
    counts = {"scanned": 0, "closed_succeeded": 0, "closed_failed_final": 0, "skipped": 0}
    jobs = latest_jobs(path=path)
    for raw_id, status, error in rows:
        counts["scanned"] += 1
        job = jobs.get(f"news_queue:{raw_id}")
        if not job or job.get("state") not in {"RUNNING", "RETRYABLE"}:
            counts["skipped"] += 1
            continue
        if not execute:
            if status == "COMPLETED":
                counts["closed_succeeded"] += 1
            else:
                counts["closed_failed_final"] += 1
            continue
        if status == "COMPLETED":
            transition(job["job_id"], "SUCCEEDED", evidence_path=f"queue:{raw_id}:db_completed", path=path)
            counts["closed_succeeded"] += 1
        else:
            transition(job["job_id"], "FAILED_FINAL", evidence_path=f"queue:{raw_id}:db_failed_final:{error}", failure_class=error or "failed_final", path=path)
            counts["closed_failed_final"] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    print(json.dumps(reconcile(execute=args.execute), ensure_ascii=False))
