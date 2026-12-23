#!/usr/bin/env python3
"""
nvidia_real_textbook_builder.py — 로컬 NVIDIA LLM을 전면 활용한 진짜 3.0 실전 과외 교재 생성기
- google/diffusiongemma-26b-a4b-it (지연 1.8초) 초고속 프록시 연동
- 영상 자막의 알짜배기 5,000자를 직접 LLM에 전달하여 고유명사, 숫자, 현실 비유, 핵심 인과를 완벽 추출
- [핵심 한 줄 요약] + [1. 왜 지금 이 현상에 주목해야 할까요?] + [2. 이해를 돕는 실전 비유와 메커니즘] + [3. 내 계좌를 지키는 실전 행동 요령] + [1분 복습 퀴즈 2문항]
- 특수 서식(###, **) 완전 배제, 친절한 구어체(~해요, ~있어요) 유지
"""

import urllib.request
import json
import re
import time
import psycopg2

def get_db_conn():
    return psycopg2.connect(
        host='localhost',
        port=5435,
        user='osuser',
        password='@jwlw939812',
        dbname='personalos'
    )

def clean_transcript(transcript: str) -> str:
    t = re.sub(r'\[(음악|박수|웃음|기침|자막|박수소리|웃음소리)\]', ' ', transcript)
    t = t.replace('>>', ' ')
    t = re.sub(r'\s+', ' ', t)
    return t.strip()

def call_nvidia(prompt: str, system_msg: str, max_tokens=700) -> str:
    payload = {
        "model": "google/diffusiongemma-26b-a4b-it",
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt}
        ],
        "max_tokens": max_tokens,
        "temperature": 0.2
    }
    req = urllib.request.Request(
        "http://localhost:18081/v1/chat/completions",
        headers={"Content-Type": "application/json", "X-Hermes-Agent": "nvidia_real_textbook_builder"},
        data=json.dumps(payload).encode("utf-8")
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        res = json.loads(resp.read().decode())
        content = res["choices"][0]["message"]["content"].strip()
        # Clean forbidden marks
        content = content.replace("###", "").replace("**", "")
        return content

def generate_v3_master_textbook(title: str, speaker: str, transcript: str, video_id: str, series_info: dict = None):
    c_trans = clean_transcript(transcript)
    trans_sample = c_trans[:6000] # Feed up to 6000 chars of actual spoken words
    
    clean_title = title.split(' [')[0].split(' | ')[0].strip()
    clean_title = re.sub(r'^\(\d+화\)\s*', '', clean_title).replace('"', '').strip()
    
    system_msg = (
        "당신은 대한민국 최고의 1:1 주식 투자 전문 과외 선생님입니다. "
        "학생이 영상을 안 봐도 모든 맥락을 완벽히 깨우칠 수 있도록, 친절하고 직관적인 구어체(~해요, ~있어요, ~돼요)로 가르칩니다. "
        "주의: 소제목 기호(###)와 볼드 강조용 별표(**)는 절대로 쓰지 마세요."
    )
    
    prompt = f"""다음 유튜브 강의 자막을 읽고, 초보 투자자가 3초 만에 무릎을 탁 칠 수 있는 고품질 실전 과외 교재를 작성해 주세요.

강의 제목: {clean_title}
강사: {speaker}
영상 자막 발췌:
{trans_sample}

작성해야 할 필수 구성 요소:
1. 핵심 한 줄 요약 (질문과 직관적인 해답을 2문장으로)
2. 본문 해설 (아래 3개 단락으로 각각 2~3개의 '- ' 불릿 포인트로 작성)
   1. 왜 지금 이 현상에 주목해야 할까요? (자막에 나오는 실제 고유명사, 수치, 시장 배경을 들어 설명)
   2. 이해를 돕는 실전 비유와 작동 메커니즘 (화자가 든 비유나 일상의 쉬운 비유를 활용해 왜 이런 일이 일어나는지 설명)
   3. 내 계좌를 지키는 실전 행동 요령 (지금 당장 투자자가 계좌에서 취해야 할 구체적 매매/대응 지침)
3. 오늘의 1분 복습 퀴즈
   Q1: (시장의 핵심 인과관계를 묻는 질문)
   정답: (친절하고 명쾌한 답)
   Q2: (투자자가 취해야 할 실전 대응을 묻는 질문)
   정답: (친절하고 명쾌한 답)
"""
    raw_response = call_nvidia(prompt, system_msg, max_tokens=900)
    
    # Parse series badge
    series_badge = ""
    s_tot = (series_info.get("series_total") or 0) if series_info else 0
    s_part = (series_info.get("series_part") or 1) if series_info else 1
    if s_tot > 1:
        series_badge = f"[{speaker} 실전 마스터 특강: 제 {s_part}부 / 총 {s_tot}부작 세트 교재]\n\n"

    final_text = f"{series_badge}{raw_response}"
    return final_text

if __name__ == "__main__":
    print("Testing NVIDIA master generator on 1 sample...")
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT y.title, y.transcript, y.video_id, em.material_id
        FROM educational_materials em
        JOIN youtube_assets y ON em.source_video_id = y.video_id
        WHERE em.material_id = 'EDU-K-ALLINONE-145';
    """)
    row = cur.fetchone()
    conn.close()
    
    t0 = time.time()
    res = generate_v3_master_textbook(row[0], "최재붕 교수", row[1], row[2])
    print(f"Generated in {time.time()-t0:.2f}s:\n")
    print(res)
