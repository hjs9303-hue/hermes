#!/usr/bin/env python3
"""
Hermes Backtest Performance Calculator
signal_outcome 데이터를 기반으로 전략의 성과를 계산한다.
(Phase 3 원칙 준수: 투자 로직 변경 없음, 오직 분석 및 기록만 수행)
"""

import logging
from datetime import datetime, timedelta
from sqlalchemy import text
from libs.core.database import db_session
import pandas as pd

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("BacktestCalculator")

class BacktestAnalyzer:
    def __init__(self, start_date: str, end_date: str):
        self.start_date = start_date
        self.end_date = end_date
        self.df = None

    def load_data(self):
        """DB 에서 신호 및 결과 데이터를 불러온다."""
        with db_session() as sess:
            query = text("""
            SELECT 
                ticker, signal_direction, entry_price, 
                pnl_1d_pct, pnl_3d_pct, pnl_7d_pct,
                is_correct, source_key
            FROM signal_outcome
            WHERE entry_time BETWEEN :start AND :end
            AND is_correct IS NOT NULL -- 결과가 확정된 것만
            """)
            result = sess.execute(query, {"start": self.start_date, "end": self.end_date})
            rows = result.fetchall()
            
            if not rows:
                logger.warning(f"No completed signals found between {self.start_date} and {self.end_date}.")
                return False

            cols = ['ticker', 'direction', 'entry_price', 'pnl_1d', 'pnl_3d', 'pnl_7d', 'is_correct', 'source']
            self.df = pd.DataFrame(rows, columns=cols)
            return True

    def calculate_metrics(self):
        """주요 성과 지표를 계산한다."""
        if self.df is None or self.df.empty:
            return {}

        # 1. 기본 통계
        total_trades = len(self.df)
        wins = self.df[self.df['is_correct'] == True].shape[0]
        win_rate = (wins / total_trades) * 100
        
        # 2. 수익률 (7 일 기준 가정)
        avg_return = self.df['pnl_7d'].mean()
        total_return = self.df['pnl_7d'].sum()
        
        # 3. 위험 지표 (MDD)
        cum_returns = self.df['pnl_7d'].cumsum()
        peak = cum_returns.cummax()
        drawdown = (cum_returns - peak) / (peak + 1e-9)
        max_drawdown = drawdown.min() * 100
        
        # 4. 소스별 성과 (Lineage)
        source_perf = self.df.groupby('source').agg({
            'is_correct': ['count', 'mean'],
            'pnl_7d': 'mean'
        }).round(3)
        
        # 5. [추가] 이벤트 유형별 성과 (준비: events 조인 필요하나 현재는 source 까지)
        # 향후 events 테이블과 조인하여 'EARNINGS', 'MACRO' 등 분류 가능
        
        # 6. [추가] 신뢰도 보정 (Calibration) - 점수 구간별 승률
        # signal_score 컬럼이 필요하나 현재 스키마 확인 후 추가 예정
        # 현재는 생략
        
        return {
            "period": f"{self.start_date} ~ {self.end_date}",
            "total_trades": total_trades,
            "win_rate": f"{win_rate:.2f}%",
            "avg_return_7d": f"{avg_return:.2f}%",
            "total_return": f"{total_return:.2f}%",
            "max_drawdown": f"{max_drawdown:.2f}%",
            "source_performance": source_perf.to_dict() if not source_perf.empty else {}
        }

    def report(self):
        metrics = self.calculate_metrics()
        if not metrics:
            print("📉 No data to analyze.")
            return

        print("\n" + "="*40)
        print(f"📊 **HERMES BACKTEST REPORT**")
        print("="*40)
        print(f"📅 Period: {metrics['period']}")
        print(f"💼 Total Trades: {metrics['total_trades']}")
        print(f"🎯 Win Rate: {metrics['win_rate']}")
        print(f"📈 Avg Return (7d): {metrics['avg_return_7d']}")
        print(f"💰 Total Return: {metrics['total_return']}")
        print(f"📉 Max Drawdown: {metrics['max_drawdown']}")
        
        if metrics['source_performance']:
            print("\\n🏆 **Source Performance (Lineage)**")
            # 간단히 포맷팅하여 출력
            for src, data in metrics['source_performance'].items():
                 # data 는 dict 튜플 키를 가질 수 있음 (pandas multiindex)
                 win_col = ('mean', 'is_correct')
                 count_col = ('count', 'is_correct')
                 wr = data.get(win_col, 0) * 100
                 cnt = data.get(count_col, 0)
                 print(f"   - {src}: WinRate {wr:.1f}% (Count: {int(cnt)})")
        
        print("="*40)
        print("⚠️ Note: This is based on Mock Extractor (Baseline).")
        print("Compare with LLM Extractor in Phase 4.\n")

if __name__ == "__main__":
    # 예시: 지난 7 일간 데이터 분석 (실제 데이터가 쌓이면 기간 조정)
    # 현재는 테스트용이므로 최근 데이터 전체를 조회하도록 설정 가능
    end = datetime.now()
    start = end - timedelta(days=14) # 14 일치
    
    analyzer = BacktestAnalyzer(start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d'))
    if analyzer.load_data():
        analyzer.report()
    else:
        print("✅ Backtest infrastructure is ready. Waiting for data accumulation...")