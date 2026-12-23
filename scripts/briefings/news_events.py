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

NEWS_DB = Path("/home/fred9303/.hermes/services/bot/data/news.json")
LESSONS_DIR = Path(__file__).resolve().parent / "investment_decisions" / "lessons"
LESSONS_DIR.mkdir(parents=True, exist_ok=True)


def _load_news() -> list[dict]:
    if not NEWS_DB.exists():
        return []
    try:
        data = json.loads(NEWS_DB.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_lesson(lesson_id: str, content: dict) -> None:
    try:
        path = LESSONS_DIR / f"{lesson_id}.json"
        path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[news_events] lesson save skipped: {e}")


def _group_by_sector(items: list[dict]) -> dict[str, list[dict]]:
    sectors: dict[str, list[dict]] = {}
    for item in items:
        tag = (item.get("tag") or "general").strip()
        sectors.setdefault(tag, []).append(item)
    return sectors


def _affected_assets(title: str, summary: str) -> list[str]:
    text = f"{title} {summary}".lower()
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
    summary = (item.get("summary") or "").strip()
    title = (item.get("title") or "").strip()
    sentiment = (item.get("sentiment") or "neutral").strip().lower()
    if not summary:
        return None
    if sentiment == "positive":
        return f"'{title}' — 낙관적 뉴스가 나왔을 때는 밸류에이션 부담을 먼저 확인하는 습관이 필요합니다."
    elif sentiment == "negative":
        return f"'{title}' — 약세 뉴스가 나왔을 때는 레버리지 ETF의 신규 진입 기준을 한 단계 높이는 게 안전합니다."
    return None


def fetch_news_context(symbol=None):
    items = _load_news()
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

    sentiment_scores = {"positive": 1, "neutral": 0, "negative": -1}
    score = 0
    lessons = []
    sector_impacts = []
    affected_assets: list[str] = []
    summaries = []

    for item in items[:10]:
        s = (item.get("sentiment") or "neutral").strip().lower()
        score += sentiment_scores.get(s, 0) * 10
        title = (item.get("title") or "").strip()
        summary = (item.get("summary") or "").strip()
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
            s_score += sentiment_scores.get((it.get("sentiment") or "neutral").strip().lower(), 0) * 10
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
            "channels": list({item.get("channel") or item.get("source") for item in items if item.get("channel") or item.get("source")}),
        })
        for item in items:
            ch = item.get("channel") or item.get("source")
            if ch:
                try:
                    record_channel_learning(ch, {
                        "category": item.get("tag") or "general",
                        "prediction": item.get("title"),
                        "result": "",
                        "accuracy": None,
                        "lesson": _extract_lesson(item),
                        "confidence": None,
                    })
                except Exception:
                    pass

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


if __name__ == "__main__":
    ctx = fetch_news_context()
    print(json.dumps(ctx, ensure_ascii=False, indent=2))
