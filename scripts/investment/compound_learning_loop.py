#!/usr/bin/env python3
"""Small, deterministic compounding loop for news-derived investment signals.

The loop is deliberately conservative: it evaluates only signals with a real
entry price and an observed later close, then exposes evidence that can be
used by the next analysis.  It does not invent prices or labels.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text

import os as _os_c38, sys as _sys_c38
if _os_c38.getenv('CORE038_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_c38.path:
    _sys_c38.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_database_url

os.environ.setdefault("DATABASE_URL", get_operational_database_url())

from libs.core.database import db_session


def _tokens(value: str | None) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9가-힣]{2,}", value or "")
        if token.lower() not in {"the", "and", "news", "market"}
    }


def evaluate_pending(limit: int = 500) -> dict[str, int]:
    """Resolve mature signals from the canonical daily price snapshots."""
    resolved = skipped = 0
    with db_session() as sess:
        rows = sess.execute(text("""
            SELECT id, ticker, signal_direction, entry_price, created_at
            FROM signal_outcome
            WHERE is_correct IS NULL
              AND entry_price IS NOT NULL
              AND entry_price > 0
              AND entry_price <> 100
              AND created_at < now() - interval '1 day'
            ORDER BY created_at
            LIMIT :limit
        """), {"limit": limit}).fetchall()
        for row in rows:
            outcome_id, ticker, direction, entry, created_at = row
            target_date = created_at.date() + timedelta(days=1)
            close = sess.execute(text("""
                SELECT close
                FROM price_snapshots
                WHERE upper(symbol) = upper(:ticker)
                  AND price_date >= :target_date
                  AND close > 0
                ORDER BY price_date, id
                LIMIT 1
            """), {"ticker": ticker, "target_date": target_date}).scalar()
            if close is None:
                skipped += 1
                continue
            entry_f = float(entry)
            close_f = float(close)
            pnl_pct = (close_f - entry_f) / entry_f * 100.0
            correct = pnl_pct > 0 if int(direction) == 1 else pnl_pct < 0 if int(direction) == -1 else abs(pnl_pct) <= 2
            sess.execute(text("""
                UPDATE signal_outcome
                SET exit_price = :close,
                    pnl = :pnl,
                    pnl_percent = :pnl_pct,
                    holding_period_hours = EXTRACT(EPOCH FROM (now() - created_at)) / 3600,
                    is_correct = :correct,
                    resolved_at = now()
                WHERE id = :id AND is_correct IS NULL
            """), {
                "id": outcome_id, "close": close_f, "pnl": close_f - entry_f,
                "pnl_pct": round(pnl_pct, 6), "correct": correct,
            })
            resolved += 1
        sess.commit()
    return {"resolved": resolved, "without_price": skipped}


def backfill_historical(limit: int = 5000) -> dict[str, int]:
    """Build auditable multi-horizon evaluations from existing historical data."""
    inserted = entry_restored = current_evaluated = 0
    with db_session() as sess:
        sess.execute(text("""
            CREATE TABLE IF NOT EXISTS compound_signal_evaluations (
                id BIGSERIAL PRIMARY KEY,
                signal_outcome_id BIGINT NOT NULL,
                ticker TEXT NOT NULL,
                horizon TEXT NOT NULL,
                entry_price NUMERIC NOT NULL,
                exit_price NUMERIC,
                pnl_percent NUMERIC,
                is_correct BOOLEAN,
                evaluation_source TEXT NOT NULL,
                evaluated_at TIMESTAMP DEFAULT now(),
                UNIQUE(signal_outcome_id, horizon)
            )
        """))
        rows = sess.execute(text("""
            SELECT so.id, so.ticker, so.signal_direction, e.timestamp,
                   COALESCE(NULLIF(so.entry_price, 100), p.close) AS entry_price
            FROM signal_outcome so
            JOIN events e ON e.id = so.event_id
            LEFT JOIN price_snapshots p
              ON upper(p.symbol) = upper(so.ticker)
             AND p.price_date = e.timestamp::date
             AND p.close > 0
            WHERE (so.entry_price IS NULL OR so.entry_price <= 0 OR so.entry_price = 100)
              AND p.close > 0
            ORDER BY e.timestamp
            LIMIT :limit
        """), {"limit": limit}).fetchall()
        for signal_id, ticker, direction, timestamp, entry in rows:
            entry_f = float(entry)
            entry_restored += 1
            for horizon, days in (("1d", 1), ("3d", 3), ("7d", 7)):
                close = sess.execute(text("""
                    SELECT close FROM price_snapshots
                    WHERE upper(symbol) = upper(:ticker)
                      AND price_date >= :target
                      AND close > 0
                    ORDER BY price_date, id LIMIT 1
                """), {"ticker": ticker, "target": timestamp.date() + timedelta(days=days)}).scalar()
                if close is None:
                    continue
                _insert_evaluation(sess, signal_id, ticker, direction, horizon,
                                   entry_f, float(close), "price_snapshots")
                inserted += 1
        sess.commit()
    return {"signals_with_restored_entry": entry_restored,
            "evaluations_inserted": inserted, "current_horizon_evaluated": current_evaluated}


def _insert_evaluation(sess, signal_id, ticker, direction, horizon, entry, close, source):
    pnl_pct = (close - entry) / entry * 100.0
    correct = pnl_pct > 0 if int(direction) == 1 else pnl_pct < 0 if int(direction) == -1 else abs(pnl_pct) <= 2
    sess.execute(text("""
        INSERT INTO compound_signal_evaluations
          (signal_outcome_id, ticker, horizon, entry_price, exit_price, pnl_percent, is_correct, evaluation_source)
        VALUES (:signal_id, :ticker, :horizon, :entry, :close, :pnl, :correct, :source)
        ON CONFLICT (signal_outcome_id, horizon) DO NOTHING
    """), {"signal_id": signal_id, "ticker": ticker, "horizon": horizon,
           "entry": entry, "close": close, "pnl": round(pnl_pct, 6),
           "correct": correct, "source": source})


def similar_news(ticker: str, limit: int = 3) -> list[dict[str, Any]]:
    """Compare the latest ticker event with older events for that ticker."""
    with db_session() as sess:
        target_row = sess.execute(text("""
            SELECT id, summary
            FROM events
            WHERE primary_tickers::text ILIKE :ticker
            ORDER BY timestamp DESC
            LIMIT 1
        """), {"ticker": f"%{ticker}%"}).first()
        if not target_row:
            return []
        rows = sess.execute(text("""
            SELECT e.id, e.summary, e.event_type, e.timestamp,
                   bool_or(so.is_correct) FILTER (WHERE so.is_correct IS NOT NULL),
                   avg(so.pnl_percent) FILTER (WHERE so.pnl_percent IS NOT NULL)
            FROM events e
            LEFT JOIN signal_outcome so ON so.event_id = e.id
            WHERE e.primary_tickers::text ILIKE :ticker
              AND e.id <> :target_id
            GROUP BY e.id, e.summary, e.event_type, e.timestamp
            ORDER BY e.timestamp DESC
            LIMIT 200
        """), {"ticker": f"%{ticker}%", "target_id": target_row[0]}).fetchall()
    if not rows:
        return []
    target = _tokens(target_row[1])
    ranked = []
    for event_id, summary, event_type, timestamp, correct, pnl in rows:
        overlap = len(target & _tokens(summary)) / max(1, len(target | _tokens(summary)))
        ranked.append({
            "event_id": event_id,
            "event_type": event_type,
            "similarity": round(overlap, 3),
            "is_correct": correct,
            "pnl_percent": float(pnl) if pnl is not None else None,
            "timestamp": timestamp.isoformat() if timestamp else None,
        })
    return sorted(ranked, key=lambda item: item["similarity"], reverse=True)[:limit]


def write_learning_policy(report: dict[str, Any]) -> str:
    """Persist a small, auditable hint file for the next analysis run."""
    path = Path(__file__).resolve().parents[2] / "runtime" / "state" / "investment_learning_policy.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "compound-policy-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_coverage": report.get("evaluation_coverage", {}),
        "accuracy_percent": report.get("accuracy_percent"),
        "average_pnl_percent": report.get("average_pnl_percent"),
        "best_tickers": report.get("best_tickers", []),
        "policy": report.get("next_analysis_policy", {}),
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    history_path = path.with_name("investment_learning_policy_history.jsonl")
    with history_path.open("a", encoding="utf-8") as history:
        history.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return str(path)


def learning_report(ticker: str | None = None) -> dict[str, Any]:
    with db_session() as sess:
        compound = sess.execute(text("""
            SELECT horizon, count(*), count(*) FILTER (WHERE is_correct = true),
                   count(*) FILTER (WHERE is_correct IS NOT NULL),
                   coalesce(avg(pnl_percent), 0)
            FROM compound_signal_evaluations
            GROUP BY horizon ORDER BY horizon
        """)).fetchall()
        historical = sess.execute(text("""
            SELECT horizon_hours, count(*), count(*) FILTER (WHERE is_correct = true),
                   coalesce(avg(return_pct), 0)
            FROM news_feedback
            WHERE is_correct IS NOT NULL
            GROUP BY horizon_hours ORDER BY horizon_hours
        """)).fetchall()
        totals = sess.execute(text("""
            SELECT count(*), count(*) FILTER (WHERE is_correct IS NOT NULL),
                   count(*) FILTER (WHERE is_correct = true),
                   count(*) FILTER (WHERE is_correct = false),
                   coalesce(avg(pnl_percent) FILTER (WHERE is_correct IS NOT NULL), 0)
            FROM signal_outcome
            WHERE entry_price IS NOT NULL AND entry_price > 0 AND entry_price <> 100
        """)).one()
        by_version = sess.execute(text("""
            SELECT coalesce(e.processing_version, 'unknown'), count(*),
                   count(*) FILTER (WHERE so.is_correct = true),
                   count(*) FILTER (WHERE so.is_correct IS NOT NULL)
            FROM signal_outcome so
            JOIN events e ON e.id = so.event_id
            GROUP BY 1 ORDER BY 4 DESC LIMIT 10
        """)).fetchall()
        best_tickers = sess.execute(text("""
            SELECT ticker, count(*),
                   round(100.0 * count(*) FILTER (WHERE is_correct = true) /
                         nullif(count(*) FILTER (WHERE is_correct IS NOT NULL), 0), 1),
                   coalesce(avg(return_pct), 0)
            FROM news_feedback
            WHERE is_correct IS NOT NULL
            GROUP BY ticker
            HAVING count(*) >= 3
            ORDER BY 3 DESC NULLS LAST, 2 DESC LIMIT 10
        """)).fetchall()
    total, evaluated, wins, losses, avg_pnl = totals
    historical_samples = sum(int(row[1]) for row in historical)
    feedback_evaluated = historical_samples
    evaluation_coverage = {
        "signal_outcome": {
            "eligible": int(total),
            "evaluated": int(evaluated),
            "status": "unmeasured" if not evaluated else "partial" if evaluated < total else "measured",
        },
        "news_feedback": {
            "evaluated": int(feedback_evaluated),
            "status": "measured" if feedback_evaluated else "unmeasured",
        },
        "interpretation": "signal_outcome과 news_feedback은 서로 다른 평가 집합이다.",
    }
    result: dict[str, Any] = {
        "signals_with_real_price": total,
        "evaluated": evaluated,
        "wins": wins,
        "losses": losses,
        "accuracy_percent": round(100 * wins / evaluated, 1) if evaluated else None,
        "average_pnl_percent": round(float(avg_pnl), 3),
        "evaluation_coverage": evaluation_coverage,
        "compound_evaluations": [
            {"horizon": horizon, "samples": samples, "wins": wins_h,
             "evaluated": evaluated_h,
             "accuracy_percent": round(100 * wins_h / evaluated_h, 1) if evaluated_h else None,
             "average_pnl_percent": round(float(avg_h), 3)}
            for horizon, samples, wins_h, evaluated_h, avg_h in compound
        ],
        "historical_news_feedback": [
            {"horizon_hours": horizon, "samples": samples, "wins": wins_h,
             "accuracy_percent": round(100 * wins_h / samples, 1),
             "average_return_percent": round(float(avg_h), 3)}
            for horizon, samples, wins_h, avg_h in historical
        ],
        "processing_profiles": [
            {"version": version, "signals": count, "wins": win, "evaluated": done,
             "accuracy_percent": round(100 * win / done, 1) if done else None}
            for version, count, win, done in by_version
        ],
        "best_tickers": [
            {"ticker": ticker_name, "signals": count, "accuracy_percent": float(rate),
             "average_return_percent": round(float(avg_return), 3),
             "action_grade": _action_grade(float(rate), float(avg_return))}
            for ticker_name, count, rate, avg_return in best_tickers
        ],
        "next_analysis_policy": {
            "use_only_evaluated_patterns": True,
            "downweight_unresolved_or_placeholder_prices": True,
            "prefer_ticker_patterns_with_at_least_three_evaluations": True,
            "minimum_evaluated_signals_for_weighting": 3,
            "current_policy_state": "warming_up" if historical_samples < 3 else "active",
        },
    }
    if ticker:
        result["ticker"] = ticker.upper()
        result["similar_news"] = similar_news(ticker.upper())
    return result


def _action_grade(accuracy: float, average_return: float) -> str:
    """Conservative news-only action grade, separate from technical signals."""
    if accuracy >= 60 and average_return > 0:
        return "A"
    if accuracy >= 50 and average_return >= 0:
        return "B"
    if accuracy >= 35 and average_return >= -1:
        return "C"
    return "D"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("evaluate", "backfill", "report", "run"))
    parser.add_argument("--ticker")
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()
    evaluated = evaluate_pending(args.limit) if args.command in {"evaluate", "run"} else None
    backfilled = backfill_historical(args.limit) if args.command in {"backfill", "run"} else None
    report = learning_report(args.ticker) if args.command in {"report", "run", "backfill"} else None
    policy_path = write_learning_policy(report) if report is not None and args.command == "run" else None
    print(json.dumps({"evaluation": evaluated, "backfill": backfilled, "learning": report,
                      "policy_path": policy_path}, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
