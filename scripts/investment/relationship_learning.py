#!/usr/bin/env python3
"""Build an explainable relationship graph from historical news events."""
from __future__ import annotations

import json
import math
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_database_url

os.environ.setdefault("DATABASE_URL", get_operational_database_url())
from libs.core.database import db_session

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "runtime" / "state" / "investment_relationship_graph.json"


def _utc_naive(value):
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _accuracy_band(wins: int, samples: int) -> tuple[float, float]:
    """Wilson 95% interval; avoids presenting small-sample accuracy as certainty."""
    if samples <= 0:
        return (0.0, 0.0)
    z = 1.96
    p = wins / samples
    denominator = 1 + z * z / samples
    centre = (p + z * z / (2 * samples)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * samples)) / samples) / denominator
    return (round(max(0, centre - margin) * 100, 1), round(min(1, centre + margin) * 100, 1))


def _ticker_list(value) -> list[str]:
    if isinstance(value, list):
        items = value
    else:
        try:
            items = json.loads(value or "[]")
        except (TypeError, ValueError):
            items = []
    return sorted({str(item).upper().strip() for item in items if str(item).strip()})


def _event_label(event_type, sentiment, raw_text) -> str:
    """Recover useful labels when legacy rows contain UNKNOWN."""
    if event_type and str(event_type).upper() != "UNKNOWN":
        return str(event_type).upper()
    text_value = (raw_text or "").lower()
    if re.search(r"금리|연준|fomc|rate|yield|inflation", text_value):
        return "MACRO"
    if re.search(r"실적|매출|순이익|earnings|revenue|profit", text_value):
        return "EARNINGS"
    if re.search(r"출시|제품|product|chip|gpu|ai", text_value):
        return "PRODUCT"
    return "UNKNOWN"


