#!/usr/bin/env python3
"""
Auto Executor - pending 판단 자동 실행 파이프라인
decision_log의 pending 상태 중 실행 조건 충족 시 paper_executor로 자동 주문
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from datetime import datetime, timedelta

HERMES_HOME = Path(__file__).resolve().parents[1]
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))
    sys.path.insert(0, str(HERMES_HOME.parent))  # /home/fred9303/.hermes

from scripts.investment.invest_db import get_db
from scripts.investment.invest_config import MOCK_DB
from scripts.investment.investment_validation_loop import PaperExecutor, fetch_current_price as fetch_price


class AutoExecutor:
    """pending 판단 자동 실행기"""
    
    def __init__(self, max_slippage_pct: float = 0.5, min_confidence: float = 0.5):
        self.executor = PaperExecutor()
        self.max_slippage_pct = max_slippage_pct
        self.min_confidence = min_confidence
    
    def _should_execute(self, decision: tuple, current_price: float) -> bool:
        """실행 조건 체크 - decision은 튜플"""
        # 튜플 언패킹
        dec_id, ticker, proposal, decision_price, confidence = decision[0], decision[1], decision[2], decision[3], decision[4]
        
        proposal = proposal.upper() if proposal else ''
        
        if not decision_price:
            return False
        if confidence < self.min_confidence:
            return False
        if proposal not in ('BUY', 'SELL'):
            return False
        
        # 슬리피지 체크
        slippage = abs(current_price - float(decision_price)) / float(decision_price) * 100
        if slippage > self.max_slippage_pct:
            return False
        
        return True
    
    def execute_pending(self, dry_run: bool = False) -> dict:
        """pending 중 실행 조건 충족된 것 자동 주문"""
        executed = []
        skipped = []
        errors = []
        
        from scripts.investment.invest_db import get_pg_db
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, ticker, proposal, decision_price, confidence, 
                       reasoning, trading_method, chart_pattern, market_condition, opportunity_id, qty
                FROM decision_log 
                WHERE execution_status = 'pending'
                  AND decision_price IS NOT NULL
                  AND (proposal = 'BUY' OR proposal = 'SELL')
                ORDER BY created_at ASC
            """)
            pending = cur.fetchall()
        
        if not pending:
            return {"executed": [], "skipped": [], "errors": [], "message": "실행 대기 중인 판단 없음"}
        
        for d in pending:
            dec_id, ticker, proposal, dec_price, confidence, reasoning, trading_method, chart_pattern, market_condition, opp_id, qty = d
            
            try:
                current_price = fetch_price(ticker)
                if not current_price:
                    skipped.append({"decision_id": dec_id, "ticker": ticker, "reason": "현재가 조회 실패"})
                    continue
                
                if not self._should_execute(d, current_price):
                    skipped.append({
                        "decision_id": dec_id, 
                        "ticker": ticker, 
                        "reason": f"조건 미충족 (현재가: {current_price:,.0f}, 판단가: {dec_price:,.0f}, 신뢰도: {confidence})"
                    })
                    continue
                
                if dry_run:
                    executed.append({
                        "decision_id": dec_id,
                        "ticker": ticker,
                        "side": proposal,
                        "price": current_price,
                        "qty": qty or 1,
                        "mode": "dry_run"
                    })
                    continue
                
                # 실제 실행
                result = self.executor.execute(
                    decision_id=dec_id,
                    ticker=ticker,
                    side=proposal,
                    quantity=qty or 1,
                    price=current_price,
                    strategy_id=trading_method,  # strategy_id 대신 trading_method 사용
                    opportunity_id=opp_id,
                    confidence=confidence,
                    reason=f"자동 실행: {reasoning[:100] if reasoning else 'auto'}"
                )
                
                if result.get('status') == 'OPEN':
                    # decision_log 상태 업데이트
                    from scripts.investment.invest_db import get_pg_db
                    with get_pg_db() as conn:
                        cur = conn.cursor()
                        cur.execute("""
                            UPDATE decision_log 
                            SET execution_status = 'executed',
                                execution_price = %s,
                                execution_time = NOW(),
                                trade_id = %s
                            WHERE id = %s
                        """, (current_price, result.get('trade_id'), dec_id))
                        conn.commit()
                    
                    executed.append({
                        "decision_id": dec_id,
                        "ticker": ticker,
                        "side": proposal,
                        "price": current_price,
                        "qty": qty or 1,
                        "trade_id": result.get('trade_id'),
                        "mode": "live"
                    })
                else:
                    errors.append({
                        "decision_id": dec_id,
                        "ticker": ticker,
                        "error": result.get('reason', '알 수 없는 오류')
                    })
                    
            except Exception as e:
                errors.append({
                    "decision_id": dec_id,
                    "ticker": ticker,
                    "error": str(e)
                })
        
        return {
            "executed": executed,
            "skipped": skipped,
            "errors": errors,
            "total_pending": len(pending),
            "executed_count": len(executed),
            "skipped_count": len(skipped),
            "error_count": len(errors)
        }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Auto Executor - pending 판단 자동 실행")
    parser.add_argument("--dry-run", action="store_true", help="실제 주문 없이 시뮬레이션만 수행")
    parser.add_argument("--max-slippage", type=float, default=0.5, help="최대 허용 슬리피지 (%%)")
    parser.add_argument("--min-confidence", type=float, default=0.5, help="최소 신뢰도")
    args = parser.parse_args()
    
    executor = AutoExecutor(
        max_slippage_pct=args.max_slippage,
        min_confidence=args.min_confidence
    )
    
    result = executor.execute_pending(dry_run=args.dry_run)
    
    print(f"=== Auto Executor 결과 ===")
    print(f"총 대기: {result['total_pending']}")
    print(f"실행됨: {result['executed_count']}")
    print(f"건너뜀: {result['skipped_count']}")
    print(f"오류: {result['error_count']}")
    
    if result['executed']:
        print("\n--- 실행된 주문 ---")
        for e in result['executed']:
            print(f"  {e['ticker']} {e['side']} @{e['price']:,.0f} x{e['qty']} (trade_id: {e.get('trade_id', 'N/A')})")
    
    if result['skipped']:
        print("\n--- 건너뛴 판단 ---")
        for s in result['skipped'][:5]:
            print(f"  {s['ticker']}: {s['reason']}")
        if len(result['skipped']) > 5:
            print(f"  ... 외 {len(result['skipped']) - 5}건")
    
    if result['errors']:
        print("\n--- 오류 ---")
        for err in result['errors']:
            print(f"  {err['ticker']} (id: {err['decision_id']}): {err['error']}")


if __name__ == "__main__":
    main()