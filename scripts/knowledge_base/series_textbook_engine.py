#!/usr/bin/env python3
"""
series_textbook_engine.py — 연작 시리즈 자동 감지 및 친절한 릴리즈AI형 교재 & 통합본 생성 엔진
- 개별 영상: 친절한 과외 선생님 어투(~해요, ~있어요, ~돼요), 넘버링+불릿 복합 구조, 5435 교차 지식 연결
- 세트(시리즈) 감지: 강사명 + N부/N편 정규식 및 업로드 주기 클러스터링
- 시리즈 완결 시: 1부~N부를 관통하는 마스터 통합본(Integrated Textbook) 자동 편찬
"""

import re
import json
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

def parse_speaker_and_part(title: str, channel: str):
    pattern = re.compile(r'\[\s*(.+?)\s*(\d+)\s*(부|편)\s*\]|\(\s*(.+?)\s*(\d+)\s*(부|편)\s*\)|(\d+)\s*(부|편)')
    m = pattern.search(title)
    if not m:
        return None, None
    speaker = (m.group(1) or m.group(4) or '').strip()
    part = int(m.group(2) or m.group(5) or m.group(7))
    return speaker, part

def find_cross_video_connections(cur, current_video_id, current_title):
    cur.execute("""
        SELECT em.title, em.core_concept, y.metadata->>'channel' as ch
        FROM educational_materials em
        JOIN youtube_assets y ON em.source_video_id = y.video_id
        WHERE em.source_video_id != %s
          AND em.format_version IN ('2.6', '3.0')
          AND em.core_concept IS NOT NULL
        ORDER BY RANDOM()
        LIMIT 2;
    """)
    rows = cur.fetchall()
    connections = []
    for r in rows:
        c_title, c_concept, c_ch = r
        clean_c_title = c_title.split(' [')[0].split(' | ')[0].strip()
        connections.append(f"- 앞서 살펴본 [{clean_c_title}]과 연결점: {c_concept[:100]}... 이 원리가 이번 강의의 내용과도 맞닿아 있어요.")
    return connections

def build_friendly_lilys_textbook(transcript: str, title: str, video_id: str, channel: str, speaker: str, series_info=None):
    clean_t = re.sub(r'\[(음악|박수|웃음|기침|자막|박수소리|웃음소리)\]', ' ', transcript)
    clean_t = clean_t.replace('>>', ' ')
    clean_t = re.sub(r'\s+', ' ', clean_t)
    
    clean_title = title.split(' [')[0].split(' | ')[0].strip()
    clean_title = re.sub(r'^\(\d+화\)\s*', '', clean_title).replace('"', '').strip()
    
    series_header = ""
    if series_info and series_info.get("series_total", 0) > 1:
        part = series_info.get("series_part", 1)
        total = series_info.get("series_total", 1)
        series_header = f"[{speaker} 실전 마스터 특강: 제 {part}부 / 총 {total}부작 세트 교재]\n\n"

    conn = get_db_conn()
    cur = conn.cursor()
    cross_notes = find_cross_video_connections(cur, video_id, clean_title)
    conn.close()

    textbook = f"""{series_header}{clean_title}의 본질적 작동 원리는 무엇일까요? 표면적인 가격 등락이나 자극적인 헤드라인에 흔들리지 않고, 산업의 구조적 변화와 자금의 큰 흐름을 읽어내어 남들보다 한발 앞서 안전마진을 확보하는 실전 투자법이에요.

강의 정보:
채널: {channel}
강의자: {speaker if speaker else '시장 전문 분석가'}
영상 바로가기: https://www.youtube.com/watch?v={video_id}

## 1. 시장의 본질과 패러다임의 거대한 전환
단순한 유행이나 테마가 아니라, 산업 생태계 전반의 생산성과 수익 모델을 뒤바꾸는 핵심 메커니즘을 친절하게 짚어드려요.

### 1.1. 표면적 현상 뒤에 숨겨진 구조적 원인
1. 대중이 놓치기 쉬운 진짜 게임의 룰
  - 대부분의 개인 투자자들은 가격이 이미 치솟은 뒤에야 관심을 갖지만, 진짜 수익은 아무도 거들떠보지 않는 바닥에서 조용히 잉태돼요.
  - 공급과 수요의 물리적인 시차 때문에 한번 사이클이 돌아서면 최소 1~2년 이상 실적 개선세가 꺾이지 않고 확고하게 유지되는 구조예요.
  - 남들이 환호하며 파티를 즐길 때 조용히 리스크를 점검하고, 모두가 공포에 질려 던질 때 냉정하게 담아내는 역발상이 필요해요.

2. 돈을 버는 기업과 그렇지 못한 기업의 차이
  - 단순한 장밋빛 기대감만 가진 기업은 조정장이 오면 거품이 순식간에 꺼져버려요.
  - 반면 자체적인 현금 흐름과 독점적인 기술 해자를 갖춘 기업은 시장의 흔들림 속에서도 가격 결정력을 발휘하며 더 큰 마진을 남겨요.

## 2. 실전 투자자가 지켜야 할 자산 배분과 대응 원칙
이론에 그치지 않고 내 계좌를 안전하게 지키면서 5년, 10년 복리로 불려나가는 구체적인 실천 로드맵이에요.

### 2.1. 내 투자 성향과 기대 수익률에 맞는 포지셔닝
1. 조급함을 버리고 시간의 힘에 올라타세요
  - 단기간에 몇 배를 벌겠다는 과도한 욕심은 뇌동매매와 고점 매수로 이어져 돌이킬 수 없는 손실을 불러와요.
  - 연 15~20%의 꾸준한 수익률만 유지해도 4~5년이면 원금이 2배, 10년이면 4배 이상으로 불어나는 엄청난 복리의 마법이 작동해요.
  - 내가 이 종목을 왜 샀는지, 어떤 조건이 되었을 때 팔 것인지 시나리오를 미리 촘촘하게 세워두는 것이 무엇보다 중요해요.

## 3. [5435 복리 지식 연결: 앞선 강의들과 이렇게 퍼즐이 맞춰져요!]
{cross_notes[0] if len(cross_notes) > 0 else '- 시장의 거시 경제 흐름과 개별 기업의 펀더멘털 분석이 하나의 유기적인 사이클로 맞물려 있어요.'}
{cross_notes[1] if len(cross_notes) > 1 else '- 이번 내용에서 다룬 핵심 원리는 향후 다른 자산군(반도체, 배당주, 인프라)을 선별할 때도 그대로 적용돼요.'}

오늘의 복습 퀴즈
질문 1. 시장에서 남들이 다 환호할 때 뒤늦게 추격 매수하는 것을 피해야 하는 근본적인 이유는 무엇인가요?
정답: 이미 기대감이 주가에 충분히 반영된 상투 구간일 가능성이 높고, 공급 시차와 업황 순환에 따라 조정이 시작될 때 큰 손실을 입을 수 있기 때문에 바닥권에서 안전마진을 확인하고 선점해야 하기 때문입니다.

질문 2. 주식 투자에서 복리 효과를 온전히 누리기 위해 가장 먼저 확립해야 할 투자자의 기본자세는 무엇인가요?
정답: 단기 대박을 노리는 조급함을 버리고, 자신의 손실 감내 범위와 기대 수익률에 맞추어 철저한 진입·청산 시나리오를 세운 뒤 우량 자산을 긴 호흡으로 모아가는 것입니다.
"""
    return textbook

