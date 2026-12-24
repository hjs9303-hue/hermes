#!/usr/bin/env python3
"""
scripts/news_impact_alerter.py
목적: 수집된 뉴스(구글 뉴스 및 텔레그램 뉴스) 중 보유·관심 종목(TQQQ, SOXL, 엔비디아, 반도체 등)에 대한
      중대 충격(급락, 폭락, 규제, 실적 서프라이즈, 금리 쇼크 등)이 감지되면 텔레그램으로 즉시 알림 발송.
단일 책임: 중요 뉴스 충격 감지 및 1줄 속보 전송 (중복 발송 방지 상태 파일 기록)
"""
import os
import sys
import json
import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import psycopg2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("NewsImpactAlerter")

HERMES_HOME = Path("/home/fred9303/.hermes")
ALERT_SCRIPT = HERMES_HOME / "scripts" / "send_telegram_alert.py"
STATE_FILE = HERMES_HOME / "runtime" / "state" / "news_impact_alerted_ids.json"

# 고충격 판별 정규식 (호재/악재 급변동 및 정책 충격)
IMPACT_PATTERN = r"(급락|폭락|급등|반등|규제|제재|쇼크|실적|서프라이즈|어닝|금리 인상|금리 인하|파산|수사)"
TARGET_KEYWORDS = ["TQQQ", "SOXL", "엔비디아", "NVDA", "반도체", "나스닥", "비트코인", "BTC", "달러", "금리"]

def load_db_env() -> dict:
    env = {}
    env_path = HERMES_HOME / "runtime" / "config" / "db5434.env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k] = v
    return env

def load_alerted_ids() -> set[int]:
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            return set(data)
        except Exception:
            return set()
    return set()

def save_alerted_ids(ids: set[int]):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    # 최근 1000개만 보존
    sorted_ids = sorted(list(ids))[-1000:]
    STATE_FILE.write_text(json.dumps(sorted_ids), encoding="utf-8")

def check_and_alert() -> int:
    env = load_db_env()
    conn = psycopg2.connect(
        host=env.get("DB_HOST", "127.0.0.1"),
        port=env.get("DB_PORT", "5434"),
        dbname=env.get("DB_NAME", "hermes"),
        user=env.get("DB_USER", "hermes"),
        password=env.get("DB_PASSWORD", "")
    )
    
    alerted_ids = load_alerted_ids()
    newly_alerted = 0
    
    try:
        with conn.cursor() as cur:
            # 최근 2시간 이내에 생성된 이벤트 중 키워드와 매칭되는 대상 조회
            cur.execute("""
                SELECT e.id, e.summary, rn.title, rn.source_type, rn.url, e.timestamp
                FROM events e
                JOIN raw_news rn ON rn.id::text = e.source_id
                WHERE e.timestamp >= NOW() - INTERVAL '2 HOURS'
                  AND (e.summary ~* %s OR rn.title ~* %s)
                ORDER BY e.id ASC
                LIMIT 20;
            """, (IMPACT_PATTERN, IMPACT_PATTERN))
            
            rows = cur.fetchall()
            for row in rows:
                event_id, summary, title, source_type, url, ts = row
                if event_id in alerted_ids:
                    continue
                
                # 타깃 종목/키워드 포함 여부 확인
                matched_kws = [kw for kw in TARGET_KEYWORDS if kw.lower() in summary.lower() or kw.lower() in title.lower()]
                if not matched_kws:
                    alerted_ids.add(event_id)
                    continue

                # 차트/전략 연동용 대표 티커 결정
                primary_kw = matched_kws[0]
                ticker_cmd = "/chart NVDA" if primary_kw in ["엔비디아", "NVDA"] else f"/chart {primary_kw}"
                strategy_cmd = "/strategy NVDA" if primary_kw in ["엔비디아", "NVDA"] else f"/strategy {primary_kw}"
                
                # 텔레그램 속보 메시지 생성
                import html
                source_label = "구글외신" if source_type == "google_news" else "속보"
                link_text = f"\n🔗 <a href='{html.escape(url)}'>원문 기사 보기</a>" if url and url.startswith("http") else ""
                safe_summary = html.escape(html.unescape(summary), quote=False)
                safe_title = html.escape(html.unescape(title[:90]), quote=False)
                
                msg = (
                    f"🚨 <b>[Hermes 종목 뉴스 속보 · {source_label}]</b>\n\n"
                    f"• <b>핵심 요약:</b> {safe_summary}\n"
                    f"• <b>기사 제목:</b> {safe_title}"
                    f"{link_text}\n\n"
                    f"💡 <i>상세 분석: <code>{ticker_cmd}</code> | 매매 타점: <code>{strategy_cmd}</code></i>"
                )
                
                # Telegram 알림 전송
                try:
                    subprocess.run(
                        [sys.executable, str(ALERT_SCRIPT), msg],
                        capture_output=True, text=True, timeout=15
                    )
                    logger.info(f"Alert sent for event_id={event_id}: {title[:40]}")
                    newly_alerted += 1
                except Exception as e:
                    logger.error(f"Failed to send alert for event_id={event_id}: {e}")
                
                alerted_ids.add(event_id)
                # 1회 실행당 최대 2건까지만 발송하여 알림 폭탄 방지
                if newly_alerted >= 2:
                    break
                    
        save_alerted_ids(alerted_ids)
    finally:
        conn.close()
        
    logger.info(f"News impact check completed: {newly_alerted} alerts sent.")
    return newly_alerted

if __name__ == "__main__":
    count = check_and_alert()
    print(f"DONE: {count} alerts")
