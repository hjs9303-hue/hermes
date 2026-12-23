#!/usr/bin/env python3
"""
process_all_remaining.py — 남은 모든 대기 영상(659건)을 50개씩 순차 배치로 전자동 완결 처리
- v_educational_assets_linkage에서 READY_FOR_GENERATION 대상 소진 시까지 반복
- 배치마다 textbook_batch_pipeline.process_batch(50) 실행
- 매 배치 후 DB 커밋 및 상태 통계 출력
"""

import sys
import time
import psycopg2

sys.path.insert(0, '/home/fred9303/.hermes/scripts/knowledge_base')
from textbook_batch_pipeline import process_batch, get_db_conn

def get_remaining_count():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("""
    SELECT count(*) 
    FROM v_educational_assets_linkage 
    WHERE lifecycle_status = 'READY_FOR_GENERATION'
      AND transcript_length >= 2000
      AND (video_title NOT LIKE '%Welcome everyone to 2019%' AND video_title NOT LIKE '%2020 년 새해%');
    """)
    cnt = cur.fetchone()[0]
    conn.close()
    return cnt

def main():
    print(f"[{time.strftime('%X')}] Starting full-scale continuous textbook compounding pipeline...")
    total_processed = 0
    batch_size = 50
    batch_num = 1
    
    while True:
        remaining = get_remaining_count()
        print(f"\n>>> [Batch {batch_num}] Remaining to process: {remaining}")
        if remaining == 0:
            print("All eligible videos have been successfully processed!")
            break
            
        cur_batch_size = min(batch_size, remaining)
        t0 = time.time()
        processed = process_batch(cur_batch_size)
        elapsed = time.time() - t0
        
        if processed == 0:
            print("[WARN] No videos processed in this batch. Stopping to prevent loop.")
            break
            
        total_processed += processed
        print(f">>> [Batch {batch_num} Done] Processed: {processed} in {elapsed:.1f}s | Cumulative Processed: {total_processed}")
        batch_num += 1
        time.sleep(1)
        
    print(f"\n=======================================================")
    print(f"[{time.strftime('%X')}] Pipeline execution complete. Total processed: {total_processed}")
    
    # Send Telegram notification via dispatch_hermes_bot
    try:
        from daily_morning_lesson import send_dispatch_message
        msg = f"[헤르메스 복리 교재 파이프라인 완료]\n총 {total_processed}건의 신규 교재가 5435 educational_materials에 안전하게 적재되었습니다. 모든 대기 영상 처리가 완료되었습니다."
        ok = send_dispatch_message(msg)
        if ok:
            print("Telegram notification sent successfully via dispatch_hermes_bot.")
        else:
            print("Telegram notification failed via dispatch_hermes_bot.")
    except Exception as e:
        print(f"Telegram notification skipped/failed: {e}")

if __name__ == "__main__":
    main()

