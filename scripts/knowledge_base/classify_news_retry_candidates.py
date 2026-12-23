#!/usr/bin/env python3
"""Classify news failures without blindly spending another LLM call.

The queue remains authoritative for processing state.  This table is a
reviewable decision layer: extraction failures and bridge failures must not
share a retry policy.
"""
from __future__ import annotations

import argparse
import json

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


DDL = """
CREATE TABLE IF NOT EXISTS news_retry_candidates (
    queue_id BIGINT PRIMARY KEY,
    raw_news_id BIGINT NOT NULL,
    category TEXT NOT NULL,
    reason TEXT NOT NULL,
    source_length INTEGER NOT NULL,
    attempts INTEGER NOT NULL,
    candidate_status TEXT NOT NULL DEFAULT 'OPEN',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

ALTERS = """
ALTER TABLE news_retry_candidates
    ADD COLUMN IF NOT EXISTS lifecycle_class TEXT,
    ADD COLUMN IF NOT EXISTS retry_allowed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS next_action TEXT,
    ADD COLUMN IF NOT EXISTS classification_version TEXT,
    ADD COLUMN IF NOT EXISTS evidence TEXT
"""


def classify(*, execute: bool = False) -> dict[str, int]:
    with psycopg2.connect(connect_timeout=5, **get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT q.id, q.raw_news_id, q.status, q.attempts,
                       COALESCE(q.last_error, ''), length(COALESCE(r.body, ''))
                FROM news_queue q JOIN raw_news r ON r.id=q.raw_news_id
                WHERE (q.status IN ('FAILED', 'RETRY') AND q.last_error='extraction_failed')
                   OR (q.status='PARTIAL' AND q.last_error LIKE 'bridge_%')
            """)
            rows = cur.fetchall()
            counts: dict[str, int] = {}
            candidates = []
            for queue_id, raw_id, status, attempts, error, length in rows:
                if error.startswith('bridge_'):
                    category, reason = 'BRIDGE_REPAIR', error
                elif length >= 500:
                    category, reason = 'LONG_EXTRACTION_REVIEW', 'long_source_after_extraction_failure'
                else:
                    category, reason = 'SHORT_FINAL', 'short_source_not_worth_llm_retry'
                counts[category] = counts.get(category, 0) + 1
                candidates.append((queue_id, raw_id, category, reason, length, attempts))
            if execute:
                cur.execute(DDL)
                cur.execute(ALTERS)
                cur.executemany("""
                    INSERT INTO news_retry_candidates
                        (queue_id, raw_news_id, category, reason, source_length, attempts)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (queue_id) DO UPDATE SET
                        category=EXCLUDED.category, reason=EXCLUDED.reason,
                        source_length=EXCLUDED.source_length, attempts=EXCLUDED.attempts,
                        updated_at=now()
                """, candidates)
                # Lifecycle classification is deterministic and intentionally
                # separate from queue status.  Queue status says what the
                # worker did; this says what Hermes is allowed to do next.
                cur.execute("""
                    UPDATE news_retry_candidates
                    SET lifecycle_class='FINALIZED_NO_RETRY', retry_allowed=FALSE,
                        next_action='none_source_preserved',
                        classification_version='hermes-lifecycle-v1',
                        evidence=reason, candidate_status='FINALIZED', updated_at=now()
                    WHERE category='SHORT_FINAL'
                """)
                cur.execute("""
                    UPDATE news_retry_candidates
                    SET lifecycle_class=CASE
                            WHEN reason LIKE '%personal_info%' OR reason='bridge_skipped:SKIP'
                                THEN 'EXCLUDED_POLICY'
                            WHEN reason LIKE '%already_exists%' OR reason LIKE '%duplicate key%'
                                THEN 'RESOLVED_IDEMPOTENT'
                            ELSE 'OPEN_BRIDGE_REPAIR'
                        END,
                        retry_allowed=CASE
                            WHEN reason LIKE '%personal_info%' OR reason='bridge_skipped:SKIP'
                                THEN FALSE
                            WHEN reason LIKE '%already_exists%' OR reason LIKE '%duplicate key%'
                                THEN FALSE
                            ELSE TRUE
                        END,
                        next_action=CASE
                            WHEN reason LIKE '%personal_info%' OR reason='bridge_skipped:SKIP'
                                THEN 'none_policy_excluded_source_preserved'
                            WHEN reason LIKE '%already_exists%' OR reason LIKE '%duplicate key%'
                                THEN 'verify_existing_projection_only'
                            ELSE 'retry_bridge_only_after_idempotency_check'
                        END,
                        classification_version='hermes-lifecycle-v1',
                        evidence=reason,
                        candidate_status=CASE
                            WHEN reason LIKE '%personal_info%' OR reason='bridge_skipped:SKIP'
                                THEN 'FINALIZED'
                            WHEN reason LIKE '%already_exists%' OR reason LIKE '%duplicate key%'
                                THEN 'RESOLVED'
                            ELSE 'OPEN'
                        END,
                        updated_at=now()
                    WHERE category='BRIDGE_REPAIR'
                """)
                cur.execute("""
                    UPDATE news_retry_candidates
                    SET lifecycle_class='REVIEW_REQUIRED', retry_allowed=FALSE,
                        next_action='provider_budget_gate_then_one_canary',
                        classification_version='hermes-lifecycle-v1',
                        evidence=reason,
                        candidate_status=CASE
                            WHEN candidate_status='BLOCKED_PROVIDER_COOLDOWN'
                                THEN 'BLOCKED_PROVIDER_COOLDOWN'
                            ELSE 'REVIEW_REQUIRED'
                        END,
                        updated_at=now()
                    WHERE category='LONG_EXTRACTION_REVIEW'
                """)
                conn.commit()
            counts['total'] = len(candidates)
            counts['recorded'] = len(candidates) if execute else 0
            return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    print(json.dumps(classify(execute=args.execute), ensure_ascii=False))
