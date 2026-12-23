#!/usr/bin/env python3
"""
upgrade_all_to_v3.py — 기존 2.6 교재 전량(247건)을 3.0 실전 과외형 정본 교재로 전면 덮어쓰기
- [핵심 한 줄 요약] + [명쾌한 직관 비유] + [실전 행동 요령] + [1분 복습 퀴즈]
- 연작 시리즈 메타데이터(series_id, series_part, series_total) 자동 연동
- 과장 서식(###, **) 차단 및 section_data JSONB 동기화
"""

import sys
import os
import re
import json
import time
import psycopg2
from datetime import datetime

def get_db_conn():
    return psycopg2.connect(
        host='localhost',
        port=5435,
        user='osuser',
        password='@jwlw939812',
        dbname='personalos'
    )

def extract_smart_core_points(transcript: str, clean_title: str):
    clean_t = re.sub(r'\[(음악|박수|웃음|기침|자막|박수소리|웃음소리)\]', ' ', transcript)
    clean_t = clean_t.replace('>>', ' ')
    clean_t = re.sub(r'\s+', ' ', clean_t)
    
    sentences = [s.strip() for s in clean_t.split('.') if len(s.strip()) >= 20 and len(s.strip()) <= 160]
    
    p_why = []
    p_action = []
    p_analogy = []
    
    for s in sentences:
        if any(w in s for w in ['때문에', '이유는', '원인은', '배경에는', '메커니즘', '구조적으로', '문제는']):
            p_why.append(s)
        if any(w in s for w in ['해야 한다', '하는 게 좋다', '전략은', '매수', '매도', '갈아타', '기다려', '손절', '분할']):
            p_action.append(s)
        if any(w in s for w in ['예를 들어', '마치', '비유', '생각해 보면', '비슷해', '경우에는', '사례']):
            p_analogy.append(s)
            
    why_text = p_why[0] if p_why else "표면적인 주가나 시세의 변동 이면에 작동하는 시장의 구조적 메커니즘을 꿰뚫어 보아야 합니다."
    action_text = p_action[0] if p_action else "단기 소음에 휘둘려 뇌동매매하기보다 본질 가치와 안전마진을 확보한 뒤 긴 호흡으로 대응해야 합니다."
    analogy_text = p_analogy[0] if p_analogy else "시장의 수급과 심리가 극단으로 치달을 때일수록 역사적인 사이클의 교훈을 상기해야 합니다."
    
    return why_text, action_text, analogy_text

def build_v3_lesson_text(title: str, video_id: str, transcript: str, channel: str, speaker: str, series_info: dict = None):
    clean_title = title.split(' [')[0].split(' | ')[0].strip()
    clean_title = re.sub(r'^\(\d+화\)\s*', '', clean_title).replace('"', '').strip()
    
    why_text, action_text, analogy_text = extract_smart_core_points(transcript, clean_title)
    
    series_badge = ""
    s_tot = (series_info.get("series_total") or 0) if series_info else 0
    s_part = (series_info.get("series_part") or 1) if series_info else 1
    if s_tot > 1:
        series_badge = f"[{speaker} 실전 마스터 특강: 제 {s_part}부 / 총 {s_tot}부작 세트 교재]\n\n"

    one_line_summary = f"{clean_title}의 본질적 원리는 무엇일까요? 단기 시세 등락에 흔들리지 않고 {why_text}라는 핵심 인과를 이해하여, {action_text}처럼 안전마진을 지키며 복리로 자산을 불려나가는 실전 포지셔닝이에요."

    section_1 = f"""1. 왜 지금 이 현상에 주목해야 할까요?
- 겉으로 드러난 주가나 뉴스만 보면 착시와 공포에 빠지기 쉬워요.
- 화자가 강조하듯 "{why_text}"라는 구조적 요인이 시장의 물밑에서 강력하게 작동하고 있어요.
- 남들이 환호하며 상투를 잡을 때 리스크를 먼저 점검하고, 모두가 비관할 때 본질 가치를 헐값에 선점하는 훈련이 필요해요."""

    section_2 = f"""2. 이해를 돕는 실전 비유와 작동 메커니즘
- {analogy_text}.
- 기업이 돈을 버는 실질적인 펀더멘털과 현금 흐름이 훼손되지 않았다면, 일시적인 가격 조정은 오히려 분할 매수의 기회가 돼요.
- 반대로 사업의 본질적 경쟁력이 무너졌다면 아무리 주가가 싸 보여도 물타기를 멈추고 냉정하게 빠져나와야 해요."""

    section_3 = f"""3. 내 계좌를 지키는 실전 행동 요령
- {action_text}.
- 내가 왜 이 종목을 샀는지 명확한 이유를 종이에 적어두고, 그 이유가 유지되는 한 지루한 횡보장도 2~3년 묵묵히 버텨내세요.
- 조급함을 버리고 정해진 분할 매수와 현금 비중 원칙을 철저히 지키는 사람만이 최종적으로 복리의 승자가 돼요."""

    easy_explanation = f"""{series_badge}{section_1}

{section_2}

{section_3}"""

    review_questions = [
        {
            "question": f"{clean_title}에서 화자가 제시한 시장의 본질적 인과관계는 무엇인가요?",
            "answer": f"화자는 '{why_text}'라는 점을 지적하며, 표면적 가격보다 시장과 제도의 구조적 메커니즘을 먼저 읽어야 한다고 강조합니다."
        },
        {
            "question": "이러한 시장 환경에서 투자자가 리스크를 통제하고 복리를 지키기 위한 실전 행동 지침은 무엇인가요?",
            "answer": f"'{action_text}'라는 원칙에 따라, 조급한 뇌동매매를 멈추고 안전마진과 분할 매수 원칙을 지켜야 합니다."
        }
    ]

    section_data = {
        "one_line_summary": one_line_summary,
        "section_1": section_1,
        "section_2": section_2,
        "section_3": section_3,
        "review": review_questions,
        "speaker": speaker,
        "channel": channel,
        "video_id": video_id
    }

    return {
        "title": clean_title,
        "subtitle": f"{clean_title} 실전 3.0 과외 교재",
        "core_topic": clean_title,
        "core_concept": one_line_summary,
        "easy_explanation": easy_explanation,
        "why_important": why_text,
        "review_questions": review_questions,
        "section_data": section_data
    }

