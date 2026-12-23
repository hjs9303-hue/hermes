#!/usr/bin/env python3
"""
daily_news_briefing.py — 전날 수집 뉴스 상세 브리핑
"""
import os
import sys
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

HERMES_HOME = Path("/home/fred9303/.hermes")
PYTHON = sys.executable

# 운영DB(5434 hermes) + 지식정본(5435 personalos) — canonical loader 사용
try:
    from libs.core.db_config import get_operational_db_config, get_knowledge_db_config
    _D4 = get_operational_db_config()
    _D5 = get_knowledge_db_config()
    D4 = f"postgresql://{_D4['user']}:{_D4['password']}@{_D4['host']}:{_D4['port']}/{_D4['dbname']}"
    D5 = f"postgresql://{_D5['user']}:{_D5['password']}@{_D5['host']}:{_D5['port']}/{_D5['dbname']}"
except Exception:
    # fallback: 환경변수 직접 사용
    DB_PASSWORD = os.environ.get("DB_PASSWORD")
    if not DB_PASSWORD:
        env_path = HERMES_HOME / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith("DB_PASSWORD="):
                    DB_PASSWORD = line.split("=", 1)[1]
                    break
    if not DB_PASSWORD:
        print("DB_PASSWORD 누락", flush=True)
        sys.exit(1)
    D4 = f"postgresql://hermes:{DB_PASSWORD}@localhost:5434/hermes"
    D5 = f"postgresql://osuser:{DB_PASSWORD}@localhost:5435/personalos"

# 전날 날짜
TARGET = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


def run_sql(dsn: str, sql: str):
    p = subprocess.run(
        ["psql", "-At", "-F", "\t", "-c", sql],
        env={**os.environ, "DATABASE_URL": dsn},
        capture_output=True,
        text=True,
     timeout=60)
    return p.stdout.strip(), p.stderr.strip(), p.returncode


# [DEDUP R5 2026-12-23] old shadowed fetch_5435 (active def is L90):
# def fetch_5435():
#     raw_sql = f"SELECT id, title, body, source_type, collected_at FROM raw_news WHERE DATE(collected_at) = '{TARGET}' ORDER BY id"
#     ev_sql = f"SELECT e.id, e.summary, e.primary_tickers, e.sentiment, e.market_impact FROM events e WHERE DATE(e.timestamp) = '{TARGET}' ORDER BY e.id"
#     r1, _, _ = run_sql(D4, raw_sql)
#     r2, _, _ = run_sql(D4, ev_sql)
#     raw = []
#     for line in r1.splitlines():
#         if not line:
#             continue
#         p = line.split("\t")
#         if len(p) >= 5:
#             raw.append(
#                 {
#                     "id": p[0],
#                     "title": p[1],
#                     "body": p[2],
#                     "source_type": p[3],
#                     "collected_at": p[4],
#                 }
#             )
#     events = []
#     for line in r2.splitlines():
#         if not line:
#             continue
#         p = line.split("\t")
#         if len(p) >= 6:
#             events.append(
#                 {
#                     "id": p[0],
#                     "summary": p[1],
#                     "primary_tickers": p[2],
#                     "sentiment": p[3],
#                     "market_impact": p[4],
#                 }
#             )
#     return raw, events


def fetch_5435():
    from libs.core.ssot_loader import get_ssot_loader
    ssot = get_ssot_loader()
    canonical_news = next(iter(ssot.get_canonical_source_types() & {'news'})) if ssot.get_canonical_source_types() & {'news'} else 'news'
    
    sql = "SELECT concept_id, name, quality FROM concepts WHERE source_type=%s AND created_at >= %s ORDER BY created_at"
    params = [canonical_news, f"{TARGET} 00:00:00"]
    r, _, _ = run_sql(D5, sql)
    out = []
    for line in r.splitlines():
        if not line:
            continue
        p = line.split("\t")
        if len(p) >= 3:
            out.append({"concept_id": p[0], "name": p[1], "quality": p[2]})
    return out


def category_of(title: str, body: str):
    text = f"{title} {body}".lower()
    if any(k in text for k in ["fed", "금리", "채권", "tga", "국채", "인플레이션", " Powell"]):
        return "거시경제"
    if any(k in text for k in ["btc", "비트코인", "이더", "코인", "암호", "stablecoin"]):
        return "암호화폐"
    if any(k in text for k in ["전력", "원전", "에너지", "광물", "구리", "lme"]):
        return "원자재/에너지"
    if any(k in text for k in ["지진", "미국", "중국", "러시아", "일본", "캐나다", "이란", "유럽"]):
        return "지정학"
    if any(k in text for k in ["삼성", "현대", "포스코", "nvidia", "ibm", "ubs"]):
        return "기업"
    return "기타"


def build_briefing(raw, events, concepts):
    lines = []
    lines.append(f"📰 뉴스 브리핑 ({TARGET})")
    lines.append(f"총 {len(raw)}건 수집 / 이벤트 {len(events)}건 / 5435 뉴스 컨셉 {len(concepts)}건")
    lines.append("")

    ev_map = {e["id"]: e for e in events}
    concept_ids = {c["concept_id"] for c in concepts}

    # 카테고리별 분류
    cats = {}
    for item in raw:
        cat = category_of(item["title"], item["body"])
        cats.setdefault(cat, []).append(item)

    lines.append("## 카테고리별")
    for cat, items in cats.items():
        lines.append(f"- {cat}: {len(items)}건")
    lines.append("")

    # 상위 영향
    lines.append("## 주요 뉴스")
    shown = 0
    for item in raw[:20]:
        ev = None
        for e in events:
            if e["id"] == item["id"] or item["id"] in e.get("summary", ""):
                ev = e
                break
        if not ev:
            ev = next(iter(ev_map.values())) if shown < 8 else None
        lines.append(f"### {item['title'][:80]}")
        lines.append(f"- 요약: {(ev or {}).get('summary', item['body'][:120])}")
        if ev:
            lines.append(f"- 자산: {ev.get('primary_tickers', '')}")
            lines.append(f"- 감성/시장영향: {ev.get('sentiment', '')} / {ev.get('market_impact', '')}")
        linked = False
        for c in concepts:
            if item["id"] in c.get("name", "") or str(item["id"]) in c.get("name", ""):
                lines.append(f"- 5435: {c['concept_id']}")
                linked = True
                break
        if not linked:
            lines.append("- 5435: 신규")
        lines.append("")
        shown += 1
        if shown >= 20:
            break
    return "\n".join(lines)


def send(text: str):
    sys.path.insert(0, str(HERMES_HOME / "scripts"))
    try:
        from telegram_sender import apply_korean_output, send_message  # type: ignore

        text = apply_korean_output(text)
        send_message(text)
    except Exception as e:
        print(f"전송 실패: {e}", flush=True)
        sys.exit(1)


def main():
    raw, events = fetch_operational_news()  # 운영 DB 5434 hermes
    concepts = fetch_5435()
    briefing = build_briefing(raw, events, concepts)
    send(briefing)
    print("OK", flush=True)


if __name__ == "__main__":
    main()
