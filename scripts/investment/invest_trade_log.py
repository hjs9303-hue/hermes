"""invest_trade_log.py — 거래 기록/체결 모듈.

- get_trade_log: 거래 기록 (필터 가능) (PostgreSQL 우선)
- get_paper_trade_log: get_trade_log 별칭
- execute_paper_trade: 모의 주문 실행
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Optional

from invest_db import get_db, get_pg_db
from invest_config import PAPER_DB, MOCK_DB


def _pg_trade_log(filter_param: str = ""):
    """PostgreSQL에서 거래 기록 조회."""
    try:
        with get_pg_db() as conn:
            cur = conn.cursor()
            if filter_param == "1d":
                since = (datetime.now() - timedelta(days=1)).isoformat()
                cur.execute("""
                    SELECT trade_id, symbol, side, price, quantity,
                           strategy_id, status, closed_pnl, closed_pnl_pct, created_at
                    FROM paper_trade_log
                    WHERE created_at >= %s
                    ORDER BY created_at DESC LIMIT 50
                """, (since,))
            elif filter_param == "7d":
                since = (datetime.now() - timedelta(days=7)).isoformat()
                cur.execute("""
                    SELECT trade_id, symbol, side, price, quantity,
                           strategy_id, status, closed_pnl, closed_pnl_pct, created_at
                    FROM paper_trade_log
                    WHERE created_at >= %s
                    ORDER BY created_at DESC LIMIT 50
                """, (since,))
            elif filter_param == "30d":
                since = (datetime.now() - timedelta(days=30)).isoformat()
                cur.execute("""
                    SELECT trade_id, symbol, side, price, quantity,
                           strategy_id, status, closed_pnl, closed_pnl_pct, created_at
                    FROM paper_trade_log
                    WHERE created_at >= %s
                    ORDER BY created_at DESC LIMIT 50
                """, (since,))
            else:
                cur.execute("""
                    SELECT trade_id, symbol, side, price, quantity,
                           strategy_id, status, closed_pnl, closed_pnl_pct, created_at
                    FROM paper_trade_log
                    ORDER BY created_at DESC LIMIT 20
                """)
            rows = cur.fetchall()
            cur.close()
            return [
                {
                    "trade_id": r[0],
                    "ticker": r[1],
                    "signal": r[2],
                    "price": float(r[3]) if r[3] else 0,
                    "quantity": float(r[4]) if r[4] else 0,
                    "strategy": r[5],
                    "status": r[6],
                    "closed_pnl": float(r[7]) if r[7] else 0,
                    "closed_pnl_pct": float(r[8]) if r[8] else 0,
                    "created_at": str(r[9]) if r[9] else "",
                    "date": (r[9].strftime("%m-%d %H:%M") if hasattr(r[9], "strftime") else str(r[9])[:16]) if r[9] else "",
                    "pnl_pct": float(r[8]) if r[8] else 0,
                }
                for r in rows
            ]
    except Exception:
        pass
    return None


def get_trade_log(filter_param: str = "") -> list[dict]:
    """거래 기록 (PG → SQLite 폴백)."""
    result = _pg_trade_log(filter_param)
    if result is not None:
        return result
    if MOCK_DB.exists():
        with get_db() as conn:
            if filter_param == "1d":
                since = (datetime.now() - timedelta(days=1)).isoformat()
            elif filter_param == "7d":
                since = (datetime.now() - timedelta(days=7)).isoformat()
            elif filter_param == "30d":
                since = (datetime.now() - timedelta(days=30)).isoformat()
            else:
                rows = conn.execute(
                    "SELECT * FROM paper_trade_log ORDER BY created_at DESC LIMIT 20"
                ).fetchall()
                return [dict(r) for r in rows]
            rows = conn.execute(
                "SELECT * FROM paper_trade_log WHERE created_at >= ? ORDER BY created_at DESC",
                (since,),
            ).fetchall()
            return [dict(r) for r in rows]
    return []


def get_paper_trade_log(filter_param: str = "") -> list[dict]:
    """거래 기록 — get_trade_log 별칭."""
    return get_trade_log(filter_param)


def _fetch_current_price(ticker: str) -> float:
    """실시간 현재가 조회 (yfinance 기반, 폴백 지원)."""
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        hist = t.history(period="1d")
        if hist is not None and not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return 0.0


async def execute_paper_trade(ticker: str, side: str, ratio: float = 1.0) -> dict:
    """종이 거래 실행 (직접 PaperExecutor 호출 + 실시간 가격 + 분할 비율 반영)."""
    try:
        from scripts.investment.investment_validation_loop import PaperExecutor

        sym = ticker.strip().upper()
        side_upper = side.strip().upper()
        ratio = max(0.01, min(1.0, float(ratio)))

        price = _fetch_current_price(sym)
        if price <= 0:
            return {"ok": False, "message": f"{sym} 현재가 조회 실패", "result": ""}

        loop = asyncio.get_event_loop()

        def _do_execute():
            executor = PaperExecutor()
            try:
                status = executor.portfolio_status()
                cash = float(status.get("cash", 0)) if status else 0
                positions = (status.get("positions") or {}) if status else {}

                if side_upper == "SELL":
                    pos = positions.get(sym)
                    if not pos:
                        return {"ok": False, "message": f"{sym} 보유 수량이 없습니다."}
                    total_qty = float(pos.get("quantity", 0))
                    if total_qty <= 0:
                        return {"ok": False, "message": f"{sym} 매도 가능 수량이 0입니다."}
                    qty = max(1.0, float(int(total_qty * ratio))) if ratio < 1.0 else total_qty
                else:  # BUY
                    from invest_config import load_invest_settings
                    settings = load_invest_settings()
                    max_positions = int(settings.get("max_positions", 4))
                    position_size_pct = float(settings.get("position_size_pct", 10)) / 100.0

                    if sym not in positions and len(positions) >= max_positions:
                        return {"ok": False, "message": f"최대 보유 포지션 한도 초과 (현재 {len(positions)}/{max_positions}개)"}

                    target_budget = (cash * position_size_pct * ratio) if cash > 0 else 0
                    if target_budget < price:
                        if cash >= price:
                            qty = 1.0
                        else:
                            return {"ok": False, "message": f"현금 부족 (잔고: ${cash:,.2f}, 1주 가격: ${price:,.2f})"}
                    else:
                        qty = max(1.0, float(int(target_budget / price)))

                # AI 타점 및 가설(목표가/손절가/근거) 자동 연결
                expected_tp = None
                expected_sl = None
                confidence = 65.0
                reason_dict = {"source": "manual_app"}
                strategy_id = "manual"
                try:
                    from scripts.investment.invest_opportunities import get_opportunity_detail
                    opp = get_opportunity_detail(sym)
                    if opp:
                        expected_tp = float(opp.get("target_price", 0)) or None
                        expected_sl = float(opp.get("stop_loss", 0)) or None
                        confidence = float(opp.get("confidence", 65))
                        strategy_id = opp.get("strategy_id", "manual")
                        reason_dict = {"rationale": opp.get("rationale", ""), "signal": opp.get("signal", "")}
                    else:
                        from scripts.investment.trading_strategy_engine import build_trading_strategy_briefing
                        strat = build_trading_strategy_briefing(sym)
                        if strat and strat.get("status") == "success":
                            expected_tp = float(strat.get("target1", 0)) or None
                            expected_sl = float(strat.get("stop_loss", 0)) or None
                            strategy_id = strat.get("strategy_id", "manual")
                            reason_dict = {"stance": strat.get("stance", ""), "rationale": strat.get("stance_desc", "")}
                except Exception:
                    pass

                trade_res = executor.execute(
                    decision_id="manual",
                    ticker=sym,
                    side=side_upper,
                    quantity=qty,
                    price=price,
                    strategy_id=strategy_id,
                    expected_target=expected_tp,
                    expected_stop=expected_sl,
                    confidence=confidence,
                    reason=reason_dict
                )

                if trade_res.get("status") == "REJECTED":
                    return {"ok": False, "message": f"주문 거부: {trade_res.get('reason', '알 수 없음')}"}

                # SELL 체결인 경우, 가장 최근 OPEN 상태인 거래를 CLOSED로 정산하고 복기 리포트 생성
                debriefing = ""
                if side_upper == "SELL":
                    try:
                        with executor.conn.cursor() as cur:
                            cur.execute("""
                                SELECT trade_id FROM paper_trade_log
                                WHERE symbol = %s AND side = 'BUY' AND status = 'OPEN'
                                ORDER BY created_at ASC LIMIT 1
                            """, (sym,))
                            open_trade = cur.fetchone()
                            if open_trade:
                                open_tid = open_trade['trade_id'] if isinstance(open_trade, dict) else open_trade[0]
                                close_res = executor.close_position(open_tid, price)
                                if close_res and close_res.get("lesson"):
                                    debriefing = f"\n\n📚 [자동 복기]: {close_res['lesson']}"
                    except Exception:
                        pass

                ratio_label = f" ({int(ratio*100)}%)" if ratio < 1.0 else ""
                msg = f"{sym} {side_upper}{ratio_label} {qty:,.0f}주 체결 완료 (@${price:,.2f}){debriefing}"
                return {"ok": True, "message": msg, "result": trade_res}
            finally:
                executor.close_db()

        return await loop.run_in_executor(None, _do_execute)

    except Exception as e:
        return {"ok": False, "message": f"체결 실패: {e}", "result": ""}