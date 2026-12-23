"""invest_opportunities.py — 매매 기회 모듈.

- get_active_opportunities: 활성 매매 기회 목록 (PostgreSQL 우선)
- get_opportunity_detail: 종목별 기회 상세
"""
from __future__ import annotations

import json as _json
from typing import Optional

from invest_db import get_db, get_pg_db
from invest_config import PAPER_DB, MOCK_DB


def _json_loads(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return _json.loads(value)
        except Exception:
            return {}
    return {}


def _pg_opportunities(min_importance: int = 2):
    """PostgreSQL에서 활성 기회 조회."""
    try:
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, ticker, trigger_type, trigger_detail,
                       price_at_detection, detected_at, importance,
                       analysis_result, trigger_reason
                FROM investment_opportunity
                WHERE importance >= %s
                ORDER BY importance DESC, detected_at DESC
                LIMIT 50
            """, (min_importance,))
            rows = cur.fetchall()
            cur.close()
            result = []
            for r in rows:
                detail = r[3] if isinstance(r[3], dict) else _json_loads(r[3])
                analysis = r[6] if isinstance(r[6], dict) else _json_loads(r[6])
                reason = r[8] if isinstance(r[8], str) else str(r[8]) if r[8] else ""
                signal = "BUY" if (analysis.get("signal_direction") == 1 or (detail and detail.get("signal") == "bullish")) else "SELL"
                result.append({
                    "id": r[0],
                    "ticker": r[1],
                    "trigger_type": r[2],
                    "trigger_detail": detail,
                    "price": float(r[4]) if r[4] else 0,
                    "detected_at": str(r[5]) if r[5] else "",
                    "importance": r[6] or 0,
                    "analysis_result": analysis,
                    "trigger_reason": reason,
                    "signal": signal,
                    "confidence": 65,
                    "rationale": reason if reason else f"Technical signal on {r[1]}",
                    "entry_price": float(r[4]) if r[4] else 0,
                    "target_price": float(analysis.get("target_price", 0)) if isinstance(analysis, dict) else 0,
                    "stop_loss": float(analysis.get("stop_loss", 0)) if isinstance(analysis, dict) else 0,
                })
            return result
    except Exception:
        pass
    return None


def get_active_opportunities(min_importance: int = 2) -> list[dict]:
    """활성 매매 기회 (PG → SQLite 폴백)."""
    result = _pg_opportunities(min_importance)
    if result is not None:
        return result
    if MOCK_DB.exists():
        with get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM investment_opportunity WHERE importance >= ? ORDER BY importance DESC",
                (min_importance,),
            ).fetchall()
            return [dict(r) for r in rows]
    return []


def get_opportunity_detail(ticker: str) -> Optional[dict]:
    """종목별 매매 기회 상세 (PG → SQLite 폴백)."""
    try:
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, ticker, trigger_type, trigger_detail,
                       price_at_detection, detected_at, importance,
                       analysis_result, trigger_reason
                FROM investment_opportunity
                WHERE ticker = %s
                ORDER BY detected_at DESC LIMIT 1
            """, (ticker,))
            row = cur.fetchone()
            cur.close()
            if row:
                detail = row[3] if isinstance(row[3], dict) else _json_loads(row[3])
                analysis = row[6] if isinstance(row[6], dict) else _json_loads(row[6])
                reason = row[8] if isinstance(row[8], str) else str(row[8]) if row[8] else ""
                return {
                    "ticker": row[1],
                    "trigger_type": row[2],
                    "trigger_detail": detail,
                    "entry_price": float(row[4]) if row[4] else 0,
                    "detected_at": str(row[5]) if row[5] else "",
                    "importance": row[6] or 0,
                    "signal": "BUY",
                    "confidence": 65,
                    "rationale": reason if reason else f"Technical signal on {ticker}",
                    "target_price": float(analysis.get("target_price", 0)) if isinstance(analysis, dict) else 0,
                    "stop_loss": float(analysis.get("stop_loss", 0)) if isinstance(analysis, dict) else 0,
                }
    except Exception:
        pass
    if MOCK_DB.exists():
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM investment_opportunity WHERE ticker = ?", (ticker,)
            ).fetchone()
            return dict(row) if row else None
    return None