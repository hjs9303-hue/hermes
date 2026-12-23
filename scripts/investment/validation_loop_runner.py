#!/usr/bin/env python3
"""
Validation Loop Runner — 투자 판단 검증 루프 완전 자동화 오케스트레이터

[자동화 흐름]
1. 기회 감지 (스케줄/이벤트 기반) → investment_opportunity 등록
2. 판단 생성 (InvestmentJudge) → decision_log 등록
3. 모의 체결 (PaperExecutor) → paper_trade_log OPEN
4. 실시간 감시 (TP/SL 도달 시 자동 청산) → signal_outcome 기록
5. 검증 및 학습 (ValidationLoop) → 패턴 추출 → 가중치 업데이트
6. 실시간 WebSocket 브로드캐스트 → 대시보드/텔레그램 알림

[스케줄]
- 기회 감지: 매 15분 (장중) / 1시간 (장외)
- TP/SL 감시: 매 30초
- 검증/학습: 매 1시간
- 포트폴리오 리밸런싱: 일 1회 (06:00)
"""

import json
import logging
import sys
import time
import threading
import signal
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Any
from dataclasses import dataclass, asdict

import psycopg2
from psycopg2.extras import RealDictCursor

# 프로젝트 루트 설정
HERMES_HOME = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config
from scripts.investment.investment_validation_loop import (
    get_db, DB_CONFIG, fetch_current_price,
    OpportunityDetector, InvestmentJudge, PaperExecutor, ValidationLoop,
    init_db
)

# 로깅 설정
LOG_DIR = HERMES_HOME / "logs" / "investment"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "validation_loop_runner.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("VALIDATION_LOOP_RUNNER")

# 전역 상태
RUNNING = True
RUNNER_STATE = {
    "started_at": None,
    "last_scan": None,
    "last_tp_sl_check": None,
    "last_validation": None,
    "last_rebalance": None,
    "cycles_completed": 0,
    "trades_opened": 0,
    "trades_closed": 0,
    "errors": 0
}


@dataclass
class RunnerConfig:
    """러너 설정"""
    # 스캔 주기 (초)
    scan_interval_market_hours: int = 900      # 15분 (장중)
    scan_interval_after_hours: int = 3600      # 1시간 (장외)
    tp_sl_check_interval: int = 30             # 30초
    validation_interval: int = 3600            # 1시간
    rebalance_time: str = "06:00"              # 매일 06:00
    
    # 분석 설정
    watchlist: List[str] = None
    min_confidence: float = 0.60
    max_positions: int = 10
    default_tp_pct: float = 10.0
    default_sl_pct: float = -5.0
    position_size_pct: float = 0.10  # 계좌의 10% per position
    
    # 자동화 범위
    auto_execute: bool = True        # 판단 시 자동 체결
    auto_tp_sl: bool = True          # TP/SL 자동 감시
    auto_validate: bool = True       # 검증 자동 실행
    auto_learn: bool = True          # 패턴 학습 자동 실행
    
    def __post_init__(self):
        if self.watchlist is None:
            self.watchlist = [
                "005930.KS", "000660.KS", "035420.KS", "035720.KS",  # 삼성전자, SK하이닉스, NAVER, 카카오
                "NVDA", "AAPL", "MSFT", "GOOGL", "TSLA", "AMZN",     # 미주 대형주
                "BTC-USD", "ETH-USD",                                # 코인
                "SPY", "QQQ"                                        # ETF
            ]


def is_market_hours() -> bool:
    """한국/미국 장시간 여부 판단 (간단 버전)"""
    now = datetime.now(timezone.utc)
    # 한국장: 00:00-06:30 UTC (09:00-15:30 KST)
    # 미국장: 13:30-20:00 UTC (09:30-16:00 EST)
    kr_open = 0 <= now.hour < 6 or (now.hour == 6 and now.minute <= 30)
    us_open = 13 <= now.hour < 20
    return kr_open or us_open


def get_scan_interval(config: RunnerConfig) -> int:
    """현재 시간에 따른 스캔 간격 반환"""
    return config.scan_interval_market_hours if is_market_hours() else config.scan_interval_after_hours


