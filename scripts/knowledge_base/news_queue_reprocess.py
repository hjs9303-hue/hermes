#!/usr/bin/env python3
"""Safely requeue final news extraction failures.

Only FAILED_FINAL rows whose reason is extraction_failed are selected.
Noise and link-only rows stay permanently excluded.  Every change is copied
to an audit table before the queue row is reset, so the operation is reversible
at the data level and safe to repeat.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS news_queue_reprocess_audit (
    id BIGSERIAL PRIMARY KEY,
    queue_id BIGINT NOT NULL,
    raw_news_id BIGINT NOT NULL,
    previous_status TEXT NOT NULL,
    previous_attempts INTEGER NOT NULL,
    previous_error TEXT,
    action TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

TARGET = """
SELECT id, raw_news_id, status, attempts, last_error
FROM news_queue
WHERE status = 'FAILED_FINAL'
  AND last_error = 'extraction_failed'
ORDER BY created_at ASC, id ASC
"""


def run(execute: bool) -> int:
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute(TARGET)
            rows = cur.fetchall()
            print(f"재처리 대상: {len(rows)}건")
            print("제외 대상: noise_short_under_30, link_only_unsupported")
            if not execute:
                return len(rows)

            cur.execute(AUDIT_DDL)
            cur.executemany(
                """
                INSERT INTO news_queue_reprocess_audit
                    (queue_id, raw_news_id, previous_status, previous_attempts, previous_error, action)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (queue_id, raw_id, status, attempts, error, "requeue_extraction_failed")
                    for queue_id, raw_id, status, attempts, error in rows
                ],
            )
            cur.execute(
                """
                UPDATE news_queue
                SET status = 'RETRY',
                    attempts = 0,
                    last_error = 'reprocess:extraction_failed',
                    processed_at = NULL,
                    completed_at = NULL,
                    claimed_at = NULL,
                    next_attempt_at = now()
                WHERE status = 'FAILED_FINAL'
                  AND last_error = 'extraction_failed'
                """
            )
            updated = cur.rowcount
            print(f"재처리 큐 투입: {updated}건")
            print(f"감사 시각: {datetime.now(timezone.utc).isoformat()}")
            return updated


