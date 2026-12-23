#!/usr/bin/env python3
"""Repair only the 5435 bridge for classified news candidates.

This command never invokes the LLM and never changes the 5434 queue status.
It records the bridge result in the candidate lifecycle table.
"""
from __future__ import annotations

import json
import os

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config, get_operational_database_url
from scripts.knowledge_base.news_knowledge_bridge import save_event_to_5435


def run() -> dict[str, int]:
    os.environ.setdefault("DATABASE_URL", get_operational_database_url())
    with psycopg2.connect(connect_timeout=5, **get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT queue_id, raw_news_id
                FROM news_retry_candidates
                WHERE lifecycle_class='OPEN_BRIDGE_REPAIR'
                  AND candidate_status='OPEN'
                ORDER BY queue_id
            """)
            candidates = cur.fetchall()
    counts = {"selected": len(candidates), "resolved": 0, "idempotent": 0, "excluded": 0, "failed": 0}
    for queue_id, raw_news_id in candidates:
        try:
            result = save_event_to_5435(str(raw_news_id), batch_id=f"bridge-repair-news-{raw_news_id}") or {}
            status = str(result.get("status", "error"))
            if status in {"success", "saved"}:
                lifecycle, candidate_status, action = "RESOLVED_BRIDGE_REPAIR", "RESOLVED", "bridge_repaired"
                counts["resolved"] += 1
            elif status == "already_exists":
                lifecycle, candidate_status, action = "RESOLVED_IDEMPOTENT", "RESOLVED", "bridge_already_exists"
                counts["idempotent"] += 1
            elif status in {"SKIP", "skipped_personal_info"}:
                lifecycle, candidate_status, action = "EXCLUDED_POLICY", "FINALIZED", "bridge_policy_excluded"
                counts["excluded"] += 1
            else:
                lifecycle, candidate_status, action = "OPEN_BRIDGE_REPAIR", "OPEN", "bridge_retry_required"
                counts["failed"] += 1
            evidence = json.dumps(result, ensure_ascii=False, default=str)[:2000]
        except Exception as exc:
            lifecycle, candidate_status, action = "OPEN_BRIDGE_REPAIR", "OPEN", "investigate_bridge_exception"
            evidence = str(exc)[:2000]
            counts["failed"] += 1
        with psycopg2.connect(connect_timeout=5, **get_operational_db_config()) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE news_retry_candidates
                    SET lifecycle_class=%s, candidate_status=%s,
                        retry_allowed=(%s IN ('bridge_retry_required', 'investigate_bridge_exception')), next_action=%s,
                        classification_version='hermes-lifecycle-v1', evidence=%s,
                        updated_at=now()
                    WHERE queue_id=%s AND lifecycle_class='OPEN_BRIDGE_REPAIR'
                """, (lifecycle, candidate_status, action, action, evidence, queue_id))
            conn.commit()
    return counts


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False))
