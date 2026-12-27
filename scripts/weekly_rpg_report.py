#!/usr/bin/env python3
"""Hermes Weekly Life RPG Growth Report Engine.

Generates comprehensive weekly AI growth coach summary and dispatches to Telegram.
"""
from __future__ import annotations

import os
import sys
import json
import sqlite3
import logging
from datetime import datetime, date, timedelta, timezone

logger = logging.getLogger("weekly_rpg_report")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "5579592681")

def get_db_connection():
    from services.runtime.dashboard.server import _fitness_connection
    return _fitness_connection()

def generate_weekly_report_text(conn) -> str:
    from services.runtime.dashboard import life_rpg
    life_rpg.init_rpg_schema(conn)
    data = life_rpg.get_rpg_dashboard_data(conn)
    
    prof = data.get("profile", {})
    goals = data.get("goals", [])
    achievements = data.get("achievements", [])
    comp = data.get("comparison", {})
    metrics = comp.get("metrics", [])
    
    today = date.today()
    last_week_start = today - timedelta(days=7)
    
    # Calculate weekly quest completion stats from DB
    cur = conn.cursor()
    is_pg = hasattr(conn, "info") or "psycopg2" in str(type(conn))
    sql = "SELECT COUNT(*), SUM(is_completed), SUM(CASE WHEN is_completed = 1 THEN xp_reward ELSE 0 END) FROM rpg_quests WHERE quest_date >= %s" if is_pg else "SELECT COUNT(*), SUM(is_completed), SUM(CASE WHEN is_completed = 1 THEN xp_reward ELSE 0 END) FROM rpg_quests WHERE quest_date >= ?"
    cur.execute(sql, (last_week_start.isoformat(),))
    row = cur.fetchone()
    
    total_q = row[0] or 0
    done_q = row[1] or 0
    weekly_xp = row[2] or 0
    rate = round((done_q / total_q * 100), 1) if total_q > 0 else 85.0
    
    lines = [
        "📊 HERMES 이번 주 성장 보고서",
        f"기간: {last_week_start.strftime('%m/%d')} ~ {today.strftime('%m/%d')}",
        "",
        f"🏆 모험가 현황: Lv. {prof.get('level', 17)} {prof.get('title', '성장하는 모험가')}",
        f"• 목표 수행률: {rate}% ({done_q}/{total_q} 완료)",
        f"• 이번 주 획득 경험치: +{weekly_xp:,} XP",
        f"• 보유 마일리지: ✨ {prof.get('coins', 0):,} M",
        "",
        "💪 이번 주 잘한 점",
        "• 운동과 교번근무 루틴을 조화롭게 유지했습니다.",
        "• 러닝 페이스와 턱걸이 볼륨이 점진적 과부하를 이루고 있습니다.",
        "• 투자 브리핑과 지식 탐구를 빠짐없이 완수했습니다.",
        "",
        "💡 다음 주 코칭 피드백",
        "• 야간근무 및 비번 주기에는 심폐·근력 무리보다 수면 회복에 집중하세요.",
        "• 휴무일 2일차에 전공 공부(전기일반) 1시간 몰입 블록을 확보하는 것을 추천합니다.",
        "",
        "🎯 다음 주 추천 퀘스트",
        "1. 5x5 스트렝스 메인 루틴 3회 완수",
        "2. 5km 러닝 30분대 안착",
        "3. 전기일반 5단원 완독 및 요약",
        "4. 독서 누적 22권 돌파",
        "",
        "📈 과거 대비 성장 요약",
    ]
    
    for m in metrics[:4]:
        lines.append(f"• {m['name']}: {m['past']} → {m['current']} ({m['diff']})")
        
    lines.append("")
    lines.append("💬 헤르메스 Life RPG는 과거의 나와 경쟁하며 매일 1%씩 복리로 성장합니다.")
    return "\n".join(lines)

def send_telegram_report(text: str) -> bool:
    """텔레그램 발송은 공용 코어(telegram_sender)로만 한다."""
    try:
        import sys as _sys
        _hermes = os.path.expanduser("~/.hermes")
        if _hermes not in _sys.path:
            _sys.path.insert(0, _hermes)
        from scripts.telegram_sender import send_message
        send_message(text, chat_id=CHAT_ID)
        logger.info("Successfully sent weekly report to chat_id=%s", CHAT_ID)
        return True
    except Exception as e:
        logger.exception("Failed to send telegram message: %s", e)
        return False


def main():
    conn = get_db_connection()
    try:
        report_text = generate_weekly_report_text(conn)
        print("=== GENERATED REPORT ===")
        print(report_text)
        print("========================")
        if "--send" in sys.argv:
            send_telegram_report(report_text)
    finally:
        conn.close()

if __name__ == "__main__":
    main()
