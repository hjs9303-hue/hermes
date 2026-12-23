#!/usr/bin/env python3
"""
decision_outcome_writer.py — decision_log pending 판단을 decision_price 기준으로 평가해 signal_outcome에 기록한다.
평가 가능 기간만 평가하고, 불가능한 기간은 pending_evaluation으로 남긴다.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

from analysis.technical.telegram_chart_handler import _fetch_ohlcv

HERMES_HOME = Path(__file__).resolve().parents[2]

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from libs.core.pipeline_status import PipelineStatus
_KNOWLEDGE_DB_CONFIG = get_knowledge_db_config()
DB_CONFIG = {
    "host": _KNOWLEDGE_DB_CONFIG["host"],
    "port": int(_KNOWLEDGE_DB_CONFIG["port"]),
    "dbname": _KNOWLEDGE_DB_CONFIG["dbname"],
    "user": _KNOWLEDGE_DB_CONFIG["user"],
    "password": _KNOWLEDGE_DB_CONFIG["password"],
}
logger = logging.getLogger("decision_outcome_writer")

HORIZONS = {
    "1d": 1,
    "3d": 3,
    "7d": 7,
}


def _safe_pct(new_price: float, base_price: float) -> float | None:
    if base_price and base_price > 0:
        return (new_price - base_price) / base_price * 100.0
    return None


def _direction_from_proposal(proposal: str | None) -> int:
    mapping = {"BUY": 1, "SELL": -1, "HOLD": 0}
    return mapping.get((proposal or "").upper(), 0)


def evaluate_horizon(
    df,
    entry_price: float,
    signal_direction: int,
    horizon_days: int,
    decision_timestamp=None,
):
    """Evaluate a fixed trading-day horizon from the decision timestamp.

    The timestamped path is the production contract.  The legacy positional
    path remains for isolated callers, but it is intentionally not used by
    ``evaluate_and_record`` because tail-relative indexing changes when new
    bars arrive.
    """
    if df is None or len(df) == 0 or horizon_days < 1:
        return None
    if decision_timestamp is not None:
        import pandas as pd

        decision_ts = pd.Timestamp(decision_timestamp)
        index = pd.to_datetime(df.index)
        if getattr(index, "tz", None) is None and decision_ts.tzinfo is not None:
            decision_ts = decision_ts.tz_localize(None)
        elif getattr(index, "tz", None) is not None and decision_ts.tzinfo is None:
            decision_ts = decision_ts.tz_localize(index.tz)
        future = df.loc[index > decision_ts]
        if len(future) < horizon_days:
            return None
        future_close = float(future["close"].iloc[horizon_days - 1])
    else:
        if len(df) <= horizon_days:
            return None
        future_close = float(df["close"].iloc[-1 - horizon_days + 1])
    pnl_pct = _safe_pct(future_close, entry_price)
    if pnl_pct is None:
        return None
    if signal_direction == 1:
        correct = pnl_pct > 0
    elif signal_direction == -1:
        correct = pnl_pct < 0
    else:
        correct = abs(pnl_pct) <= 2.0
    return {"price": future_close, "pnl_pct": pnl_pct, "is_correct": correct}


def _last_ohlcv_date(df):
    if df is None or df.empty:
        return None
    idx = df.index[-1]
    if hasattr(idx, "tz") and idx.tz is None:
        return idx.replace(tzinfo=timezone.utc).date()
    return idx.date()


def evaluate_and_record(decision_id: int) -> dict | None:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, trace_id, ticker, proposal, confidence, reasoning,
                       target_price, decision_price, created_at
                FROM decision_log
                WHERE id = %s AND execution_status IN ('pending', 'RETRY')
                """,
                (decision_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            (dl_id, trace_id, ticker, proposal, confidence, reasoning,
             target_price, decision_price, created_at) = row

        if decision_price is None:
            logger.warning("decision %s has no decision_price", decision_id)
            return None
        entry_price = float(decision_price)

        df = _fetch_ohlcv(ticker, timeframe="1d", days=30)
        if df is None or df.empty:
            logger.warning("no price data for %s", ticker)
            return None

        decision_date = created_at.date() if created_at else None
        last_ohlcv_date = _last_ohlcv_date(df)
        if decision_date and last_ohlcv_date and last_ohlcv_date < decision_date:
            logger.info(
                "decision %s date %s is after latest OHLCV %s; deferring evaluation",
                decision_id, decision_date, last_ohlcv_date,
            )
            return {
                "decision_id": dl_id,
                "trace_id": trace_id,
                "status": "pending_evaluation",
                "reason": "price data not yet available",
            }

        signal_direction = _direction_from_proposal(proposal)
        horizon_results = {}
        overall_correct = None

        for label, days in HORIZONS.items():
            evaluated = evaluate_horizon(
                df,
                entry_price,
                signal_direction,
                days,
                decision_timestamp=created_at,
            )
            if evaluated is not None:
                horizon_results[label] = evaluated
                if overall_correct is None:
                    overall_correct = evaluated["is_correct"]
            else:
                horizon_results[label] = {"status": "pending_evaluation"}

        now = datetime.now(timezone.utc)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO signal_outcome (
                    ticker, signal_direction, signal_score, entry_price, entry_time,
                    price_1d, pnl_1d_pct, price_3d, pnl_3d_pct, price_7d, pnl_7d_pct,
                    is_correct, source_key, error_type, review_status, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    ticker,
                    signal_direction,
                    float(confidence) if confidence is not None else 0.5,
                    entry_price,
                    created_at or now,
                    horizon_results.get("1d", {}).get("price"),
                    horizon_results.get("1d", {}).get("pnl_pct"),
                    horizon_results.get("3d", {}).get("price"),
                    horizon_results.get("3d", {}).get("pnl_pct"),
                    horizon_results.get("7d", {}).get("price"),
                    horizon_results.get("7d", {}).get("pnl_pct"),
                    overall_correct,
                    f"decision_log:{dl_id}",
                    None,
                    "evaluated",
                    now,
                ),
            )
            outcome_id = cur.fetchone()[0]
        conn.commit()
    return {
        "outcome_id": outcome_id,
        "decision_id": dl_id,
        "trace_id": trace_id,
        "ticker": ticker,
        "decision_price": entry_price,
        "horizons": horizon_results,
        "is_correct": overall_correct,
    }


def evaluate_pending_decisions(limit: int = 10) -> list[dict]:
    results = []
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id FROM decision_log
                WHERE execution_status = 'pending'
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
    for (decision_id,) in rows:
        try:
            res = evaluate_and_record(decision_id)
            if res:
                results.append(res)
        except Exception as exc:
            logger.error("decision %s outcome failed: %s", decision_id, exc)
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    results = evaluate_pending_decisions(limit=10)
    for r in results:
        print(r)
