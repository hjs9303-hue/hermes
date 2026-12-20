#!/usr/bin/env python3
"""
news_events.py — Daily Investment Intelligence 변환기

기존 Telegram 뉴스 DB를 읽어 Decision Integrator가 쓸 수 있는
시장 영향, 섹터 영향, 투자 교훈 형태로 정제한다.
"""
from __future__ import annotations
import sys

import json
import os
import sys
from datetime import datetime
from pathlib import Path

try:
    from scripts.investment_knowledge_core import record_channel_learning
except Exception:
    record_channel_learning = None

NEWS_DB = Path("/home/fred9303/.hermes/services/bot/data/news.json")
USE_DB = bool(os.getenv("DATABASE_URL"))
LESSONS_DIR = Path(__file__).resolve().parent / "investment_decisions" / "lessons"


def _load_news() -> list[dict]:
    # 자료 없음·깨짐을 빈 목록으로 숨기지 않는다. 호출 쪽이 error로 구분한다.
    if not NEWS_DB.exists():
        raise FileNotFoundError(f"뉴스 자료 없음: {NEWS_DB}")
    data = json.loads(NEWS_DB.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("뉴스 자료가 목록이 아님")
    if any(not isinstance(item, dict) for item in data):
        raise ValueError("뉴스 자료 항목이 객체가 아님")
    return data


def _save_lesson(lesson_id: str, content: dict) -> None:
    try:
        # 261220-1840B: 폴더는 실제로 저장할 때만 만든다 (불러오기·도움말 부작용 금지)
        LESSONS_DIR.mkdir(parents=True, exist_ok=True)
        path = LESSONS_DIR / f"{lesson_id}.json"
        path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[news_events] lesson save skipped: {e}")


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _group_by_sector(items: list[dict]) -> dict[str, list[dict]]:
    sectors: dict[str, list[dict]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        tag = _text(item.get("tag")) or "general"
        sectors.setdefault(tag, []).append(item)
    return sectors


def _affected_assets(title, summary) -> list[str]:
    text = f"{_text(title)} {_text(summary)}".lower()
    mapping = {
        "TQQQ": ["tqqq", "나스닥 3배", " leveraged nasdaq"],
        "SOXL": ["soxl", "반도체 3배", "semiconductor"],
        "QLD": ["qld", "나스닥 2배"],
        "SSO": ["sso", "s&p 2배", "s&p500"],
        "QQQ": ["qqq", "나스닥"],
        "NVDA": ["nvda", "엔비디아"],
        "AMD": ["amd"],
        "TSLA": ["tesla", "테슬라"],
        "AAPL": ["apple", "애플"],
    }
    hits = []
    for symbol, keywords in mapping.items():
        if any(k in text for k in keywords):
            hits.append(symbol)
    return hits[:5]


def _extract_lesson(item: dict) -> str | None:
    if not isinstance(item, dict):  # 261220-1855B
        return None
    summary = _text(item.get("summary"))
    title = _text(item.get("title"))
    sentiment = (_text(item.get("sentiment")) or "neutral").lower()
    if not summary:
        return None
    if sentiment == "positive":
        return f"'{title}' — 낙관적 뉴스가 나왔을 때는 밸류에이션 부담을 먼저 확인하는 습관이 필요합니다."
    elif sentiment == "negative":
        return f"'{title}' — 약세 뉴스가 나왔을 때는 레버리지 ETF의 신규 진입 기준을 한 단계 높이는 게 안전합니다."
    return None


def _fetch_news_from_db(symbol=None):
    """5434 raw_news에서 최근 뉴스를 읽어 fetch_news_context 입력 형태로 변환."""
    from sqlalchemy import create_engine, text
    from libs.core.db_config import get_operational_database_url  # noqa: E402
    db_url = os.getenv("DATABASE_URL", get_operational_database_url())
    engine = create_engine(db_url, pool_pre_ping=True)
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT title, body, source_type, created_at
                FROM raw_news
                WHERE title IS NOT NULL AND body IS NOT NULL
                ORDER BY created_at DESC
                LIMIT 50
            """)
        ).fetchall()
    items = []
    for row in rows:
        title = _text(row.title)
        body = _text(row.body)
        items.append({
            "title": title,
            "summary": body[:200],
            "sentiment": "neutral",
            "tag": "general",
            "source": _text(row.source_type),
            "channel": _text(row.source_type),
        })
    symbol = _text(symbol)
    if symbol:
        items = [it for it in items if (symbol in _text(it.get("title"))) or (symbol in _text(it.get("summary")))]
    return items


def _build_news_context(items):
    sentiment_scores = {"positive": 1, "neutral": 0, "negative": -1}
    score = 0
    lessons = []
    sector_impacts = []
    affected_assets = []
    summaries = []

    items = [it for it in items if isinstance(it, dict)] if isinstance(items, list) else []  # 261220-1855B
    for item in items[:10]:
        s = (_text(item.get("sentiment")) or "neutral").lower()
        score += sentiment_scores.get(s, 0) * 10
        title = _text(item.get("title"))
        summary = _text(item.get("summary"))
        if title:
            summaries.append(title)
        assets = _affected_assets(title, summary)
        affected_assets.extend(assets)
        lesson = _extract_lesson(item)
        if lesson:
            lessons.append(lesson)

    score = max(-50, min(50, score))
    affected_assets = list(dict.fromkeys(affected_assets))[:5]

    sectors = _group_by_sector(items)
    for sector, sector_items in sectors.items():
        s_score = 0
        for it in sector_items:
            s_score += sentiment_scores.get((_text(it.get("sentiment")) or "neutral").lower(), 0) * 10
        label = "긍정" if s_score > 0 else "부정" if s_score < 0 else "중립"
        sector_impacts.append({
            "sector": sector,
            "score": max(-50, min(50, s_score)),
            "label": label,
            "count": len(sector_items),
        })

    if lessons:
        _save_lesson(f"INV-LESSON-{datetime.now().strftime('%Y%m%d')}-001", {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "lessons": lessons[:3],
            "source": "news_events",
            # 261220-1840B: 깨진 채널값(목록 등)에 set이 죽지 않게 문자열만 모은다
            "channels": list({_text(item.get("channel")) or _text(item.get("source")) for item in items
                              if _text(item.get("channel")) or _text(item.get("source"))}),
        })
        for item in items:
            ch = _text(item.get("channel")) or _text(item.get("source"))
            if ch and record_channel_learning is not None:
                try:
                    record_channel_learning(ch, {
                        "category": _text(item.get("tag")) or "general",
                        "prediction": _text(item.get("title")) or None,
                        "result": "",
                        "accuracy": None,
                        "lesson": _extract_lesson(item),
                        "confidence": 0.5,
                    })
                except Exception as e:
                    print(f"[news_events] channel learning skipped: {e}")

    direction = "positive" if score >= 10 else "negative" if score <= -10 else "neutral"
    return {
        "impact_score": score,
        "direction": direction,
        "confidence": min(100, len(items) * 15),
        "market_impact": round(score / 100, 2),
        "sector_impacts": sector_impacts[:5],
        "affected_assets": affected_assets,
        "daily_summary": " / ".join(summaries[:3]) if summaries else "최근 뉴스 없음",
        "lessons": lessons[:3],
    }


def fetch_news_context(symbol=None):
    try:
        items = _fetch_news_from_db(symbol) if USE_DB else _load_news()
    except Exception as e:
        return {
            "impact_score": 0,
            "direction": "neutral",
            "confidence": 0,
            "market_impact": 0.0,
            "sector_impacts": [],
            "affected_assets": [],
            "daily_summary": "뉴스 자료를 읽지 못했어요",
            "lessons": [],
            "error": str(e),
        }
    if not items:
        return {
            "impact_score": 0,
            "direction": "neutral",
            "confidence": 0,
            "market_impact": 0.0,
            "sector_impacts": [],
            "affected_assets": [],
            "daily_summary": "최근 뉴스 없음",
            "lessons": [],
        }
    return _build_news_context(items)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1] in ("-h", "--help") and len(sys.argv) == 2:
            print(__doc__)
            raise SystemExit(0)
        print(f"모르는 인자: {' '.join(sys.argv[1:])}", file=sys.stderr)
        raise SystemExit(2)
    ctx = fetch_news_context()
    print(json.dumps(ctx, ensure_ascii=False, indent=2))
    raise SystemExit(1 if ctx.get("error") else 0)