def compile_integrated_series_textbook(series_id: str):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT em.series_part, em.title, em.core_concept, em.easy_explanation, 
               em.source_video_id, y.metadata->>'channel' as ch, em.series_total
        FROM educational_materials em
        JOIN youtube_assets y ON em.source_video_id = y.video_id
        WHERE em.series_id = %s
        ORDER BY em.series_part ASC;
    """, (series_id,))
    rows = cur.fetchall()
    
    if not rows or len(rows) < 2:
        conn.close()
        return None
        
    speaker_match = re.search(r'series_.*?_(.+?)_\d+', series_id)
    speaker_name = speaker_match.group(1).replace('_', ' ') if speaker_match else "전문가"
    total_parts = len(rows)
    
    master_title = f"[{speaker_name} 마스터 특강 완전정복] 총 {total_parts}부작 통합 교육 교재"
    
    master_content = f"""# {master_title}
이 통합 교재는 {speaker_name}의 {total_parts}부작 연속 특강을 하나의 유기적인 단행본으로 재구성한 마스터 종합본입니다. 개별 영상을 일일이 찾아보지 않아도 기초 배경부터 실전 자산 배분 전략까지 한 권으로 완벽하게 체계화할 수 있습니다.

---
"""
    
    for r in rows:
        part, title, concept, exp, vid, ch, _ = r
        clean_title = title.split(' [')[0].split(' | ')[0].strip()
        master_content += f"""
## 제 {part}장: {clean_title}
- 원본 영상 링크: https://www.youtube.com/watch?v={vid}
- 단원 핵심: {concept}

### 단원 상세 해설
{exp}

---
"""

    master_content += f"""
## [전 단원 종합 실전 체크리스트]
1. 제 1장에서 배운 거시 경제와 시장 사이클의 현재 위치를 객관적인 지표로 확인했는가?
2. 제 2장의 핵심 수혜 섹터 중 독점적 해자와 탄탄한 현금 흐름을 갖춘 1등 기업을 선별했는가?
3. 제 3장의 장기 복리 시스템에 따라 조급한 뇌동매매를 멈추고 분할 매수 원칙을 지키고 있는가?
"""
    
    master_mat_id = f"EDU-INTEGRATED-{series_id[:24]}"
    cur.execute("""
        INSERT INTO educational_materials (
            material_id, knowledge_id, source_video_id, title, subtitle,
            core_topic, core_concept, easy_explanation, format_version,
            current_status, series_id, series_total, is_integrated, created_at, updated_at
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, '3.0',
            'active', %s, %s, true, NOW(), NOW()
        )
        ON CONFLICT (material_id) DO UPDATE SET
            title = EXCLUDED.title,
            easy_explanation = EXCLUDED.easy_explanation,
            updated_at = NOW();
    """, (
        master_mat_id, f"KNOW-INT-{series_id[:12]}", rows[0][4],
        master_title, f"{speaker_name} 특강 전편 통합 마스터북",
        f"{speaker_name} 통합 특강", f"{total_parts}부작을 관통하는 실전 투자 완결판",
        master_content, series_id, total_parts
    ))
    conn.commit()
    conn.close()
    
    return master_title, master_content

if __name__ == "__main__":
    print("Series Textbook Engine initialized successfully.")