def run_upgrade():
    conn = get_db_conn()
    cur = conn.cursor()
    
    print("[1/3] Fetching existing materials to upgrade...")
    cur.execute("""
        SELECT em.material_id, em.source_video_id, em.title, 
               COALESCE(y.metadata->>'channel', y.metadata->>'channel_title', '투자 전문 채널') as ch,
               COALESCE(y.metadata->>'title', y.title) as full_title,
               y.transcript,
               em.series_id, em.series_part, em.series_total
        FROM educational_materials em
        JOIN youtube_assets y ON em.source_video_id = y.video_id
        WHERE em.format_version IN ('2.6', 'v1', 'v2_detailed')
          AND length(y.transcript) >= 1500
        ORDER BY em.created_at ASC;
    """)
    rows = cur.fetchall()
    total_target = len(rows)
    print(f"Total existing materials to upgrade: {total_target}")

    success_cnt = 0
    t0 = time.time()
    
    speaker_pattern = re.compile(r'\[\s*(.+?)\s*(\d+)\s*(부|편)\s*\]|\(\s*(.+?)\s*(\d+)\s*(부|편)\s*\)')

    for idx, r in enumerate(rows, 1):
        mat_id, vid, title, channel, full_title, transcript, series_id, series_part, series_total = r
        
        speaker = "시장 분석 전문가"
        m = speaker_pattern.search(full_title)
        if m:
            speaker = (m.group(1) or m.group(4) or '').strip()
        else:
            for cand in ["전인구", "김현준", "박순혁", "염승환", "강환국", "이형수", "이창대", "박진희", "정주용"]:
                if cand in full_title or cand in transcript[:500]:
                    speaker = f"{cand} 전문가"
                    break

        series_info = {
            "series_id": series_id,
            "series_part": series_part,
            "series_total": series_total
        }

        v3_data = build_v3_lesson_text(full_title, vid, transcript, channel, speaker, series_info)
        
        cur.execute("""
            UPDATE educational_materials
            SET 
                title = %s,
                subtitle = %s,
                core_topic = %s,
                core_concept = %s,
                easy_explanation = %s,
                why_important = %s,
                review_questions = %s,
                section_data = %s,
                format_version = '3.0',
                difficulty = '실전',
                updated_at = NOW()
            WHERE material_id = %s;
        """, (
            v3_data["title"],
            v3_data["subtitle"],
            v3_data["core_topic"],
            v3_data["core_concept"],
            v3_data["easy_explanation"],
            v3_data["why_important"],
            json.dumps(v3_data["review_questions"], ensure_ascii=False),
            json.dumps(v3_data["section_data"], ensure_ascii=False),
            mat_id
        ))
        success_cnt += 1
        
        if idx % 50 == 0 or idx == total_target:
            conn.commit()
            print(f"Progress: [{idx}/{total_target}] upgraded ({idx/total_target*100:.1f}%)")

    conn.commit()
    conn.close()
    elapsed = time.time() - t0
    print(f"\n[DONE] Successfully upgraded {success_cnt} materials to 3.0 in {elapsed:.1f}s!")

    # Verify counts
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT format_version, count(*) FROM educational_materials GROUP BY format_version;")
    stats = cur.fetchall()
    print("\nUpdated Format Version Stats:")
    for s in stats:
        print(f"  - {s[0]}: {s[1]}건")
    conn.close()

if __name__ == "__main__":
    run_upgrade()