class ValidationLoopRunner:
    """완전 자동화 검증 루프 러너"""
    
    def __init__(self, config: RunnerConfig = None):
        self.config = config or RunnerConfig()
        self.detector = OpportunityDetector()
        self.judge = InvestmentJudge()
        self.executor = PaperExecutor()
        self.validator = ValidationLoop()
        
        # 상태
        self._stop_event = threading.Event()
        self._threads = []
        
        # DB 초기화
        init_db()
        logger.info("ValidationLoopRunner 초기화 완료")
    
    def _get_analysis_for_ticker(self, ticker: str) -> Optional[Dict]:
        """티커 분석 실행 (기존 분석 엔진 연동)"""
        try:
            # trading_strategy_engine 우선 시도
            from scripts.investment.trading_strategy_engine import build_trading_strategy_briefing
            result = build_trading_strategy_briefing(ticker)
            if result:
                return {
                    "ticker": ticker,
                    "signal_direction": 1 if "매수" in str(result) else -1 if "매도" in str(result) else 0,
                    "proposal": "BUY" if "매수" in str(result) else "SELL" if "매도" in str(result) else "HOLD",
                    "confidence": 0.75,
                    "reasoning": str(result)[:500],
                    "target_price": result.get("target_price") if isinstance(result, dict) else None,
                    "entry_price": fetch_current_price(ticker),
                    "chart_pattern": "auto",
                    "market_condition": "normal",
                    "trading_method": "trading_strategy_engine",
                    "trigger_detail": {"source": "trading_strategy_engine"},
                    "trigger_reason": "자동 스캔 신호 감지"
                }
        except Exception as e:
            logger.debug(f"trading_strategy_engine 실패 {ticker}: {e}")
        
        try:
            # 차트 분석 엔진 폴백
            from scripts.investment.stock_technical_report_engine import analyze_stock_technical
            result = analyze_stock_technical(ticker)
            if result:
                return {
                    "ticker": ticker,
                    "signal_direction": result.get("signal", 0),
                    "proposal": "BUY" if result.get("signal", 0) > 0 else "SELL" if result.get("signal", 0) < 0 else "HOLD",
                    "confidence": 0.65,
                    "reasoning": result.get("summary", "차트 분석 기반 신호")[:500],
                    "target_price": result.get("target_price"),
                    "entry_price": fetch_current_price(ticker),
                    "chart_pattern": result.get("pattern", "unknown"),
                    "market_condition": result.get("trend", "normal"),
                    "trading_method": "technical_analysis",
                    "trigger_detail": {"source": "technical_analysis"},
                    "trigger_reason": "기술적 분석 신호"
                }
        except Exception as e:
            logger.debug(f"technical_analysis 실패 {ticker}: {e}")
        
        return None
    
    def run_scan_cycle(self) -> Dict:
        """기회 감지 → 판단 → 체결 한 사이클 실행"""
        results = {"scanned": 0, "opportunities": 0, "decisions": 0, "trades": 0, "errors": 0}
        
        for ticker in self.config.watchlist:
            try:
                results["scanned"] += 1
                
                # 1. 분석 실행
                analysis = self._get_analysis_for_ticker(ticker)
                if not analysis:
                    continue
                
                # 신뢰도 필터
                if analysis.get("confidence", 0) < self.config.min_confidence:
                    continue
                
                # HOLD는 스킵
                if analysis.get("proposal") == "HOLD":
                    continue
                
                # 2. 기회 등록
                price = analysis.get("entry_price") or fetch_current_price(ticker)
                if not price:
                    continue
                
                opp = self.detector.register(
                    ticker=ticker,
                    trigger_type=analysis.get("trading_method", "auto"),
                    trigger_detail=analysis.get("trigger_detail"),
                    price_at_detection=price,
                    analysis_result=analysis,
                    trigger_reason=analysis.get("trigger_reason"),
                    importance=1
                )
                results["opportunities"] += 1
                
                # 3. 판단 생성
                decision = self.judge.judge(
                    opportunity_id=opp["opportunity_id"],
                    ticker=ticker,
                    analysis_result=analysis,
                    price_at_detection=price,
                    trading_method=analysis.get("trading_method", "auto"),
                    confidence=analysis.get("confidence")
                )
                results["decisions"] += 1
                
                # 4. 자동 체결 (설정 시)
                if self.config.auto_execute:
                    trade = self._auto_execute(decision, analysis, price)
                    if trade and trade.get("status") == "OPEN":
                        results["trades"] += 1
                        RUNNER_STATE["trades_opened"] += 1
                
            except Exception as e:
                results["errors"] += 1
                RUNNER_STATE["errors"] += 1
                logger.error(f"스캔 사이클 오류 {ticker}: {e}")
        
        RUNNER_STATE["last_scan"] = datetime.now(timezone.utc).isoformat()
        RUNNER_STATE["cycles_completed"] += 1
        return results
    
    def _auto_execute(self, decision: Dict, analysis: Dict, price: float) -> Optional[Dict]:
        """자동 모의 체결 실행"""
        try:
            # 포트폴리오 현황 확인
            portfolio = self.executor.portfolio_status()
            if not portfolio:
                return None
            
            cash = float(portfolio.get("cash", 0))
            positions = portfolio.get("positions", {})
            
            # 최대 포지션 수 체크
            if len(positions) >= self.config.max_positions:
                return None
            
            # 포지션 크기 계산 (계좌의 position_size_pct %)
            position_value = cash * self.config.position_size_pct
            if position_value < 10000:  # 최소 1만원
                return None
            
            quantity = position_value / price
            if quantity <= 0:
                return None
            
            # 체결 실행
            trade = self.executor.execute(
                decision_id=decision["decision_id"],
                ticker=analysis["ticker"],
                side=decision["proposal"],
                quantity=quantity,
                price=price,
                strategy_id=analysis.get("trading_method", "auto"),
                opportunity_id=decision.get("opportunity_id"),
                expected_target=analysis.get("target_price"),
                expected_stop=float(price) * (1 + self.config.default_sl_pct/100) if decision["proposal"] == "BUY" else float(price) * (1 - self.config.default_sl_pct/100),
                confidence=decision.get("confidence", 0),
                reason=analysis.get("reasoning")
            )
            
            if trade and trade.get("status") == "OPEN":
                # WebSocket 브로드캐스트
                self._broadcast_trade_opened(decision, analysis, price, trade)
                logger.info(f"자동 체결: {decision['proposal']} {analysis['ticker']} {quantity:.4f} @ ${price:,.2f}")
            
            return trade
            
        except Exception as e:
            logger.error(f"자동 체결 실패: {e}")
            return None
    
    def run_tp_sl_check(self) -> List[Dict]:
        """TP/SL 자동 감시 및 청산"""
        if not self.config.auto_tp_sl:
            return []
        
        closed = self.executor.check_and_trigger_sl_tp(
            default_tp_pct=self.config.default_tp_pct,
            default_sl_pct=self.config.default_sl_pct
        )
        
        if closed:
            RUNNER_STATE["trades_closed"] += len(closed)
            RUNNER_STATE["last_tp_sl_check"] = datetime.now(timezone.utc).isoformat()
            for c in closed:
                logger.info(f"자동 청산: {c['ticker']} {c.get('reason')} PnL={c.get('pnl_pct', 0):+.2f}%")
        
        return closed
    
    def run_validation_cycle(self) -> Dict:
        """미결 판단 검증 및 학습"""
        if not self.config.auto_validate:
            return {"validated": 0}
        
        result = self.validator.validate_pending(hours=24)
        RUNNER_STATE["last_validation"] = datetime.now(timezone.utc).isoformat()
        return result
    
    def run_pattern_learning(self) -> Dict:
        """승패 패턴 분석 → 가중치 업데이트 (학습)"""
        if not self.config.auto_learn:
            return {"patterns": 0}
        
        try:
            conn = get_db()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 최근 30일 완료된 트레이드 분석
                cur.execute("""
                    SELECT 
                        ptl.strategy_id,
                        ptl.side,
                        so.is_correct,
                        so.pnl_1d_pct,
                        ptl.reason,
                        COUNT(*) OVER (PARTITION BY ptl.strategy_id) as strategy_count
                    FROM paper_trade_log ptl
                    JOIN signal_outcome so ON ptl.trade_id = so.source_key
                    WHERE ptl.status = 'CLOSED'
                      AND ptl.closed_at >= NOW() - INTERVAL '30 days'
                      AND so.is_correct IS NOT NULL
                """)
                trades = cur.fetchall()
                
                if not trades:
                    conn.close()  # [keyring-fix 2026-12-14] 조기 반환에서 커넥션 누수 방지
                    return {"patterns": 0, "message": "분석할 트레이드 없음"}
                
                # 전략별 승률/평균손익 계산
                strategy_stats = {}
                for t in trades:
                    sid = t["strategy_id"] or "unknown"
                    if sid not in strategy_stats:
                        strategy_stats[sid] = {"wins": 0, "losses": 0, "total_pnl": 0, "count": 0}
                    
                    if t["is_correct"]:
                        strategy_stats[sid]["wins"] += 1
                    else:
                        strategy_stats[sid]["losses"] += 1
                    strategy_stats[sid]["total_pnl"] += float(t["pnl_1d_pct"] or 0)
                    strategy_stats[sid]["count"] += 1
                
                # 가중치 업데이트 로직 (메타데이터 테이블에 저장)
                for sid, stats in strategy_stats.items():
                    if stats["count"] < 3:
                        continue
                    win_rate = stats["wins"] / stats["count"]
                    avg_pnl = stats["total_pnl"] / stats["count"]
                    
                    # 가중치: 승률 0.5 + 평균손익/100 * 0.5 (0.0~1.0 범위)
                    weight = max(0.1, min(1.0, win_rate * 0.5 + (avg_pnl / 100) * 0.5))
                    
                    cur.execute("""
                        INSERT INTO strategy_weights (strategy_id, weight, win_rate, avg_pnl, sample_count, updated_at)
                        VALUES (%s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (strategy_id) DO UPDATE SET
                            weight = EXCLUDED.weight,
                            win_rate = EXCLUDED.win_rate,
                            avg_pnl = EXCLUDED.avg_pnl,
                            sample_count = EXCLUDED.sample_count,
                            updated_at = NOW()
                    """, (sid, weight, win_rate, avg_pnl, stats["count"]))
                
                conn.commit()
                conn.close()
                
                logger.info(f"패턴 학습 완료: {len(strategy_stats)}개 전략 가중치 업데이트")
                return {"patterns": len(strategy_stats), "strategies": list(strategy_stats.keys())}
                
        except Exception as e:
            logger.error(f"패턴 학습 오류: {e}")
            return {"patterns": 0, "error": str(e)}
    
    def run_daily_rebalance(self) -> Dict:
        """일일 포트폴리오 리밸런싱"""
        RUNNER_STATE["last_rebalance"] = datetime.now(timezone.utc).isoformat()
        
        portfolio = self.executor.portfolio_status()
        if not portfolio:
            return {"rebalanced": False, "reason": "포트폴리오 없음"}
        
        # 현금 비중 확인 및 리밸런싱 로직
        cash = portfolio.get("cash", 0)
        initial = portfolio.get("initial_cash", 100_000_000)
        cash_ratio = cash / initial if initial > 0 else 1.0
        
        logger.info(f"일일 리밸런싱: 현금 {cash:,.0f}원 ({cash_ratio:.1%}), 포지션 {len(portfolio.get('positions', {}))}개")
        
        return {
            "rebalanced": True,
            "cash": cash,
            "cash_ratio": cash_ratio,
            "positions": len(portfolio.get("positions", {}))
        }
    
    def _broadcast_trade_opened(self, decision: Dict, analysis: Dict, price: float, trade: Dict):
        """WebSocket 브로드캐스트 (대시보드 실시간 업데이트)"""
        try:
            import requests
            import threading
            
            payload = {
                "type": "investment_trade_opened",
                "timestamp": time.time(),
                "data": {
                    "trade_id": trade["trade_id"],
                    "ticker": analysis["ticker"],
                    "side": decision["proposal"],
                    "price": price,
                    "quantity": trade.get("quantity", 0),
                    "decision_id": decision["decision_id"],
                    "confidence": decision.get("confidence"),
                    "strategy": analysis.get("trading_method")
                }
            }
            
            threading.Thread(
                target=lambda: requests.post(
                    "http://127.0.0.1:8082/api/action/trigger",
                    json={"action": "ws_broadcast", "event": "trade_opened", "payload": payload},
                    timeout=1
                ),
                daemon=True
            ).start()
        except Exception:
            pass
    
    def get_status(self) -> Dict:
        """러너 상태 반환"""
        portfolio = self.executor.portfolio_status()
        return {
            "running": RUNNING,
            "state": RUNNER_STATE,
            "config": asdict(self.config),
            "portfolio": portfolio,
            "is_market_hours": is_market_hours(),
            "next_scan_in": get_scan_interval(self.config)
        }
    
    def start(self):
        """러너 시작 (백그라운드 스레드들)"""
        RUNNER_STATE["started_at"] = datetime.now(timezone.utc).isoformat()
        RUNNING = True
        self._stop_event.clear()
        
        logger.info("=== Validation Loop Runner 시작 ===")
        logger.info(f"설정: watchlist={len(self.config.watchlist)}개, auto_execute={self.config.auto_execute}")
        
        # 스캔 스레드
        def scan_loop():
            while not self._stop_event.is_set():
                interval = get_scan_interval(self.config)
                logger.info(f"스캔 사이클 시작 (간격: {interval}초)")
                result = self.run_scan_cycle()
                logger.info(f"스캔 완료: {result}")
                
                # 인터벌만큼 대기 (중단 가능)
                for _ in range(interval):
                    if self._stop_event.wait(1):
                        break
        
        # TP/SL 감시 스레드
        def tp_sl_loop():
            while not self._stop_event.is_set():
                self.run_tp_sl_check()
                for _ in range(self.config.tp_sl_check_interval):
                    if self._stop_event.wait(1):
                        break
        
        # 검증/학습 스레드
        def validation_loop():
            while not self._stop_event.is_set():
                if self.config.auto_validate:
                    self.run_validation_cycle()
                if self.config.auto_learn:
                    self.run_pattern_learning()
                for _ in range(self.config.validation_interval):
                    if self._stop_event.wait(1):
                        break
        
        # 리밸런싱 스레드 (매일 설정된 시간에)
        def rebalance_loop():
            while not self._stop_event.is_set():
                now = datetime.now()
                target = datetime.strptime(self.config.rebalance_time, "%H:%M").replace(
                    year=now.year, month=now.month, day=now.day
                )
                if now > target:
                    target += timedelta(days=1)
                wait_sec = (target - now).total_seconds()
                
                logger.info(f"다음 리밸런싱: {target.strftime('%Y-%m-%d %H:%M')} (약 {wait_sec/3600:.1f}시간 후)")
                
                for _ in range(int(wait_sec)):
                    if self._stop_event.wait(1):
                        break
                
                if not self._stop_event.is_set():
                    self.run_daily_rebalance()
        
        # 스레드 시작
        self._threads = [
            threading.Thread(target=scan_loop, daemon=True, name="scan-loop"),
            threading.Thread(target=tp_sl_loop, daemon=True, name="tp-sl-loop"),
            threading.Thread(target=validation_loop, daemon=True, name="validation-loop"),
            threading.Thread(target=rebalance_loop, daemon=True, name="rebalance-loop")
        ]
        
        for t in self._threads:
            t.start()
        
        logger.info("모든 백그라운드 스레드 시작됨")
    
    def stop(self):
        """러너 중지"""
        global RUNNING
        RUNNING = False
        self._stop_event.set()
        
        for t in self._threads:
            t.join(timeout=5)
        
        self.detector.close()
        self.judge.close()
        self.executor.close_db()
        self.validator.conn.close()
        
        logger.info("Validation Loop Runner 중지됨")


def signal_handler(signum, frame):
    """시그널 핸들러"""
    logger.info(f"시그널 수신: {signum}, 종료 중...")
    if 'runner' in globals():
        runner.stop()
    sys.exit(0)


def main():
    """메인 엔트리포인트"""
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    config = RunnerConfig(
        auto_execute=True,
        auto_tp_sl=True,
        auto_validate=True,
        auto_learn=True,
        watchlist=[
            "005930.KS", "000660.KS", "035420.KS", "035720.KS",
            "NVDA", "AAPL", "MSFT", "GOOGL", "TSLA",
            "BTC-USD", "ETH-USD", "SPY", "QQQ"
        ]
    )
    
    global runner
    runner = ValidationLoopRunner(config)
    
    try:
        runner.start()
        logger.info("Runner 실행 중... (Ctrl+C로 종료)")
        
        # 메인 스레드 대기
        while RUNNING:
            time.sleep(10)
            
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt 수신")
    finally:
        runner.stop()


if __name__ == "__main__":
    main()
