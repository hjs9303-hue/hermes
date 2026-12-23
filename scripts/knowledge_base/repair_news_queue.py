#!/usr/bin/env python3
"""Repair-only worker for the NEWS_QUEUE REPAIR lane.

This worker never calls an LLM. It only retries deterministic 5435 bridge
operations and moves successful/idempotent results to the archive lane.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES_HOME = Path('/home/fred9303/.hermes')
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_operational_db_config, get_operational_database_url

os.environ.setdefault("DATABASE_URL", get_operational_database_url())
from scripts.knowledge_base.news_knowledge_bridge import save_event_to_5435
import psycopg2


def run(limit: int = 10) -> dict[str, int]:
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, raw_news_id
                FROM news_queue
                WHERE queue_lane = 'REPAIR'
                  AND status = 'PARTIAL'
                  AND (last_error LIKE 'bridge_error:%%'
                       OR last_error = 'bridge_skipped:error')
                  AND COALESCE(next_attempt_at, now()) <= now()
                ORDER BY priority_score DESC NULLS LAST, created_at
                LIMIT %s
                FOR UPDATE SKIP LOCKED
            """, (limit,))
            rows = cur.fetchall()
            if rows:
                cur.executemany(
                    "UPDATE news_queue SET claimed_at=now() WHERE id=%s",
                    [(row[0],) for row in rows],
                )
            conn.commit()

    counts = {"selected": len(rows), "repaired": 0, "idempotent": 0, "failed": 0}
    for queue_id, raw_news_id in rows:
        try:
            result = save_event_to_5435(
                str(raw_news_id), batch_id=f"repair-news-{raw_news_id}"
            ) or {}
            status = str(result.get("status", "")).upper()
            if status in {"SUCCESS", "SAVED", "ALREADY_EXISTS"}:
                action = "bridge_idempotent" if status == "ALREADY_EXISTS" else "bridge_repaired"
                counts["idempotent" if status == "ALREADY_EXISTS" else "repaired"] += 1
                with psycopg2.connect(**get_operational_db_config()) as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            UPDATE news_queue
                            SET status='COMPLETED', queue_lane='ARCHIVE',
                                lane_reason=%s, last_error=%s,
                                completed_at=now(), next_attempt_at=NULL
                            WHERE id=%s
                        """, (action, action, queue_id))
                    conn.commit()
            elif status in {"SKIP", "SKIPPED_PERSONAL_INFO", "SKIPPED_EMPTY_CONCEPT", "SKIPPED_URL_ONLY"}:
                with psycopg2.connect(**get_operational_db_config()) as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            UPDATE news_queue
                            SET status='COMPLETED', queue_lane='ARCHIVE',
                                lane_reason='bridge_policy_excluded',
                                last_error='bridge_policy_excluded',
                                completed_at=now(), next_attempt_at=NULL
                            WHERE id=%s
                        """, (queue_id,))
                    conn.commit()
                counts["repaired"] += 1
            else:
                raise RuntimeError(json.dumps(result, ensure_ascii=False, default=str)[:1000])
        except Exception as exc:
            counts["failed"] += 1
            with psycopg2.connect(**get_operational_db_config()) as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE news_queue
                        SET attempts=attempts+1, claimed_at=NULL,
                            next_attempt_at=%s, lane_reason='bridge_retry_failed',
                            last_error=%s
                        WHERE id=%s
                    """, (
                        datetime.now(timezone.utc) + timedelta(minutes=30),
                        f"bridge_retry_failed:{str(exc)[:800]}", queue_id,
                    ))
                conn.commit()
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    print(json.dumps(run(max(1, min(args.limit, 50))), ensure_ascii=False))
