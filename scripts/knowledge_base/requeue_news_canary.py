#!/usr/bin/env python3
"""Requeue exactly one approved long-news candidate for a canary run."""
from __future__ import annotations

import argparse
import json

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


def requeue(queue_id: int, *, execute: bool = False, reset_blocked: bool = False) -> dict[str, object]:
    with psycopg2.connect(connect_timeout=5, **get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.queue_id,c.raw_news_id,c.category,c.candidate_status,
                       q.status,q.attempts
                FROM news_retry_candidates c JOIN news_queue q ON q.id=c.queue_id
                WHERE c.queue_id=%s
                FOR UPDATE
            """, (queue_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"candidate not found: {queue_id}")
            qid, raw_id, category, candidate_status, status, attempts = row
            result = {"queue_id": qid, "raw_news_id": raw_id, "category": category,
                      "candidate_status": candidate_status, "queue_status": status,
                      "attempts": attempts, "executed": execute}
            allowed_statuses = {"OPEN"}
            if reset_blocked:
                allowed_statuses.add("BLOCKED_PROVIDER_COOLDOWN")
            if category != "LONG_EXTRACTION_REVIEW" or candidate_status not in allowed_statuses:
                raise ValueError("only OPEN or explicitly reset BLOCKED_PROVIDER_COOLDOWN LONG_EXTRACTION_REVIEW candidates may be requeued")
            if status not in {"FAILED", "RETRY"}:
                raise ValueError(f"queue is not safely requeueable: {status}")
            if execute:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS news_queue_reprocess_audit (
                        id BIGSERIAL PRIMARY KEY, queue_id BIGINT NOT NULL,
                        raw_news_id BIGINT NOT NULL, previous_status TEXT NOT NULL,
                        previous_attempts INTEGER NOT NULL, previous_error TEXT,
                        action TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """)
                cur.execute("""
                    INSERT INTO news_queue_reprocess_audit
                        (queue_id,raw_news_id,previous_status,previous_attempts,previous_error,action)
                        SELECT id,raw_news_id,status,attempts,last_error,'canary_long_extraction_budget_gate_retest'
                    FROM news_queue WHERE id=%s
                """, (queue_id,))
                cur.execute("""
                    UPDATE news_queue SET status='RETRY', attempts=0,
                        last_error='reprocess:canary_long_extraction_budget_gate_retest',
                        processed_at=NULL, completed_at=NULL, claimed_at=NULL, next_attempt_at=now()
                    WHERE id=%s AND status IN ('FAILED','RETRY')
                """, (queue_id,))
                cur.execute("""
                    UPDATE news_retry_candidates SET candidate_status='IN_PROGRESS',
                        reason='canary:budget_gate_retest', updated_at=now()
                    WHERE queue_id=%s
                """, (queue_id,))
                conn.commit()
            return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--queue-id', type=int, required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--reset-blocked', action='store_true',
                        help='allow exactly this canary to leave BLOCKED_PROVIDER_COOLDOWN')
    args = parser.parse_args()
    print(json.dumps(requeue(args.queue_id, execute=args.execute, reset_blocked=args.reset_blocked), ensure_ascii=False))
