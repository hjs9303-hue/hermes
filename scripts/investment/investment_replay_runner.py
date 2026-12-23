#!/usr/bin/env python3
"""investment_replay_runner.py — 투자 판단 로그 → 복기 개념 자동 생성 래퍼."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.investment.investment_replay_bridge import save_decision_replay
from libs.core.db_config import get_knowledge_db_config

import psycopg2

def main():
    db_config = get_knowledge_db_config()
    conn = psycopg2.connect(**db_config)
    cur = conn.cursor()
    cur.execute("""
        SELECT dl.id, so.id
        FROM decision_log dl
        JOIN signal_outcome so ON so.source_key = 'decision_log:' || dl.id::text
        LEFT JOIN concepts c ON c.name = '[투자 복기] ' || dl.ticker || ' ' || dl.proposal || ' ' || dl.created_at::date
        WHERE c.concept_id IS NULL
        ORDER BY dl.created_at DESC
        LIMIT 20
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()

    created = 0
    for decision_id, outcome_id in rows:
        cid = save_decision_replay(decision_id, outcome_id)
        if cid:
            created += 1

    print(f"Investment replay: {created}/{len(rows)} replays created")
    return 0

if __name__ == "__main__":
    sys.exit(main())
