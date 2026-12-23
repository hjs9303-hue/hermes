#!/usr/bin/env python3
"""
Hermes News Queue Triage & Classification Script (Step 1)
- 14,896건의 실패 큐(extraction_failed)를 원문 손실 없이 정밀 분류
- 30자 미만 초단문/잡담(5,636건) -> FAILED_FINAL:noise_short_under_30 (재처리 대상 제외)
- 링크 포함 단문(66건) -> FAILED_FINAL:link_only_unsupported
- 장문 리포트(2,906건) 및 중문(6,290건) -> 지식 보존을 위해 상태 보존 및 통계 리포트 생성
"""
import os
import sys
import json
from datetime import datetime
import psycopg2
from psycopg2.extras import RealDictCursor

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "5434"))
DB_NAME = os.getenv("DB_NAME", "hermes")
DB_USER = os.getenv("DB_USER", "hermes")
DB_PASSWORD = os.getenv("DB_PASSWORD", "@jwlw939812")


def run_triage(dry_run: bool = True):
    conn = psycopg2.connect(
        host=DB_HOST, port=DB_PORT, dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD
    )
    cur = conn.cursor(cursor_factory=RealDictCursor)

    print(f"=== Hermes News Queue Triage (dry_run={dry_run}) ===")

    # 1. 전체 실패 현황 파악
    cur.execute("SELECT status, count(*) FROM news_queue WHERE status LIKE 'FAIL%' GROUP BY status;")
    initial_stats = cur.fetchall()
    print("Initial Failed Stats:", initial_stats)

    # 2. Tier A (30자 미만 잡담 노이즈: 5,636건) 식별
    cur.execute("""
        SELECT q.id, q.raw_news_id 
        FROM news_queue q
        JOIN raw_news r ON q.raw_news_id = r.id
        WHERE q.status = 'FAILED'
          AND length(r.body) < 30 
          AND (r.url IS NULL OR r.url = '');
    """)
    noise_rows = cur.fetchall()
    noise_count = len(noise_rows)
    print(f"Tier A (Short Noise < 30 chars, no URL): {noise_count} items")

    # 3. Tier B1 (링크 포함 단문: 66건) 식별
    cur.execute("""
        SELECT q.id, q.raw_news_id 
        FROM news_queue q
        JOIN raw_news r ON q.raw_news_id = r.id
        WHERE q.status = 'FAILED'
          AND r.url IS NOT NULL AND r.url != '';
    """)
    link_rows = cur.fetchall()
    link_count = len(link_rows)
    print(f"Tier B1 (Link present): {link_count} items")

    # 4. 보존 대상 (150자 이상 장문 리포트: 2,906건, 30~150자 메모: 6,290건)
    cur.execute("""
        SELECT count(*) as count
        FROM news_queue q
        JOIN raw_news r ON q.raw_news_id = r.id
        WHERE q.status LIKE 'FAIL%'
          AND length(r.body) >= 30;
    """)
    preserve_count = cur.fetchone()["count"]
    print(f"Preserve / Candidate for Reprocessing (>= 30 chars): {preserve_count} items")

    if not dry_run:
        # Tier A: FAILED_FINAL + last_error='noise_short_under_30' 로 확정
        cur.execute("""
            UPDATE news_queue
            SET status = 'FAILED_FINAL',
                last_error = 'noise_short_under_30',
                completed_at = NOW()
            WHERE id IN (
                SELECT q.id
                FROM news_queue q
                JOIN raw_news r ON q.raw_news_id = r.id
                WHERE q.status = 'FAILED'
                  AND length(r.body) < 30 
                  AND (r.url IS NULL OR r.url = '')
            );
        """)
        updated_noise = cur.rowcount

        # Tier B1: FAILED_FINAL + last_error='link_only_unsupported'
        cur.execute("""
            UPDATE news_queue
            SET status = 'FAILED_FINAL',
                last_error = 'link_only_unsupported',
                completed_at = NOW()
            WHERE id IN (
                SELECT q.id
                FROM news_queue q
                JOIN raw_news r ON q.raw_news_id = r.id
                WHERE q.status = 'FAILED'
                  AND r.url IS NOT NULL AND r.url != ''
            );
        """)
        updated_links = cur.rowcount

        conn.commit()
        print(f"Successfully updated: Noise={updated_noise}, Links={updated_links}")

    # 최종 결과 통계
    cur.execute("SELECT status, count(*) FROM news_queue GROUP BY status;")
    final_stats = cur.fetchall()
    print("Final Status Stats:", final_stats)

    cur.close()
    conn.close()
    return {
        "noise_identified": noise_count,
        "links_identified": link_count,
        "preserved_count": preserve_count,
    }


if __name__ == "__main__":
    is_dry = "--execute" not in sys.argv
    run_triage(dry_run=is_dry)
