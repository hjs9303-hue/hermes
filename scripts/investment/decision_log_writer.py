#!/usr/bin/env python3
"""
decision_log_writer.py — run_asset_analysis 결과를 5435 decision_log에 저장한다.
기존 JSON/텔레그램 소비자에 영향 주지 않는다.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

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


def _extract_decision(result: dict) -> dict | None:
    if not result or not isinstance(result, dict):
        return None
    symbol = (result.get("symbol") or "").strip().upper()
    if not symbol:
        return None

    scenario = result.get("scenario") or {}
    observation = result.get("observation") or {}
    direction = (scenario.get("direction") or "").strip().upper() or "UNKNOWN"
    score_total = result.get("score_total")
    try:
        confidence = float(score_total) / 100.0 if score_total is not None else 0.5
    except Exception:
        confidence = 0.5
    reasoning = observation.get("summary") or result.get("report") or ""
    if isinstance(reasoning, str) and len(reasoning) > 500:
        reasoning = reasoning[:500]
    target_price = scenario.get("target1")
    try:
        target_price = float(target_price) if target_price is not None else None
    except Exception:
        target_price = None

    trace_id = result.get("trace_id") or f"{symbol}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    decision_price = None
    scenario = result.get("scenario") or {}
    entry = scenario.get("entry")
    try:
        decision_price = float(entry) if entry is not None else None
    except Exception:
        decision_price = None

    trading_method = (result.get("trading_method") or scenario.get("trading_method") or "").strip() or None
    chart_pattern = (result.get("chart_pattern") or scenario.get("chart_pattern") or "").strip() or None
    market_condition = (result.get("market_condition") or scenario.get("market_condition") or "").strip() or None
    source_documents = result.get("source_documents") or scenario.get("source_documents") or []
    if not isinstance(source_documents, list):
        source_documents = [source_documents]
    source_documents_json = json.dumps(source_documents, ensure_ascii=False)

    return {
        "trace_id": trace_id,
        "ticker": symbol,
        "proposal": direction,
        "confidence": confidence,
        "reasoning": reasoning,
        "target_price": target_price,
        "decision_price": decision_price,
        "qty": None,
        "execution_status": PipelineStatus.RETRY,
        "signal_id": None,
        "requires_approval": True,
        "trading_method": trading_method,
        "chart_pattern": chart_pattern,
        "market_condition": market_condition,
        "source_documents": source_documents_json,
    }


def save_decision_from_analysis(result: dict) -> int | None:
    decision = _extract_decision(result)
    if not decision:
        return None
    if decision.get("decision_price") is None:
        print("decision_log skipped: decision_price is None")
        return None
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decision_log (
                    trace_id, ticker, proposal, confidence, reasoning, target_price,
                    decision_price, qty, execution_status, signal_id, requires_approval,
                    trading_method, chart_pattern, market_condition, source_documents
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    decision["trace_id"],
                    decision["ticker"],
                    decision["proposal"],
                    decision["confidence"],
                    decision["reasoning"],
                    decision["target_price"],
                    decision["decision_price"],
                    decision["qty"],
                    decision["execution_status"],
                    decision["signal_id"],
                    decision["requires_approval"],
                    decision.get("trading_method"),
                    decision.get("chart_pattern"),
                    decision.get("market_condition"),
                    decision.get("source_documents"),
                ),
            )
            row = cur.fetchone()
            decision_id = row[0] if row else None
        conn.commit()

    if decision_id is not None and decision["decision_price"] is not None:
        try:
            _enqueue_decision_outcome(decision_id)
        except Exception as exc:
            print(f"decision_outcome enqueue failed: {exc}")

    return decision_id


def _enqueue_decision_outcome(decision_id: int) -> None:
    """decision_log를 평가 큐에 등록한다."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO processing_queue (task_type, target_id, status, attempts, created_at, updated_at)
                VALUES ('decision_outcome', %s, 'pending', 0, now(), now())
                ON CONFLICT (task_type, target_id) DO NOTHING
                """,
                (decision_id,),
            )
        conn.commit()
