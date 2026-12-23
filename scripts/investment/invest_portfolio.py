"""invest_portfolio.py — 포트폴리오/포지션 모듈.

- get_portfolio_summary: 모의 포트폴리오 요약 (PostgreSQL 우선)
- get_positions_detail: 보유 포지션 목록
- get_position_detail: 종목별 포지션 상세
"""
from __future__ import annotations

import json as _json
from typing import Optional

from invest_db import get_db, get_pg_db
from invest_config import PAPER_DB, MOCK_DB


def _json_loads(value):
    """안전 JSON 파싱."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return _json.loads(value)
        except Exception:
            return {}
    return {}


def _fetch_price_safe(ticker: str) -> float:
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        hist = t.history(period="1d")
        if hist is not None and not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return 0.0


def _pg_portfolio_summary():
    """PostgreSQL에서 포트폴리오 요약 조회 (실시간 평가 반영)."""
    try:
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT cash, initial_cash, positions, pnl_pct, trade_count
                FROM paper_portfolio WHERE account_name = 'main'
            """)
            row = cur.fetchone()
            cur.close()
            if row:
                positions = row[2] or {}
                cash = float(row[0]) if row[0] else 0
                initial = float(row[1]) if row[1] else 100_000_000

                # 실시간 포지션 평가액 계산
                pos_value = 0.0
                for sym, info in positions.items():
                    if isinstance(info, dict):
                        qty = float(info.get("quantity", 0))
                        entry = float(info.get("avg_price", 0))
                        curr = _fetch_price_safe(sym) or entry
                        pos_value += qty * curr

                total_value = cash + pos_value
                pnl_pct = ((total_value - initial) / initial) * 100 if initial > 0 else 0.0

                return {
                    "total_value": total_value,
                    "cash": cash,
                    "pnl_pct": round(pnl_pct, 2),
                    "positions": positions,
                    "trade_count": row[4] or 0,
                    "initial_cash": initial,
                }
    except Exception:
        pass
    return None


def get_portfolio_summary() -> dict:
    """모의 포트폴리오 요약 (PG → 하드코딩 폴백)."""
    result = _pg_portfolio_summary()
    if result:
        return result
    # SQLite 폴백 (DB 존재 시만)
    if PAPER_DB.exists():
        try:
            with get_db() as conn:
                row = conn.execute("SELECT * FROM paper_portfolio LIMIT 1").fetchone()
                if row:
                    return dict(row)
        except Exception:
            pass
    return {
        "total_value": 100_000_000,
        "cash": 100_000_000,
        "pnl_pct": 0,
        "positions": {},
        "trade_count": 0,
        "initial_cash": 100_000_000,
    }


def _pg_positions():
    """PostgreSQL에서 포지션 목록 조회 (실시간 평가손익 반영)."""
    try:
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT cash, initial_cash, positions, pnl_pct, trade_count
                FROM paper_portfolio WHERE account_name = 'main'
            """)
            row = cur.fetchone()
            cur.close()
            if row:
                positions = row[2] or {}
                result = []
                for ticker, info in positions.items():
                    if isinstance(info, dict):
                        qty = float(info.get("quantity", 0))
                        entry = float(info.get("avg_price", 0))
                        curr = _fetch_price_safe(ticker) or entry
                        pnl = (curr - entry) * qty
                        pnl_pct = ((curr - entry) / entry) * 100 if entry > 0 else 0.0
                        result.append({
                            "ticker": ticker,
                            "qty": qty,
                            "entry_price": entry,
                            "current_price": curr,
                            "strategy_id": info.get("strategy_id", ""),
                            "unrealized_pnl": pnl,
                            "pnl_pct": round(pnl_pct, 2),
                        })
                return result
    except Exception:
        pass
    return None


def get_positions_detail() -> list[dict]:
    """보유 포지션 목록 (PG → SQLite 폴백)."""
    result = _pg_positions()
    if result is not None:
        return result
    if PAPER_DB.exists():
        try:
            with get_db() as conn:
                rows = conn.execute("SELECT * FROM paper_positions").fetchall()
                return [dict(r) for r in rows]
        except Exception:
            pass
    return []


def get_position_detail(ticker: str) -> Optional[dict]:
    """종목별 포지션 상세."""
    positions = get_positions_detail()
    for pos in positions:
        if pos.get("ticker", "").upper() == ticker.upper():
            return pos
    if PAPER_DB.exists():
        try:
            with get_db() as conn:
                row = conn.execute(
                    "SELECT * FROM paper_positions WHERE ticker = ?", (ticker,)
                ).fetchone()
                return dict(row) if row else None
        except Exception:
            pass
    return None


def get_portfolio_sparkline() -> str:
    """최근 누적 손익 및 거래 추이를 나타내는 미니 ASCII 스파크라인."""
    try:
        with get_pg_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT COALESCE(closed_pnl_pct, 0)
                    FROM paper_trade_log
                    WHERE status = 'CLOSED'
                    ORDER BY closed_at ASC
                    LIMIT 20
                """)
                rows = cur.fetchall()
                if not rows or len(rows) < 2:
                    return " ▂▃▅▆▇"
                
                vals = [float(r[0]) for r in rows]
                bars = [' ', '▂', '▃', '▄', '▅', '▆', '▇', '█']
                min_v, max_v = min(vals), max(vals)
                if min_v == max_v:
                    return '▅' * min(len(vals), 8)
                return ''.join(bars[int((v - min_v) / (max_v - min_v) * (len(bars) - 1))] for v in vals[-10:])
    except Exception:
        return " ▂▃▅▆▇"