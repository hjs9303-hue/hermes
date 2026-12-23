#!/usr/bin/env python3
"""News intelligence extensions for the Telegram/news pipeline.

Five additive features:
  cluster    Merge repeated coverage into event clusters.
  digest     Write a compact daily trend report.
  sources    Track source quality and directional accuracy separately.
  watchlist  Generate a ticker/topic-specific report.
  feedback   Compare event direction with observed market movement.

Five additional features:
  search     Search the accumulated event memory with a natural-language query.
  conflicts  Detect opposing event directions around the same subject.
  graph      Build co-occurrence impact edges between tickers and event types.
  lifecycle  Track topic emergence, growth, peak, and decline.
  priority   Rank sources by confidence and topic novelty.

This module never changes raw_news or events. It only writes derived tables
and reports, so every operation is rerunnable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

HERMES_HOME = Path(os.getenv("HERMES_HOME", "/home/fred9303/.hermes"))
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_operational_db_config  # noqa: E402

STOPWORDS = {
    "about", "after", "against", "among", "and", "are", "been", "being",
    "but", "from", "has", "have", "into", "more", "news", "over", "said",
    "that", "the", "their", "this", "through", "with", "will", "관련", "대한",
    "및", "등", "전망", "발표", "예정", "것으로", "있다", "했다", "한다",
}


def db_engine():
    cfg = get_operational_db_config()
    from urllib.parse import quote_plus
    url = "postgresql://{user}:{password}@{host}:{port}/{dbname}".format(
        user=cfg["user"], password=quote_plus(cfg["password"]),
        host=cfg["host"], port=cfg["port"], dbname=cfg["dbname"],
    )
    return create_engine(url, pool_pre_ping=True)


def ensure_schema(conn):
    migration = (HERMES_HOME / "runtime/migrations/news_intelligence_v1.sql").read_text(encoding="utf-8")
    migration = "\n".join(line for line in migration.splitlines() if not line.lstrip().startswith("--"))
    # PostgreSQL driver handles the complete migration inside the caller's
    # transaction. Semicolon splitting would break future procedural SQL.
    conn.exec_driver_sql(migration)
    hardening = (HERMES_HOME / "runtime/migrations/news_hardening_v1.sql").read_text(encoding="utf-8")
    conn.exec_driver_sql(hardening)


def parse_json(value, default=None):
    if value is None:
        return default if default is not None else []
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default if default is not None else []


def tokens(summary: str) -> set[str]:
    # 261220-1910B: 문자열이 아니면 빈 토큰으로
    if not isinstance(summary, str):
        return set()
    words = re.findall(r"[A-Za-z][A-Za-z0-9.-]{1,}|[가-힣]{2,}", summary or "")
    return {w.lower() for w in words if w.lower() not in STOPWORDS}


def ticker_list(value) -> list[str]:
    # 261220-1910B: 문자열 티커를 글자별로 쪼개지 않고, 깨진 모양은 빈 목록으로
    parsed = parse_json(value)
    if isinstance(parsed, str):
        parsed = [parsed]
    elif isinstance(parsed, dict):
        parsed = list(parsed.keys())
    if not isinstance(parsed, (list, tuple, set)):
        return []
    return sorted({str(x).strip().upper() for x in parsed if isinstance(x, (str, int, float)) and str(x).strip()})


def similarity(a: dict, b: dict) -> float:
    # 261220-1910B: 깨진 이벤트 모양은 유사도 0으로
    if not isinstance(a, dict) or not isinstance(b, dict):
        return 0.0
    a_tokens = a.get("tokens") if isinstance(a.get("tokens"), (set, list, tuple)) else set()
    b_tokens = b.get("tokens") if isinstance(b.get("tokens"), (set, list, tuple)) else set()
    a_tokens, b_tokens = set(a_tokens), set(b_tokens)
    union = a_tokens | b_tokens
    overlap = len(a_tokens & b_tokens) / len(union) if union else 0.0
    a_tickers = a.get("tickers") if isinstance(a.get("tickers"), (set, list, tuple)) else []
    b_tickers = b.get("tickers") if isinstance(b.get("tickers"), (set, list, tuple)) else []
    same_ticker = bool(set(a_tickers) & set(b_tickers))
    same_type = a.get("event_type") == b.get("event_type") and a.get("event_type") not in (None, "UNKNOWN")
    try:
        hours = abs((a["timestamp"] - b["timestamp"]).total_seconds()) / 3600
    except Exception:
        hours = float("inf")
    if overlap >= 0.55:
        return overlap
    if same_ticker and same_type and hours <= 24 and overlap >= 0.18:
        return 0.6 + overlap / 10
    return overlap


def fetch_events(conn, days: int, limit: int) -> list[dict]:
    rows = conn.execute(text("""
        SELECT id, timestamp, summary, primary_tickers, event_type, source_type
        FROM events
        WHERE timestamp >= now() - (:days * interval '1 day')
        ORDER BY timestamp ASC
        LIMIT :limit
    """), {"days": days, "limit": limit}).mappings()
    result = []
    for row in rows:
        result.append({
            "id": int(row["id"]),
            "timestamp": row["timestamp"],
            "summary": row["summary"] or "",
            "tokens": tokens(row["summary"] or ""),
            "tickers": ticker_list(row["primary_tickers"]),
            "event_type": row["event_type"] or "UNKNOWN",
            "source_type": row["source_type"] or "unknown",
        })
    return result


def run_cluster(conn, days=7, limit=5000) -> dict:
    events = fetch_events(conn, days, limit)
    clusters: list[list[dict]] = []
    for event in events:
        best = None
        best_score = 0.0
        for idx, members in enumerate(clusters):
            score = max(similarity(event, member) for member in members[-25:])
            if score >= 0.55 and score > best_score:
                best, best_score = idx, score
        if best is None:
            clusters.append([event])
        else:
            clusters[best].append(event)

    for members in clusters:
        if not members:
            continue
        ticker_set = sorted({t for x in members for t in x["tickers"]})
        type_set = sorted({x["event_type"] for x in members})
        word_counts = Counter(w for x in members for w in x["tokens"])
        key_words = [w for w, _ in word_counts.most_common(8)]
        canonical_key = "|".join(ticker_set + type_set + key_words)
        if not canonical_key:
            canonical_key = members[0]["summary"][:120]
        cluster_id = "CL-" + hashlib.sha256(canonical_key.encode()).hexdigest()[:24]
        title = members[0]["summary"][:300] or "(제목 없음)"
        first_seen = min(x["timestamp"] for x in members)
        last_seen = max(x["timestamp"] for x in members)
        conn.execute(text("""
            INSERT INTO news_clusters
                (cluster_id, canonical_key, title, first_seen, last_seen,
                 event_count, tickers, event_types, updated_at)
            VALUES (:id, :key, :title, :first, :last, :count,
                    CAST(:tickers AS jsonb), CAST(:types AS jsonb), now())
            ON CONFLICT (cluster_id) DO UPDATE SET
                title=EXCLUDED.title, first_seen=EXCLUDED.first_seen,
                last_seen=EXCLUDED.last_seen, event_count=EXCLUDED.event_count,
                tickers=EXCLUDED.tickers, event_types=EXCLUDED.event_types,
                updated_at=now()
        """), {"id": cluster_id, "key": canonical_key, "title": title,
                "first": first_seen, "last": last_seen, "count": len(members),
                "tickers": json.dumps(ticker_set), "types": json.dumps(type_set)})
        for member in members:
            conn.execute(text("""
                INSERT INTO news_cluster_members (cluster_id, event_id)
                VALUES (:cluster, :event)
                ON CONFLICT (event_id) DO UPDATE SET cluster_id=EXCLUDED.cluster_id
            """), {"cluster": cluster_id, "event": member["id"]})
    return {"events": len(events), "clusters": len(clusters)}


def write_report(path: Path, title: str, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", "", f"생성 시각: {datetime.now().astimezone().isoformat()}", ""]
    for idx, row in enumerate(rows, 1):
        lines.append(f"## {idx}. {row['title']}")
        lines.append(f"- 반복 보도: {row.get('event_count', 1)}건")
        if row.get("tickers"):
            lines.append(f"- 관련 종목: {', '.join(row['tickers'])}")
        if row.get("summary") and row["summary"] != row["title"]:
            lines.append(f"- 핵심 내용: {row['summary']}")
        if row.get("impact") is not None:
            lines.append(f"- 시장 영향도: {float(row['impact']):.2f} / 신뢰도: {float(row.get('confidence', 0)):.2f}")
        if row.get("watchlist_hits"):
            lines.append(f"- 관심 목록: {', '.join(row['watchlist_hits'])}")
        if row.get("action"):
            lines.append(f"- 읽는 법: {row['action']}")
        if row.get("source_type"):
            lines.append(f"- 출처 유형: {row['source_type']}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_digest(conn, days=1, output=None, notify=False) -> dict:
    rows = conn.execute(text("""
        SELECT c.title, c.event_count, c.tickers, c.last_seen,
               latest.summary, latest.raw_title, latest.market_impact, latest.confidence,
               COALESCE(latest.priority_score, 0) AS priority_score
        FROM news_clusters c
        LEFT JOIN LATERAL (
            SELECT e.summary, r.title AS raw_title, e.market_impact, e.confidence,
                   s.priority_score
            FROM news_cluster_members cm
            JOIN events e ON e.id = cm.event_id
            LEFT JOIN raw_news r ON r.id::text = e.source_id
            LEFT JOIN news_event_scores s ON s.event_id = e.id
            WHERE cm.cluster_id = c.cluster_id
            ORDER BY e.timestamp DESC, e.id DESC
            LIMIT 1
        ) latest ON TRUE
        WHERE c.last_seen >= now() - (:days * interval '1 day')
        ORDER BY (
            COALESCE(latest.priority_score, 0)
            + c.event_count * 10
            + COALESCE(latest.market_impact, 0) * 5
            + CASE WHEN c.last_seen >= now() - interval '24 hours' THEN 8 ELSE 0 END
        ) DESC, c.last_seen DESC
        LIMIT 30
    """), {"days": days}).mappings()
    watchlists = load_watchlist(None)
    prepared = []
    for r in rows:
        tickers = ticker_list(r["tickers"])
        title = r["raw_title"] or r["title"] or "(제목 없음)"
        summary = r["summary"] or title
        watchlist_hits = []
        for name, spec in watchlists.items():
            wanted_tickers = {str(x).upper() for x in spec.get("tickers", [])}
            wanted_topics = {str(x).lower() for x in spec.get("topics", [])}
            if wanted_tickers & set(tickers) or any(topic in title.lower() for topic in wanted_topics):
                watchlist_hits.append(name)
        impact = float(r["market_impact"] or 0)
        action = "우선 확인" if (watchlist_hits or r["event_count"] >= 2 or impact >= 0.35) else "관찰"
        prepared.append({
            "title": title,
            "summary": summary,
            "event_count": r["event_count"],
            "tickers": tickers,
            "impact": impact,
            "confidence": float(r["confidence"] or 0),
            "priority_score": float(r["priority_score"] or 0),
            "watchlist_hits": watchlist_hits,
            "action": action,
        })
    path = Path(output or HERMES_HOME / "reports/news_daily.md")
    write_report(path, f"뉴스 일일 흐름 ({days}일)", prepared)
    delivered = False
    if notify and prepared:
        payload_rows = []
        for idx, row in enumerate(prepared[:5], 1):
            tags = ", ".join(row["tickers"][:4]) or "종목 미지정"
            watch = f" | 관심: {', '.join(row['watchlist_hits'])}" if row["watchlist_hits"] else ""
            payload_rows.append(
                f"{idx}. {row['title'][:180]}\n"
                f"   핵심: {row['summary'][:220]}\n"
                f"   종목: {tags} | {row['action']}{watch}"
            )
        payload = "\n\n".join(payload_rows)
        digest_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        previous = conn.execute(text("SELECT content_hash FROM news_delivery_state WHERE delivery_key='daily_digest'")).scalar()
        if previous != digest_hash:
            from libs.core.notification import send_alert, LEVEL_USER
            message = f"📰 오늘의 뉴스 흐름\n\n{payload}"
            delivered = bool(send_alert(level=LEVEL_USER, category="automation", message=message[:3900]))
            if delivered:
                conn.execute(text("""
                    INSERT INTO news_delivery_state (delivery_key, content_hash, delivered_at)
                    VALUES ('daily_digest', :hash, now())
                    ON CONFLICT (delivery_key) DO UPDATE SET content_hash=EXCLUDED.content_hash, delivered_at=now()
                """), {"hash": digest_hash})
    return {"report": str(path), "items": len(prepared), "telegram_delivered": delivered}


def run_sources(conn) -> dict:
    rows = conn.execute(text("""
        SELECT COALESCE(source_type, 'unknown') AS source_type,
               COUNT(*) AS sample_count, AVG(confidence) AS average_confidence
        FROM events GROUP BY COALESCE(source_type, 'unknown')
    """)).mappings()
    for row in rows:
        conn.execute(text("""
            INSERT INTO news_source_reliability
                (source_type, sample_count, average_confidence, updated_at)
            VALUES (:source, :count, :confidence, now())
            ON CONFLICT (source_type) DO UPDATE SET
                sample_count=EXCLUDED.sample_count,
                average_confidence=EXCLUDED.average_confidence,
                updated_at=now()
        """), {"source": row["source_type"], "count": row["sample_count"],
                "confidence": row["average_confidence"]})
    feedback_rows = conn.execute(text("""
        SELECT COALESCE(e.source_type, 'unknown') AS source_type,
               COUNT(f.*) AS directional_samples,
               COUNT(*) FILTER (WHERE f.is_correct) AS directional_correct
        FROM news_feedback f
        JOIN events e ON e.id = f.event_id
        GROUP BY COALESCE(e.source_type, 'unknown')
    """)).mappings()
    for row in feedback_rows:
        accuracy = (float(row["directional_correct"]) / float(row["directional_samples"])
                    if row["directional_samples"] else None)
        conn.execute(text("""
            UPDATE news_source_reliability
            SET directional_samples=:samples, directional_correct=:correct,
                directional_accuracy=:accuracy, updated_at=now()
            WHERE source_type=:source
        """), {"source": row["source_type"], "samples": row["directional_samples"],
                "correct": row["directional_correct"], "accuracy": accuracy})
    return {"sources": len(list(conn.execute(text("SELECT 1 FROM news_source_reliability"))))}


def load_watchlist(path: str | None) -> dict:
    # 261220-1910B: 경로·설정 모양이 깨지면 기본값으로
    if path is not None and not isinstance(path, (str, os.PathLike)):
        return {"default": {"tickers": [], "topics": []}}
    if not path:
        path = str(HERMES_HOME / "runtime/config/news-watchlists.json")
    candidate = Path(path)
    if not candidate.exists():
        return {"default": {"tickers": [], "topics": []}}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"default": {"tickers": [], "topics": []}}
    return data if isinstance(data, dict) else {"default": {"tickers": [], "topics": []}}


def run_watchlist(conn, config_path=None, days=7, output=None) -> dict:
    config = load_watchlist(config_path)
    all_rows = []
    for name, spec in config.items():
        tickers = [str(x).upper() for x in spec.get("tickers", [])]
        topics = [str(x).lower() for x in spec.get("topics", [])]
        clauses = ["e.timestamp >= now() - (:days * interval '1 day')"]
        params = {"days": days}
        match_clauses = []
        for idx, ticker in enumerate(tickers):
            key = f"ticker_{idx}"
            match_clauses.append(f"e.primary_tickers::text ILIKE :{key}")
            params[key] = f"%{ticker}%"
        for idx, topic in enumerate(topics):
            key = f"topic_{idx}"
            match_clauses.append(f"e.summary ILIKE :{key}")
            params[key] = f"%{topic}%"
        if not match_clauses:
            continue
        clauses.append("(" + " OR ".join(match_clauses) + ")")
        rows = conn.execute(text(f"""
            SELECT e.summary, e.primary_tickers, e.source_type
            FROM events e
            WHERE {' AND '.join(clauses)}
            ORDER BY e.timestamp DESC LIMIT 100
        """), params).mappings()
        for row in rows:
            all_rows.append({"title": f"[{name}] {row['summary'][:280]}",
                             "tickers": ticker_list(row["primary_tickers"]),
                             "source_type": row["source_type"]})
    path = Path(output or HERMES_HOME / "reports/news_watchlist.md")
    write_report(path, "관심 목록 뉴스", all_rows)
    return {"report": str(path), "items": len(all_rows)}


def run_feedback(conn, horizon=24, days=30) -> dict:
    rows = conn.execute(text("""
        SELECT id, timestamp, primary_tickers, sentiment
        FROM events
        WHERE timestamp >= now() - (:days * interval '1 day')
          AND primary_tickers IS NOT NULL
    """), {"days": days}).mappings()
    written = 0
    for event in rows:
        model_direction = 1 if float(event["sentiment"] or 0) > 0 else -1 if float(event["sentiment"] or 0) < 0 else 0
        for ticker in ticker_list(event["primary_tickers"]):
            before = conn.execute(text("""
                SELECT price FROM realtime_market_data
                WHERE symbol=:ticker AND collected_at <= :ts
                ORDER BY collected_at DESC LIMIT 1
            """), {"ticker": ticker, "ts": event["timestamp"]}).scalar()
            after = conn.execute(text("""
                SELECT price FROM realtime_market_data
                WHERE symbol=:ticker AND collected_at >= :target
                ORDER BY collected_at ASC LIMIT 1
            """), {"ticker": ticker, "target": event["timestamp"] + timedelta(hours=horizon)}).scalar()
            if before is None or after is None or not before:
                continue
            change = (float(after) - float(before)) / float(before) * 100
            actual_direction = 1 if change > 0 else -1 if change < 0 else 0
            conn.execute(text("""
                INSERT INTO news_feedback
                    (event_id, ticker, horizon_hours, baseline_price, followup_price,
                     return_pct, model_direction, actual_direction, is_correct)
                VALUES (:event, :ticker, :horizon, :before, :after, :change,
                        :model, :actual, :correct)
                ON CONFLICT (event_id, ticker, horizon_hours) DO UPDATE SET
                    baseline_price=EXCLUDED.baseline_price, followup_price=EXCLUDED.followup_price,
                    return_pct=EXCLUDED.return_pct, actual_direction=EXCLUDED.actual_direction,
                    is_correct=EXCLUDED.is_correct, measured_at=now()
            """), {"event": event["id"], "ticker": ticker, "horizon": horizon,
                    "before": before, "after": after, "change": change,
                    "model": model_direction, "actual": actual_direction,
                    "correct": model_direction != 0 and model_direction == actual_direction})
            written += 1
    return {"feedback_rows": written, "horizon_hours": horizon}


def run_search(conn, query: str, days=365, limit=20) -> dict:
    query_tokens = tokens(query)
    query_upper = query.upper()
    events = fetch_events(conn, days, max(limit * 20, 200))
    scored = []
    for event in events:
        overlap = len(query_tokens & event["tokens"])
        ticker_hit = any(t in query_upper for t in event["tickers"])
        if overlap or ticker_hit:
            scored.append((overlap + (3 if ticker_hit else 0), event))
    scored.sort(key=lambda item: (item[0], item[1]["timestamp"]), reverse=True)
    items = [{"event_id": e["id"], "timestamp": e["timestamp"],
              "summary": e["summary"], "tickers": e["tickers"],
              "score": score} for score, e in scored[:limit]]
    return {"query": query, "items": items}


def run_conflicts(conn, days=30, limit=5000) -> dict:
    grouped = defaultdict(lambda: {"positive": [], "negative": []})
    rows = conn.execute(text("""
        SELECT id, timestamp, summary, primary_tickers, event_type, sentiment
        FROM events
        WHERE timestamp >= now() - (:days * interval '1 day')
        ORDER BY timestamp ASC LIMIT :limit
    """), {"days": days, "limit": limit}).mappings()
    for row in rows:
        direction = "positive" if float(row["sentiment"] or 0) > 0 else "negative" if float(row["sentiment"] or 0) < 0 else None
        if not direction:
            continue
        for subject in ticker_list(row["primary_tickers"]) or [row["event_type"] or "UNKNOWN"]:
            grouped[subject][direction].append({"id": int(row["id"]), "ts": row["timestamp"]})
    written = 0
    for subject, sides in grouped.items():
        if not sides["positive"] or not sides["negative"]:
            continue
        close_enough = any(
            abs((positive["ts"] - negative["ts"]).total_seconds()) <= 14 * 86400
            for positive in sides["positive"] for negative in sides["negative"]
        )
        if not close_enough:
            continue
        all_events = sides["positive"] + sides["negative"]
        conflict_id = "CF-" + hashlib.sha256(subject.encode()).hexdigest()[:24]
        conn.execute(text("""
            INSERT INTO news_conflicts
                (conflict_id, subject, positive_events, negative_events,
                 first_seen, last_seen, updated_at)
            VALUES (:id, :subject, CAST(:positive AS jsonb), CAST(:negative AS jsonb),
                    :first, :last, now())
            ON CONFLICT (conflict_id) DO UPDATE SET
                positive_events=EXCLUDED.positive_events, negative_events=EXCLUDED.negative_events,
                first_seen=EXCLUDED.first_seen, last_seen=EXCLUDED.last_seen, updated_at=now()
        """), {"id": conflict_id, "subject": subject,
                "positive": json.dumps([x["id"] for x in sides["positive"]]),
                "negative": json.dumps([x["id"] for x in sides["negative"]]),
                "first": min(x["ts"] for x in all_events), "last": max(x["ts"] for x in all_events)})
        written += 1
    return {"conflicts": written}


def run_graph(conn, days=30, limit=5000) -> dict:
    events = fetch_events(conn, days, limit)
    edges = Counter()
    last_seen = {}
    for event in events:
        tickers = event["tickers"]
        for idx, source in enumerate(tickers):
            for target in tickers[idx + 1:]:
                edge = (source, target, "co-mentioned")
                edges[edge] += 1
                last_seen[edge] = max(last_seen.get(edge, event["timestamp"]), event["timestamp"])
            if event["event_type"] and event["event_type"] != "UNKNOWN":
                edge = (source, event["event_type"], "affected-by-event")
                edges[edge] += 1
                last_seen[edge] = max(last_seen.get(edge, event["timestamp"]), event["timestamp"])
    for (source, target, relation), weight in edges.items():
        conn.execute(text("""
            INSERT INTO news_impact_edges
                (source_node, target_node, relation, weight, last_seen)
            VALUES (:source, :target, :relation, :weight, :last)
            ON CONFLICT (source_node, target_node, relation) DO UPDATE SET
                weight=EXCLUDED.weight, last_seen=EXCLUDED.last_seen
        """), {"source": source, "target": target, "relation": relation,
                "weight": weight, "last": last_seen[(source, target, relation)]})
    return {"edges": len(edges)}


def run_lifecycle(conn, days=90, limit=5000) -> dict:
    events = fetch_events(conn, days, limit)
    daily = defaultdict(Counter)
    total = Counter()
    for event in events:
        day = event["timestamp"].date()
        for topic in event["tokens"]:
            daily[topic][day] += 1
            total[topic] += 1
    topics = [topic for topic, count in total.most_common(100) if count >= 2]
    written = 0
    for topic in topics:
        dates = sorted(daily[topic])
        for idx, day in enumerate(dates):
            current = daily[topic][day]
            previous = daily[topic][dates[idx - 1]] if idx else 0
            future = daily[topic][dates[idx + 1]] if idx + 1 < len(dates) else 0
            if previous == 0 and current >= 2:
                stage = "emerging"
            elif future > current or current > previous:
                stage = "growing"
            elif future < current and current >= previous:
                stage = "declining"
            else:
                stage = "stable"
            conn.execute(text("""
                INSERT INTO news_topic_lifecycle (topic, day, mentions, stage)
                VALUES (:topic, :day, :mentions, :stage)
                ON CONFLICT (topic, day) DO UPDATE SET mentions=EXCLUDED.mentions, stage=EXCLUDED.stage
            """), {"topic": topic, "day": day, "mentions": current, "stage": stage})
            written += 1
    return {"topics": len(topics), "lifecycle_rows": written}


def run_priority(conn, days=30) -> dict:
    rows = conn.execute(text("""
        SELECT source_type, sample_count, COALESCE(average_confidence, 0) AS confidence
        FROM news_source_reliability
    """)).mappings()
    result = 0
    for row in rows:
        source = row["source_type"]
        recent = conn.execute(text("""
            SELECT COUNT(DISTINCT ticker) FROM (
                SELECT jsonb_array_elements_text(primary_tickers) AS ticker
                FROM events
                WHERE source_type=:source AND timestamp >= now() - (:days * interval '1 day')
            ) recent_tickers
        """), {"source": source, "days": days}).scalar() or 0
        older = conn.execute(text("""
            SELECT COUNT(DISTINCT ticker) FROM (
                SELECT jsonb_array_elements_text(primary_tickers) AS ticker
                FROM events
                WHERE source_type=:source
                  AND timestamp >= now() - (:days * 2 * interval '1 day')
                  AND timestamp < now() - (:days * interval '1 day')
            ) older_tickers
        """), {"source": source, "days": days}).scalar() or 0
        novelty = min(1.0, float(recent) / max(float(older), 1.0))
        score = min(1.0, float(row["confidence"]) * 0.7 + novelty * 0.3)
        conn.execute(text("""
            INSERT INTO news_source_priority
                (source_type, priority_score, novelty_score, sample_count, updated_at)
            VALUES (:source, :score, :novelty, :count, now())
            ON CONFLICT (source_type) DO UPDATE SET
                priority_score=EXCLUDED.priority_score, novelty_score=EXCLUDED.novelty_score,
                sample_count=EXCLUDED.sample_count, updated_at=now()
        """), {"source": source, "score": score, "novelty": novelty,
                "count": row["sample_count"]})
        result += 1
    return {"prioritized_sources": result}


def _bounded_int(name, lo, hi):
    # 261220-1745B: 음수·0·과대 인자는 DB 접속 전에 인자오류로 막는다
    def parse(value):
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise argparse.ArgumentTypeError(f"{name}는 정수여야 합니다")
        if not lo <= number <= hi:
            raise argparse.ArgumentTypeError(f"{name}는 {lo}~{hi} 사이여야 합니다")
        return number
    return parse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["cluster", "digest", "sources", "watchlist", "feedback", "search", "conflicts", "graph", "lifecycle", "priority", "all"])
    parser.add_argument("--days", type=_bounded_int("--days", 1, 3650), default=7)
    parser.add_argument("--limit", type=_bounded_int("--limit", 1, 100000), default=5000)
    parser.add_argument("--horizon", type=_bounded_int("--horizon", 1, 8760), default=24)
    parser.add_argument("--watchlist", dest="watchlist_path")
    parser.add_argument("--output")
    parser.add_argument("--query")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    with db_engine().begin() as conn:
        ensure_schema(conn)
        result = {}
        if args.command in ("cluster", "all"):
            result["cluster"] = run_cluster(conn, args.days, args.limit)
        if args.command in ("digest", "all"):
            result["digest"] = run_digest(conn, args.days, args.output, args.notify)
        if args.command in ("watchlist", "all"):
            result["watchlist"] = run_watchlist(conn, args.watchlist_path, args.days, args.output)
        if args.command in ("feedback", "all"):
            result["feedback"] = run_feedback(conn, args.horizon, args.days)
        if args.command in ("sources", "all"):
            result["sources"] = run_sources(conn)
        if args.command in ("search",):
            if not (args.query or "").strip():
                parser.error("search requires --query")
            result["search"] = run_search(conn, args.query, args.days, args.limit)
        if args.command in ("conflicts", "all"):
            result["conflicts"] = run_conflicts(conn, args.days, args.limit)
        if args.command in ("graph", "all"):
            result["graph"] = run_graph(conn, args.days, args.limit)
        if args.command in ("lifecycle", "all"):
            result["lifecycle"] = run_lifecycle(conn, max(args.days, 30), args.limit)
        if args.command in ("priority", "all"):
            result["priority"] = run_priority(conn, args.days)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))


if __name__ == "__main__":
    main()
# 261220-1910B
