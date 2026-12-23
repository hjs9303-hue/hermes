#!/usr/bin/env python3
"""Finalize abandoned historical news retries without deleting source data.

These rows were created by an old backfill pass with attempts=0 and have
remained RETRY since July.  They must not compete with live news processing.
"""
from __future__ import annotations

import argparse
import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


DDL = """
CREATE TABLE IF NOT EXISTS news_queue_lifecycle_audit (
    queue_id BIGINT PRIMARY KEY,
    raw_news_id BIGINT NOT NULL,
    previous_status TEXT NOT NULL,
    previous_error TEXT,
    previous_attempts INTEGER NOT NULL,
    action TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


def finalize(*, execute: bool) -> dict[str, int]:
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, raw_news_id, status, last_error, attempts
                FROM news_queue
                WHERE status = 'RETRY'
                  AND last_error = 'historical_backfill_retry'
                  AND attempts = 0
                  AND created_at < now() - interval '7 days'
            """)
            rows = cur.fetchall()
            if execute and rows:
                cur.execute(DDL)
                cur.executemany("""
                    INSERT INTO news_queue_lifecycle_audit
                        (queue_id, raw_news_id, previous_status, previous_error,
                         previous_attempts, action)
                    VALUES (%s, %s, %s, %s, %s, 'finalize_stale_historical_retry')
                    ON CONFLICT (queue_id) DO NOTHING
                """, rows)
                cur.execute("""
                    UPDATE news_queue
                    SET status = 'FAILED_FINAL',
                        last_error = 'historical_backfill_expired',
                        queue_lane = 'ARCHIVE',
                        lane_reason = 'historical_backfill_expired',
                        processed_at = NULL,
                        completed_at = now()
                    WHERE status = 'RETRY'
                      AND last_error = 'historical_backfill_retry'
                      AND attempts = 0
                      AND created_at < now() - interval '7 days'
                """)
                changed = cur.rowcount
                conn.commit()
            else:
                changed = 0
            return {"candidates": len(rows), "changed": changed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    print(finalize(execute=args.execute))
