#!/usr/bin/env python3
"""
Pattern Miner - 완료된 트레이드에서 패턴 자동 추출 → concepts 업데이트
"""

from __future__ import annotations

import sys
import json
import re
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

HERMES_HOME = Path(__file__).resolve().parents[1]
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))
    sys.path.insert(0, str(HERMES_HOME.parent))  # /home/fred9303/.hermes

from scripts.investment.invest_db import get_db, get_pg_db
from scripts.investment.invest_config import MOCK_DB


class PatternMiner:
    """완료된 트레이드에서 패턴 자동 추출 → concepts 업데이트"""
    
    def __init__(self, min_sample: int = 3, min_win_rate: float = 0.0):
        self.min_sample = min_sample
        self.min_win_rate = min_win_rate
    
    def _extract_pattern_key(self, row: dict) -> str:
        """트레이드에서 패턴 키 생성"""
        parts = []
        
        method = row.get('trading_method', '')
        if method:
            parts.append(f"method:{method}")
        
        pattern = row.get('chart_pattern', '')
        if pattern:
            parts.append(f"pattern:{pattern}")
        
        market_cond = row.get('market_condition', '')
        if market_cond:
            parts.append(f"regime:{market_cond}")
        
        # reasoning에서 키워드 추출
        reasoning = row.get('reasoning', '')
        if reasoning:
            keywords = self._extract_keywords(reasoning)
            if keywords:
                parts.append(f"kw:{','.join(keywords)}")
        
        return '|'.join(parts) if parts else 'unknown'
    
    def _extract_keywords(self, text: str) -> list:
        """추론 텍스트에서 핵심 키워드 추출"""
        patterns = [
            r'볼린저\s*밴드',
            r'RSI\s*\d*',
            r'이평\s*\d*',
            r'EMA\s*\d*',
            r'MACD',
            r'피보나치',
            r'피봇',
            r'지지\s*선',
            r'저항\s*선',
            r'추세\s*선',
            r'채널',
            r'다이버전스',
            r'돌파',
            r'리테스트',
            r'캔들\s*패턴',
            r'거래량',
            r'갭',
            r'윌리엄스',
            r'스토캐스틱',
            r'이동평균',
        ]
        found = []
        for pat in patterns:
            if re.search(pat, text, re.IGNORECASE):
                found.append(pat.replace(r'\s*', '').replace(r'\d*', ''))
        return found[:3]  # 최대 3개
    
    def _get_market_regime_at_time(self, ticker: str, entry_time: datetime) -> str:
        """진입 시점 시장 국면 추정 (간이)"""
        # 실제로는 market_thermometer나 별도 지표 필요
        return 'unknown'
    
    def mine_completed_trades(self, days: int = 30, dry_run: bool = False) -> dict:
        """최근 N일 완료 트레이드에서 패턴 마이닝"""
        patterns = defaultdict(lambda: {
            'wins': 0, 'losses': 0, 'total_pnl': 0.0, 'count': 0,
            'trades': [], 'tickers': set(), 'methods': set()
        })
        
        from scripts.investment.invest_db import get_pg_db
        with get_pg_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT t.trade_id, t.symbol, t.side, t.price, t.price, t.quantity, t.status, t.closed_pnl_pct,
                       t.created_at, t.closed_at, t.decision_id, t.strategy_id,
                       d.reasoning, d.trading_method, d.chart_pattern, d.market_condition,
                       d.confidence, d.decision_price, d.proposal
                FROM paper_trade_log t
                JOIN decision_log d ON t.decision_id::bigint = d.id
                WHERE t.status = 'CLOSED' 
                  AND t.created_at >= NOW() - INTERVAL '%s days'
                  AND t.closed_pnl_pct IS NOT NULL
                  AND t.decision_id IS NOT NULL
            """, (days,))
            trades = cur.fetchall()
        
        if not trades:
            return {"analyzed_trades": 0, "patterns_found": 0, "patterns": {}, "message": f"최근 {days}일 완료된 트레이드 없음"}
        
        for row in trades:
            trade_id, ticker, side, entry_price, exit_price, qty, status, pnl_pct, opened_at, closed_at, decision_id, strategy_id, reasoning, trading_method, chart_pattern, market_condition, confidence, decision_price, proposal = row
            
            pattern_key = self._extract_pattern_key({
                'trading_method': trading_method,
                'chart_pattern': chart_pattern,
                'market_condition': market_condition,
                'reasoning': reasoning
            })
            
            p = patterns[pattern_key]
            p['count'] += 1
            p['total_pnl'] += float(pnl_pct) if pnl_pct else 0
            p['tickers'].add(ticker)
            p['methods'].add(trading_method)
            p['trades'].append({
                'trade_id': trade_id,
                'ticker': ticker,
                'pnl_pct': float(pnl_pct) if pnl_pct else 0,
                'side': side,
                'confidence': float(confidence) if confidence else 0
            })
            
            if pnl_pct and float(pnl_pct) > 0:
                p['wins'] += 1
            else:
                p['losses'] += 1
        
        # 필터링 및 통계 계산
        results = {}
        for key, stat in patterns.items():
            if stat['count'] < self.min_sample:
                continue
            
            win_rate = stat['wins'] / stat['count']
            if win_rate < self.min_win_rate:
                continue
            
            avg_return = stat['total_pnl'] / stat['count']
            
            results[key] = {
                'pattern_key': key,
                'sample_size': stat['count'],
                'wins': stat['wins'],
                'losses': stat['losses'],
                'win_rate': round(win_rate, 4),
                'avg_return_pct': round(avg_return, 2),
                'total_pnl_pct': round(stat['total_pnl'], 2),
                'tickers': list(stat['tickers']),
                'methods': list(stat['methods']),
                'recent_trades': stat['trades'][-5:]  # 최근 5개
            }
        
        if not dry_run and results:
            self._upsert_patterns(results)
        
        return {
            "analyzed_trades": len(trades),
            "patterns_found": len(results),
            "patterns": results
        }
    
    def _upsert_patterns(self, patterns: dict):
        """패턴을 concepts 테이블에 업서트"""
        from scripts.investment.invest_db import get_pg_db
        with get_pg_db() as conn:
            cur = conn.cursor()
            
            for key, stat in patterns.items():
                concept_name = f"자동발굴: {key}"
                definition = (
                    f"자동 패턴 마이닝으로 발견된 트레이드 패턴. "
                    f"샘플 {stat['sample_size']}건, 승률 {stat['win_rate']*100:.1f}%, "
                    f"평균 수익률 {stat['avg_return_pct']:.2f}%. "
                    f"관련 종목: {', '.join(stat['tickers'][:5])}. "
                    f"전략: {', '.join(stat['methods'])}. "
                    f"최종 업데이트: {datetime.now().strftime('%Y-%m-%d')}"
                )
                
                # 기존 concept 확인
                cur.execute(
                    "SELECT concept_id FROM concepts WHERE name = %s",
                    (concept_name,)
                )
                existing = cur.fetchone()
                
                if existing:
                    cur.execute("""
                        UPDATE concepts 
                        SET definition = %s, updated_at = NOW()
                        WHERE concept_id = %s
                    """, (definition, existing[0]))
                else:
                    cur.execute("""
                        INSERT INTO concepts (name, domain, definition, source, metadata, created_at, updated_at)
                        VALUES (%s, %s, %s, %s, %s, NOW(), NOW())
                        RETURNING concept_id
                    """, (
                        concept_name,
                        'auto_pattern',
                        definition,
                        'pattern_miner',
                        json.dumps(stat, ensure_ascii=False)
                    ))
            
            conn.commit()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Pattern Miner - 완료 트레이드에서 패턴 자동 추출")
    parser.add_argument("--days", type=int, default=30, help="분석 기간 (일)")
    parser.add_argument("--min-sample", type=int, default=3, help="최소 표본 수")
    parser.add_argument("--min-win-rate", type=float, default=0.0, help="최소 승률 (0.0-1.0)")
    parser.add_argument("--dry-run", action="store_true", help="DB 저장 없이 분석만 수행")
    args = parser.parse_args()
    
    miner = PatternMiner(min_sample=args.min_sample, min_win_rate=args.min_win_rate)
    result = miner.mine_completed_trades(days=args.days, dry_run=args.dry_run)
    
    print(f"=== Pattern Miner 결과 ===")
    print(f"분석 트레이드: {result['analyzed_trades']}건")
    print(f"발견 패턴: {result['patterns_found']}개")
    
    if result.get('patterns'):
        for key, stat in sorted(result['patterns'].items(), key=lambda x: x[1]['win_rate'], reverse=True):
            print(f"\n  패턴: {key}")
            print(f"    샘플: {stat['sample_size']} | 승률: {stat['win_rate']*100:.1f}% | 평균수익: {stat['avg_return_pct']:.2f}%")
            print(f"    종목: {', '.join(stat['tickers'][:5])}")
            print(f"    전략: {', '.join(stat['methods'])}")
    else:
        print("  조건에 맞는 패턴 없음 (min_sample 또는 min_win_rate 조정 필요)")


if __name__ == "__main__":
    main()