def quarantine_reprocessed_noise(execute: bool) -> int:
    """Remove short chat-like rows from the retry stream after inspection."""
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*)
                FROM news_queue q
                JOIN raw_news r ON r.id = q.raw_news_id
                JOIN news_queue_reprocess_audit a ON a.queue_id = q.id
                WHERE a.action = 'requeue_extraction_failed'
                  AND q.status IN ('RETRY', 'FAILED')
                  AND length(COALESCE(r.body, '')) < 30
                  AND (r.url IS NULL OR r.url = '')
                """
            )
            count = cur.fetchone()[0]
            print(f"재처리 제외할 짧은 노이즈: {count}건")
            if not execute:
                return count
            cur.execute(
                """
                UPDATE news_queue q
                SET status = 'FAILED_FINAL',
                    last_error = 'noise_short_under_30',
                    completed_at = now(),
                    processed_at = NULL,
                    claimed_at = NULL
                FROM raw_news r
                JOIN news_queue_reprocess_audit a ON a.raw_news_id = r.id
                WHERE q.raw_news_id = r.id
                  AND a.queue_id = q.id
                  AND a.action = 'requeue_extraction_failed'
                  AND q.status IN ('RETRY', 'FAILED')
                  AND length(COALESCE(r.body, '')) < 30
                  AND (r.url IS NULL OR r.url = '')
                """
            )
            print(f"노이즈 보관 완료: {cur.rowcount}건")
            return cur.rowcount


def requeue_long_failures(execute: bool, minimum_chars: int = 200) -> int:
    """Requeue only failed extraction rows with enough source text."""
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT q.id, q.raw_news_id, q.status, q.attempts, q.last_error
                FROM news_queue q
                JOIN raw_news r ON r.id = q.raw_news_id
                WHERE q.status = 'FAILED'
                  AND q.last_error = 'extraction_failed'
                  AND length(COALESCE(r.body, '')) >= %s
                ORDER BY r.collected_at ASC, q.id ASC
                """,
                (minimum_chars,),
            )
            rows = cur.fetchall()
            print(f"긴 원문 재처리 대상: {len(rows)}건 (본문 {minimum_chars}자 이상)")
            if not execute:
                return len(rows)
            cur.execute(AUDIT_DDL)
            cur.executemany(
                """
                INSERT INTO news_queue_reprocess_audit
                    (queue_id, raw_news_id, previous_status, previous_attempts, previous_error, action)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (queue_id, raw_id, status, attempts, error, "requeue_failed_long")
                    for queue_id, raw_id, status, attempts, error in rows
                ],
            )
            cur.execute(
                """
                UPDATE news_queue q
                SET status = 'RETRY', attempts = 0,
                    last_error = 'reprocess:extraction_failed_long',
                    processed_at = NULL, completed_at = NULL,
                    claimed_at = NULL, next_attempt_at = now()
                FROM raw_news r
                WHERE q.raw_news_id = r.id
                  AND q.status = 'FAILED'
                  AND q.last_error = 'extraction_failed'
                  AND length(COALESCE(r.body, '')) >= %s
                """,
                (minimum_chars,),
            )
            print(f"긴 원문 재처리 큐 투입: {cur.rowcount}건")
            return cur.rowcount


def quarantine_short_failures(execute: bool, minimum_chars: int = 200) -> int:
    """Stop retry churn for failed extraction rows below the useful-text cutoff."""
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*)
                FROM news_queue q
                JOIN raw_news r ON r.id = q.raw_news_id
                WHERE q.status = 'FAILED'
                  AND q.last_error = 'extraction_failed'
                  AND length(COALESCE(r.body, '')) < %s
                """,
                (minimum_chars,),
            )
            count = cur.fetchone()[0]
            print(f"재시도 제외할 짧은 실패 원문: {count}건 (본문 {minimum_chars}자 미만)")
            if not execute:
                return count
            cur.execute(AUDIT_DDL)
            cur.execute(
                """
                INSERT INTO news_queue_reprocess_audit
                    (queue_id, raw_news_id, previous_status, previous_attempts, previous_error, action)
                SELECT q.id, q.raw_news_id, q.status, q.attempts, q.last_error,
                       'classify_short_extraction_failure'
                FROM news_queue q
                JOIN raw_news r ON r.id = q.raw_news_id
                WHERE q.status = 'FAILED'
                  AND q.last_error = 'extraction_failed'
                  AND length(COALESCE(r.body, '')) < %s
                """,
                (minimum_chars,),
            )
            cur.execute(
                """
                UPDATE news_queue q
                SET status = 'FAILED_FINAL',
                    last_error = 'short_extraction_failure_under_500',
                    completed_at = now(), processed_at = NULL, claimed_at = NULL
                FROM raw_news r
                WHERE q.raw_news_id = r.id
                  AND q.status = 'FAILED'
                  AND q.last_error = 'extraction_failed'
                  AND length(COALESCE(r.body, '')) < %s
                """,
                (minimum_chars,),
            )
            print(f"짧은 실패 원문 보관 완료: {cur.rowcount}건")
            return cur.rowcount


def main() -> int:
    parser = argparse.ArgumentParser(description="Requeue only final extraction failures")
    parser.add_argument("--execute", action="store_true", help="apply the requeue")
    parser.add_argument("--quarantine-noise", action="store_true", help="exclude short chat-like rows")
    parser.add_argument("--requeue-long", action="store_true", help="requeue failed rows with substantial source text")
    parser.add_argument("--quarantine-short", action="store_true", help="quarantine failed rows below the text cutoff")
    parser.add_argument("--min-chars", type=int, default=500)
    args = parser.parse_args()
    if args.quarantine_short:
        quarantine_short_failures(args.execute, args.min_chars)
    elif args.requeue_long:
        requeue_long_failures(args.execute, args.min_chars)
    elif args.quarantine_noise:
        quarantine_reprocessed_noise(args.execute)
    else:
        run(args.execute)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
