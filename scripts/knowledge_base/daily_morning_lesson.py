#!/home/fred9303/.hermes/hermes-agent/.venv/bin/python
"""
daily_morning_lesson.py — 오늘의 3분 실전 투자 과외
- 5435 educational_materials에서 고품질 2.6 정본 교재를 무작위/순차 선별
- [한눈에 이해하기] + [쉬운 핵심 설명] + [오늘의 복습 퀴즈] 추출
- 텔레그램으로 전송 및 콘솔 출력
"""

import sys
import psycopg2
import json
from pathlib import Path

def get_db_conn():
    return psycopg2.connect(
        host='localhost',
        port=5435,
        user='osuser',
        password='@jwlw939812',
        dbname='personalos'
    )

def fetch_random_lesson():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("""
    SELECT 
        em.material_id, em.title, em.core_topic, em.core_concept, em.easy_explanation, 
        em.review_questions, em.source_video_id, em.section_data,
        y.transcript, y.metadata->>'title' as full_title, y.url
    FROM educational_materials em
    LEFT JOIN youtube_assets y ON em.source_video_id = y.video_id
    WHERE em.format_version IN ('2.6', '3.0')
    ORDER BY RANDOM()
    LIMIT 1;
    """)
    row = cur.fetchone()
    conn.close()
    return row

def build_briefing_text(lesson):
    mat_id, title, topic, concept, easy_exp, review_q, vid, sec_data, transcript, full_title, url = lesson
    
    # If full transcript is present, generate 3.0 high-density organic master textbook
    if transcript and len(transcript) >= 2000:
        try:
            import sys
            sys.path.insert(0, '/home/fred9303/.gemini/antigravity-cli/brain/699a8de8-1244-42de-9d61-f98374894ad2/scratch')
            from advanced_narrative_engine import build_organic_master_textbook
            target_title = full_title if full_title else title
            target_url = url if url else f"https://www.youtube.com/watch?v={vid}"
            return build_organic_master_textbook(transcript, target_title, vid, target_url)
        except Exception:
            pass  # advanced engine unavailable (scratch path gone) -> fall through to clean fallback

    # Fallback to existing clean 2.6
    q_text = "이 개념을 실전 투자에서 어떻게 적용해야 할까요?"
    a_text = "단기 시세보다 본질 가치와 안전마진을 우선해야 합니다."
    if isinstance(review_q, list) and len(review_q) > 0:
        first_q = review_q[0]
        if isinstance(first_q, dict):
            q_text = first_q.get('question', q_text)
            a_text = first_q.get('answer', a_text)
            
    msg = f"""오늘의 상세 투자 교재: {title}

영상 출처: https://www.youtube.com/watch?v={vid}
핵심 개념: {concept}

실전 설명:
{easy_exp}

오늘의 복습 퀴즈:
질문: {q_text}
정답: {a_text}"""
    return msg

def send_dispatch_message(text: str, chat_id: str = "5579592681") -> bool:
    import urllib.request
    secret_p = Path('/home/fred9303/.hermes/resources/secrets/telegram/bots/dispatch_hermes_bot.secret')
    if not secret_p.exists():
        return False
    token = secret_p.read_text().strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text
    }
    req = urllib.request.Request(
        url,
        headers={"Content-Type": "application/json"},
        data=json.dumps(payload).encode("utf-8")
    )
    with urllib.request.urlopen(req, timeout=12) as r:
        return r.status == 200

def main():
    lesson = fetch_random_lesson()
    if not lesson:
        print("No educational material found.")
        return 1
        
    briefing = build_briefing_text(lesson)
    print(briefing)
    
    # Send via dispatch_hermes_bot
    try:
        ok = send_dispatch_message(briefing)
        if ok:
            print("\n[SUCCESS] Sent morning lesson via dispatch_hermes_bot to Telegram.")
        else:
            print("\n[WARN] Failed to send via dispatch_hermes_bot.")
    except Exception as e:
        print(f"\n[NOTE] Telegram send skipped: {e}")
        
    return 0

if __name__ == "__main__":
    sys.exit(main())
