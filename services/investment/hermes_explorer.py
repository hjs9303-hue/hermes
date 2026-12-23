#!/usr/bin/env python3
"""
Hermes Data Explorer
터미널에서 Hermes 의 데이터를 쉽게 조회하고 탐색하는 도구.
(Phase 3 원칙: 읽기 전용, 데이터 분석 및 탐색만 수행)
"""

import argparse
import logging
from sqlalchemy import text
from libs.core.database import db_session
from datetime import datetime, timedelta
import pytz

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("Explorer")
KST = pytz.timezone('Asia/Seoul')

def show_today_news(limit=10):
    """오늘 수집된 뉴스를 요약해서 보여줍니다."""
    with db_session() as sess:
        now_kst = datetime.now(KST)
        start = now_kst.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(pytz.utc)
        
        rows = sess.execute(text("""
        SELECT title, source_type, created_at 
        FROM raw_news 
        WHERE created_at >= :start 
        ORDER BY created_at DESC 
        LIMIT :lim
        """), {"start": start, "lim": limit}).fetchall()
        
        print(f"\n📰 **Today's News **({len(rows)} items)")
        print("-" * 80)
        for title, src, ts in rows:
            print(f"[{ts.astimezone(KST).strftime('%H:%M')}] ({src}) {title[:60]}...")
        print("-" * 80)

def show_missed_news(limit=10):
    """놓친 보석 (Golden Dataset) 을 보여줍니다."""
    with db_session() as sess:
        rows = sess.execute(text("""
        SELECT title, missed_category, severity, failure_reason 
        FROM audit_false_negatives 
        ORDER BY 
            CASE WHEN severity='CRITICAL' THEN 1 WHEN severity='HIGH' THEN 2 ELSE 3 END,
            audited_at DESC
        LIMIT :lim
        """), {"lim": limit}).fetchall()
        
        print(f"\n💎 **Missed Opportunities **(Golden Dataset)")
        print("-" * 80)
        if not rows:
            print("No missed news recorded yet.")
        else:
            for title, cat, sev, reason in rows:
                rtxt = reason.split('_')[0] if reason else "Unknown"
                print(f"[{sev}] ({cat}) - {rtxt}: {title[:60]}...")
        print("-" * 80)

def show_source_stats():
    """소스별 수집 통계를 보여줍니다."""
    with db_session() as sess:
        rows = sess.execute(text("""
        SELECT source_type, COUNT(*) as cnt, 
               COUNT(DISTINCT content_hash) as unique_cnt
        FROM raw_news 
        WHERE created_at > NOW() - INTERVAL '24 hours'
        GROUP BY source_type 
        ORDER BY cnt DESC
        """)).fetchall()
        
        print(f"\n📊 **Source Statistics **(Last 24h)")
        print("-" * 40)
        print(f"{'Source':<20} | {'Total':<10} | {'Unique':<10}")
        print("-" * 40)
        for src, total, unique in rows:
            print(f"{src:<20} | {total:<10} | {unique:<10}")
        print("-" * 40)

def main():
    parser = argparse.ArgumentParser(description="Hermes Data Explorer")
    parser.add_argument('--today', action='store_true', help="Show today's news")
    parser.add_argument('--missed', action='store_true', help="Show missed news (Golden Dataset)")
    parser.add_argument('--sources', action='store_true', help="Show source statistics")
    parser.add_argument('--all', action='store_true', help="Show all summaries")
    
    args = parser.parse_args()
    
    if not (args.today or args.missed or args.sources or args.all):
        parser.print_help()
        return

    if args.all or args.today:
        show_today_news()
    if args.all or args.missed:
        show_missed_news()
    if args.all or args.sources:
        show_source_stats()

if __name__ == "__main__":
    main()