def build_graph(limit: int = 50000) -> dict:
    pairs = Counter()
    pair_event_types = defaultdict(Counter)
    event_types = Counter()
    latest_sentiment = {}
    with db_session() as sess:
        sess.execute(text("""
            CREATE TABLE IF NOT EXISTS causal_candidate_evidence (
                id BIGSERIAL PRIMARY KEY,
                event_id BIGINT NOT NULL,
                ticker TEXT NOT NULL,
                horizon_hours INTEGER NOT NULL,
                event_time TIMESTAMP,
                measured_at TIMESTAMP,
                lag_hours NUMERIC,
                baseline_price NUMERIC,
                followup_price NUMERIC,
                return_pct NUMERIC,
                model_direction INTEGER,
                actual_direction INTEGER,
                is_correct BOOLEAN,
                relation_class TEXT NOT NULL,
                evidence_kind TEXT NOT NULL DEFAULT 'temporal_observation',
                UNIQUE(event_id, ticker, horizon_hours)
            )
        """))
        events = sess.execute(text("""
            SELECT id, primary_tickers, event_type, sentiment, raw_text, timestamp
            FROM events
            WHERE primary_tickers IS NOT NULL
            ORDER BY timestamp DESC
            LIMIT :limit
        """), {"limit": limit}).fetchall()
        feedback = sess.execute(text("""
            SELECT ticker, horizon_hours, count(*),
                   round(100.0 * count(*) FILTER (WHERE is_correct) / count(*), 1),
                   coalesce(avg(return_pct), 0)
            FROM news_feedback
            WHERE is_correct IS NOT NULL
            GROUP BY ticker, horizon_hours
            ORDER BY count(*) DESC
        """)).fetchall()
        feedback_rows = sess.execute(text("""
            SELECT nf.horizon_hours, nf.is_correct, nf.return_pct,
                   e.event_type, e.sentiment, e.raw_text
            FROM news_feedback nf
            LEFT JOIN events e ON e.id = nf.event_id
            WHERE nf.is_correct IS NOT NULL
        """)).fetchall()
        causal_rows = sess.execute(text("""
            SELECT nf.event_id, nf.ticker, nf.horizon_hours, e.timestamp, nf.measured_at,
                   nf.baseline_price, nf.followup_price, nf.return_pct,
                   nf.model_direction, nf.actual_direction, nf.is_correct
            FROM news_feedback nf
            JOIN events e ON e.id = nf.event_id
            WHERE nf.is_correct IS NOT NULL
        """)).fetchall()
        pair_feedback_rows = sess.execute(text("""
            SELECT nf.ticker, nf.is_correct, nf.return_pct,
                   e.primary_tickers
            FROM news_feedback nf
            JOIN events e ON e.id = nf.event_id
            WHERE nf.is_correct IS NOT NULL
        """)).fetchall()
        direction_feedback = sess.execute(text("""
            SELECT ticker, horizon_hours, model_direction, count(*),
                   count(*) FILTER (WHERE is_correct), coalesce(avg(return_pct), 0)
            FROM news_feedback
            WHERE is_correct IS NOT NULL AND model_direction IS NOT NULL
            GROUP BY ticker, horizon_hours, model_direction
            HAVING count(*) >= 3
            ORDER BY count(*) DESC
        """)).fetchall()
    for _event_id, raw_tickers, event_type, sentiment, raw_text, timestamp in events:
        tickers = _ticker_list(raw_tickers)
        label = _event_label(event_type, sentiment, raw_text)
        event_types[label] += 1
        for ticker in tickers:
            latest_sentiment.setdefault(ticker, float(sentiment or 0))
        for index, left in enumerate(tickers):
            for right in tickers[index + 1:]:
                key = f"{left}:{right}"
                pairs[key] += 1
                pair_event_types[key][label] += 1
    reactions = [
        {"ticker": ticker, "horizon_hours": horizon, "samples": samples,
         "accuracy_percent": float(accuracy),
         "accuracy_lower_percent": _accuracy_band(int(round(samples * float(accuracy) / 100)), samples)[0],
         "accuracy_upper_percent": _accuracy_band(int(round(samples * float(accuracy) / 100)), samples)[1],
         "average_return_percent": round(float(avg), 3)}
        for ticker, horizon, samples, accuracy, avg in feedback
    ]
    reaction_by_ticker = {row["ticker"].upper(): row for row in reactions if row["samples"] >= 3}
    conflicts = []
    for ticker, reaction in reaction_by_ticker.items():
        sentiment = latest_sentiment.get(ticker, 0)
        positive_news = sentiment >= 0.3
        negative_result = reaction["average_return_percent"] < 0
        if (positive_news and negative_result) or (sentiment <= -0.3 and not negative_result):
            conflicts.append({"ticker": ticker, "latest_sentiment": round(sentiment, 2),
                              "historical_average_return_percent": reaction["average_return_percent"],
                              "samples": reaction["samples"], "action": "caution"})
    type_stats = defaultdict(lambda: [0, 0, 0.0])
    for horizon, correct, return_pct, event_type, sentiment, raw_text in feedback_rows:
        label = _event_label(event_type, sentiment, raw_text)
        key = (label, horizon)
        type_stats[key][0] += 1
        type_stats[key][1] += int(bool(correct))
        type_stats[key][2] += float(return_pct or 0)
    type_feedback = [
        {"event_type": label, "horizon_hours": horizon, "samples": values[0],
         "accuracy_percent": round(100 * values[1] / values[0], 1),
         "accuracy_lower_percent": _accuracy_band(values[1], values[0])[0],
         "accuracy_upper_percent": _accuracy_band(values[1], values[0])[1],
         "average_return_percent": round(values[2] / values[0], 3)}
        for (label, horizon), values in sorted(type_stats.items(), key=lambda item: item[1][0], reverse=True)
        if values[0] >= 3
    ]
    causal_summary = defaultdict(lambda: [0, 0, 0.0, 0.0])
    with db_session() as sess:
        for event_id, ticker, horizon, event_time, measured_at, baseline, followup, return_pct, model_direction, actual_direction, correct in causal_rows:
            relation = "positive_response" if float(return_pct or 0) > 0 else "negative_response" if float(return_pct or 0) < 0 else "flat_response"
            event_time = _utc_naive(event_time)
            measured_at = _utc_naive(measured_at)
            lag = (measured_at - event_time).total_seconds() / 3600 if measured_at and event_time else None
            sess.execute(text("""
                INSERT INTO causal_candidate_evidence
                  (event_id, ticker, horizon_hours, event_time, measured_at, lag_hours,
                   baseline_price, followup_price, return_pct, model_direction,
                   actual_direction, is_correct, relation_class)
                VALUES (:event_id, :ticker, :horizon, :event_time, :measured_at, :lag,
                        :baseline, :followup, :return_pct, :model_direction,
                        :actual_direction, :correct, :relation)
                ON CONFLICT (event_id, ticker, horizon_hours) DO NOTHING
            """), locals())
            key = (str(ticker).upper(), horizon, relation)
            causal_summary[key][0] += 1
            causal_summary[key][1] += int(bool(correct))
            causal_summary[key][2] += float(return_pct or 0)
            causal_summary[key][3] += float(lag or 0)
        sess.commit()
    causal_candidates = [
        {"ticker": ticker, "horizon_hours": horizon, "relation_class": relation,
         "observations": values[0], "repeatability_percent": round(100 * values[1] / values[0], 1),
         "average_return_percent": round(values[2] / values[0], 3),
         "average_lag_hours": round(values[3] / values[0], 2),
         "causal_status": "candidate_only"}
        for (ticker, horizon, relation), values in sorted(causal_summary.items(), key=lambda item: item[1][0], reverse=True)
        if values[0] >= 3
    ]
    pair_stats = defaultdict(lambda: [0, 0, 0.0])
    for target, correct, return_pct, raw_tickers in pair_feedback_rows:
        target = str(target).upper()
        for peer in _ticker_list(raw_tickers):
            if peer == target:
                continue
            key = (target, peer)
            pair_stats[key][0] += 1
            pair_stats[key][1] += int(bool(correct))
            pair_stats[key][2] += float(return_pct or 0)
    pair_reaction = [
        {"target": target, "peer": peer, "samples": values[0],
         "accuracy_percent": round(100 * values[1] / values[0], 1),
         "average_return_percent": round(values[2] / values[0], 3)}
        for (target, peer), values in sorted(pair_stats.items(), key=lambda item: item[1][0], reverse=True)
        if values[0] >= 3
    ]
    direction_calibration = [
        {"ticker": ticker, "horizon_hours": horizon, "predicted_direction": int(direction),
         "samples": samples, "accuracy_percent": round(100 * wins / samples, 1),
         "average_return_percent": round(float(avg), 3)}
        for ticker, horizon, direction, samples, wins, avg in direction_feedback
    ]
    graph = {
        "schema_version": "relationship-graph-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "events.primary_tickers + news_feedback",
        "event_count": len(events),
        "event_type_counts": dict(event_types.most_common(20)),
        "co_occurrence_edges": [
            {"pair": key, "observations": count,
             "dominant_event_type": pair_event_types[key].most_common(1)[0][0]}
            for key, count in pairs.most_common(100)
        ],
        "historical_reaction": reactions,
        "event_type_reaction": type_feedback,
        "pair_reaction": pair_reaction[:200],
        "causal_candidates": causal_candidates[:200],
        "direction_calibration": direction_calibration,
        "conflict_signals": conflicts,
        "guardrails": {
            "minimum_edge_observations": 3,
            "no_inferred_causality": True,
            "current_price_excluded_from_historical_learning": True,
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(OUTPUT)
    return graph


if __name__ == "__main__":
    result = build_graph()
    print(json.dumps({"event_count": result["event_count"],
                      "edges": len(result["co_occurrence_edges"]),
                      "reactions": len(result["historical_reaction"]),
                      "output": str(OUTPUT)}, ensure_ascii=False, indent=2))
