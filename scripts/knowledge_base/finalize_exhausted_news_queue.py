#!/usr/bin/env python3
"""Finalize news extraction rows that exhausted the retry budget."""
from __future__ import annotations

import argparse
import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


def finalize(*, execute: bool) -> dict[str, int]:
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, raw_news_id, status, last_error, attempts
                FROM news_queue
                WHERE status = 'FAILED'
                  AND last_error = 'extraction_failed'
                  AND attempts >= 3
            """)
            rows = cur.fetchall()
            changed = 0
            if execute and rows:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS news_queue_lifecycle_audit (
                        queue_id BIGINT PRIMARY KEY,
                        raw_news_id BIGINT NOT NULL,
                        previous_status TEXT NOT NULL,
                        previous_error TEXT,
                        previous_attempts INTEGER NOT NULL,
                        action TEXT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """)
                cur.executemany("""
                    INSERT INTO news_queue_lifecycle_audit
                        (queue_id, raw_news_id, previous_status, previous_error,
                         previous_attempts, action)
                    VALUES (%s, %s, %s, %s, %s, 'finalize_exhausted_extraction')
                    ON CONFLICT (queue_id) DO NOTHING
                """, rows)
                cur.execute("""
                    UPDATE news_queue
                    SET status = 'FAILED_FINAL',
                        last_error = 'extraction_failed_max_attempts',
                        queue_lane = 'ARCHIVE',
                        lane_reason = 'extraction_failed_max_attempts',
                        completed_at = now()
                    WHERE status = 'FAILED'
                      AND last_error = 'extraction_failed'
                      AND attempts >= 3
                """)
                changed = cur.rowcount
                conn.commit()
            return {"candidates": len(rows), "changed": changed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    print(finalize(execute=args.execute))
