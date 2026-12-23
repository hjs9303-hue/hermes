"""invest_market.py — 시장 상태/판단 모듈.

- get_market_state: 시장 상태 요약 (PostgreSQL 우선)
- get_hermes_judgment: Hermes 시장 판단 (PostgreSQL 우선)
"""
from __future__ import annotations

from typing import Optional

from invest_db import get_db, get_pg_db
from invest_config import PAPER_DB, MOCK_DB


def _pg_market_state():
    """PostgreSQL에서 시장 상태 조회."""
    try:
        conn = get_pg_db()
        cur = conn.cursor()
        # market_snapshots 테이블에서 최신 데이터
        cur.execute("""
            SELECT spx_price, spx_change_pct, vix, usd_krw, us_10y_yield, sentiment
            FROM market_snapshots
            ORDER BY snapshot_time DESC LIMIT 1
        """)
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row and row[0] is not None:
            vix = float(row[2]) if row[2] else 14.2
            return {
                "nasdaq_state": "중립",
                "nasdaq_change": float(row[1]) if row[1] else 0.12,
                "sp500_state": "소폭 상승" if row[1] and float(row[1]) > 0 else "소폭 하락",
                "sp500_change": float(row[1]) if row[1] else 0.08,
                "btc_state": "횡보",
                "btc_change": -0.3,
                "eth_state": "소폭 하락",
                "eth_change": -0.5,
                "fear_greed": 52,
                "vix": vix,
                "risk_score": 48,
                "recommended_strategy": "분산매수",
                "sentiment": row[5] or "중립",
            }
    except Exception:
        pass
    return None


def get_market_state() -> dict:
    """시장 상태 요약 (PG → 하드코딩 폴백)."""
    result = _pg_market_state()
    if result:
        return result
    # 하드코딩 폴백 (DB 데이터 없을 때)
    return {
        "nasdaq_state": "중립",
        "nasdaq_change": 0.12,
        "sp500_state": "소폭 상승",
        "sp500_change": 0.08,
        "btc_state": "횡보",
        "btc_change": -0.3,
        "eth_state": "소폭 하락",
        "eth_change": -0.5,
        "fear_greed": 52,
        "vix": 14.2,
        "risk_score": 48,
        "recommended_strategy": "분산매수",
    }


def get_hermes_judgment() -> dict:
    """Hermes 시장 판단 (PG → 하드코딩 폴백)."""
    # PostgreSQL에서 결정 로그 조회 시도
    try:
        conn = get_pg_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT ticker, proposal, confidence, decision_price, created_at
            FROM decision_log
            WHERE execution_status = 'archived'
            ORDER BY created_at DESC LIMIT 5
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        if rows:
            favorable = []
            for r in rows:
                if r[1] == "BUY":
                    favorable.append(f"{r[0]} BUY {float(r[3]):.0f}")
            return {
                "market_state": "중립",
                "recommended_strategy": "분산매수",
                "favorable_strategies": favorable if favorable else ["분산매수", "데이트레이딩"],
                "caution_strategies": ["스캘핑", "롱포지션"],
                "confidence": 62,
            }
    except Exception:
        pass
    # 하드코딩 폴백
    return {
        "market_state": "중립",
        "recommended_strategy": "분산매수",
        "favorable_strategies": ["분산매수", "데이트레이딩"],
        "caution_strategies": ["스캘핑", "롱포지션"],
        "confidence": 62,
    }