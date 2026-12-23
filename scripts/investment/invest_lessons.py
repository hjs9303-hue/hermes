"""invest_lessons.py — 복기/교훈 모듈.

- get_review_lessons: 복기/학습 데이터 (5435 연동)
"""
from __future__ import annotations

import json as _json
from invest_db import get_db, get_pg_db, get_lessons_db
from invest_config import PAPER_DB, MOCK_DB


def get_5435_lessons() -> dict:
    """5435 검증 DB(signal_outcome)에서 검증된 결과 및 교훈 조회."""
    try:
        with get_pg_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM signal_outcome WHERE is_correct IS NOT NULL")
                count = cur.fetchone()[0]
                cur.execute("""
                    SELECT ticker, signal_direction, entry_price, pnl_1d_pct, is_correct, updated_at
                    FROM signal_outcome
                    ORDER BY updated_at DESC NULLS LAST LIMIT 5
                """)
                rows = cur.fetchall()
                lessons = [
                    {
                        "ticker": r[0],
                        "signal": "BUY" if r[1] == 1 else "SELL",
                        "entry_price": float(r[2]) if r[2] else 0,
                        "pnl_pct": float(r[3]) if r[3] else 0,
                        "is_correct": bool(r[4]),
                        "created_at": str(r[5]) if r[5] else "",
                    }
                    for r in rows
                ]
                return {
                    "validated_count": count,
                    "lessons": lessons,
                    "db_ok": True,
                }
    except Exception:
        return {"validated_count": 0, "lessons": [], "db_ok": False}


def get_review_lessons() -> dict:
    """복기/학습 데이터 (5435 연동)."""
    lessons_5435 = get_5435_lessons()

    # PostgreSQL에서 거래 기록 조회
    trades = []
    try:
        with get_pg_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT symbol as ticker, side as signal, closed_pnl_pct as pnl_pct, created_at
                    FROM paper_trade_log
                    ORDER BY created_at DESC LIMIT 3
                """)
                rows = cur.fetchall()
                trades = [
                    {
                        "ticker": r[0],
                        "signal": r[1],
                        "pnl_pct": float(r[2]) if r[2] else 0,
                        "created_at": str(r[3]) if r[3] else "",
                    }
                    for r in rows
                ]
    except Exception:
        # SQLite 폴백
        if MOCK_DB.exists():
            with get_db() as conn:
                rows = conn.execute(
                    "SELECT symbol as ticker, side as signal, closed_pnl_pct as pnl_pct, created_at "
                    "FROM paper_trade_log ORDER BY created_at DESC LIMIT 3"
                ).fetchall()
                trades = [dict(r) for r in rows]

    return {
        "validated_count": lessons_5435.get("validated_count", 0),
        "trade_count": len(trades),
        "recent": [f"{t['ticker']} {t['signal']} ({t['pnl_pct']:+.1f}%)" for t in trades],
        "lessons_5435": lessons_5435.get("lessons", []),
        "paper_db_ok": True if lessons_5435.get("db_ok") else PAPER_DB.exists(),
        "mock_db_ok": True if lessons_5435.get("db_ok") else MOCK_DB.exists(),
        "lessons_db_ok": lessons_5435.get("db_ok", False),
    }