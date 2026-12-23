#!/usr/bin/env python3
"""
run_nvidia_full_batch_upgrade.py — 엔비디아 LLM을 활용한 5435 교재 전량 백그라운드 완전 자동 업그레이드
"""

import sys
import os
import re
import json
import time
import psycopg2
from datetime import datetime
from nvidia_real_textbook_builder import get_db_conn, generate_v3_master_textbook

def main():
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] NVIDIA 기반 전량 교재 업그레이드 시작...", flush=True)
    
    conn = get_db_conn()
    cur = conn.cursor()
    
    # Check column format_version = '3.0_nvidia' to allow resuming if interrupted!
    cur.execute("""
        SELECT em.material_id, em.source_video_id, 
               COALESCE(y.metadata->>'title', y.title) as title,
               COALESCE(y.metadata->>'channel', y.metadata->>'channel_title', '투자 전문 채널') as channel,
               y.transcript,
               em.series_id, em.series_part, em.series_total
        FROM educational_materials em
        JOIN youtube_assets y ON em.source_video_id = y.video_id
        WHERE length(y.transcript) >= 1500
          AND (em.format_version != '3.0_nvidia')
        ORDER BY em.created_at ASC;
    """)
    rows = cur.fetchall()
    total = len(rows)
    conn.close()
    
    print(f"총 처리 대상 교재: {total}건", flush=True)
    if total == 0:
        print("모든 교재가 이미 NVIDIA 3.0 정본으로 업그레이드 완료되어 있습니다.", flush=True)
        return
    
    speaker_pattern = re.compile(r'\[\s*(.+?)\s*(\d+)\s*(부|편)\s*\]|\(\s*(.+?)\s*(\d+)\s*(부|편)\s*\)')
    
    success_cnt = 0
    fail_cnt = 0
    t_start = time.time()
    
    for idx, r in enumerate(rows, 1):
        mat_id, vid, title, channel, transcript, series_id, series_part, series_total = r
        
        speaker = "시장 분석 전문가"
        m = speaker_pattern.search(title)
        if m:
            speaker = (m.group(1) or m.group(4) or '').strip()
        else:
            for cand in ["최재붕", "전인구", "김현준", "박순혁", "염승환", "강환국", "이형수", "이창대", "박진희", "정주용", "박두환"]:
                if cand in title or cand in transcript[:500]:
                    speaker = f"{cand} 전문가"
                    break
                    
        series_info = {
            "series_id": series_id,
            "series_part": series_part,
            "series_total": series_total
        }
        
        t0 = time.time()
        try:
            v3_text = generate_v3_master_textbook(title, speaker, transcript, vid, series_info)
            
            clean_title = title.split(' [')[0].split(' | ')[0].strip()
            clean_title = re.sub(r'^\(\d+화\)\s*', '', clean_title).replace('"', '').strip()
            
            conn = get_db_conn()
            cur = conn.cursor()
            cur.execute("""
                UPDATE educational_materials
                SET 
                    title = %s,
                    subtitle = %s,
                    core_topic = %s,
                    core_concept = %s,
                    easy_explanation = %s,
                    format_version = '3.0_nvidia',
                    difficulty = '실전',
                    updated_at = NOW()
                WHERE material_id = %s;
            """, (
                clean_title,
                f"{clean_title} 실전 3.0 과외 교재",
                clean_title,
                f"{clean_title}의 본질적 작동 원리와 실전 대응 전략",
                v3_text,
                mat_id
            ))
            conn.commit()
            conn.close()
            
            success_cnt += 1
            elapsed_item = time.time() - t0
            print(f"[{idx}/{total}] SUCCESS ({idx/total*100:.1f}%) | {clean_title[:25]}... ({elapsed_item:.1f}s)", flush=True)
            
        except Exception as e:
            fail_cnt += 1
            print(f"[{idx}/{total}] FAIL: {title[:20]} | Error: {e}", flush=True)
            time.sleep(1)
            
        time.sleep(0.2)
        
    total_elapsed = time.time() - t_start
    print(f"\n=======================================================", flush=True)
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 전량 업그레이드 완료!", flush=True)
    print(f"성공: {success_cnt}건, 실패: {fail_cnt}건, 총 소요 시간: {total_elapsed/60:.1f}분", flush=True)
    
    try:
        from daily_morning_lesson import send_dispatch_message
        msg = f"[헤르메스 복리 교재 3.0 엔비디아 전량 생성 완료]\n- 총 {success_cnt}건의 교재가 로컬 엔비디아 LLM을 통해 고품질 실전 과외 교재로 완벽하게 덮어씌워졌습니다.\n- 소요 시간: {total_elapsed/60:.1f}분"
        send_dispatch_message(msg)
        print("Telegram notification sent successfully.", flush=True)
    except Exception as e:
        print(f"Telegram failed: {e}", flush=True)

if __name__ == "__main__":
    main()
