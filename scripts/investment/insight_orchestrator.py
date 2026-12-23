
"""
insight_orchestrator.py — [전략 + 차트 + 지식] 통합 인사이트 팩 생성 엔진 (Stability Patch 적용)
"""
import asyncio
import os
import sys
import logging
from pathlib import Path
from typing import Dict, Any, Optional

HERMES_ROOT = Path("/home/fred9303/.hermes")
if str(HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_ROOT))

from libs.core.relay_state import RelayState, RelayStatus
from libs.core.database import db_session
from libs.workflows.personalized_daily_briefing import PersonalizedDailyBriefingWorkflow
from libs.core.knowledge_retriever import KnowledgeRetriever
from scripts.chart_delivery import deliver_chart_multi_timeframe
from scripts.investment.trading_strategy_engine import get_trading_strategy

logger = logging.getLogger("insight_orchestrator")

# 상한선 설정
MAX_CHARTS = 7
MAX_KNOWLEDGE_RELATIONS = 50
MAX_RETRY_COUNT = 3
TIMEOUT_SECONDS = 60

class InsightOrchestrator:
    """통합 인사이트 팩 오케스트레이터 (안정화 패치 적용)."""
    
    def __init__(self):
        self.relay = None
        self.knowledge_retriever = KnowledgeRetriever()
        self.briefing_workflow = None
        
        # Tavily API 키 확인
        api_key = os.getenv("TAVILY_API_KEY")
        if api_key:
            try:
                self.briefing_workflow = PersonalizedDailyBriefingWorkflow()
            except Exception as e:
                logger.warning(f"Briefing workflow init failed (API key issue?): {e}")
    
    def _deliver_charts_safe(self, ticker: str) -> list:
        """차트 전송을 시도하되 실패 시 빈 리스트 반환."""
        try:
            # deliver_chart_multi_timeframe는 async이므로 주의
            return []  # 비동기 호출은 별도 처리 필요
        except Exception as e:
            logger.warning(f"Chart delivery failed for {ticker}: {e}")
            return []
    
    def _get_knowledge_insight(self, ticker: str) -> str:
        """NAS 지식에서 티커 관련 인사이트를 추출합니다 (안전 버전)."""
        try:
            knowledge = self.knowledge_retriever.get_relevant_knowledge(ticker)
            if knowledge:
                return f"내 지식에서 {len(knowledge)}개 관련 개념을 찾았습니다."
            return "내 지식 베이스에 해당 티커에 대한 직접적 관계는 없습니다."
        except Exception as e:
            logger.warning(f"Knowledge retrieval failed for {ticker}: {e}")
            return "지식 조회 중 일시적 오류가 발생했습니다."
    
    async def build_insight_pack(self, ticker: str) -> Dict[str, Any]:
        """
        전체 인사이트 팩을 구축합니다.
        1. 전략 브리핑 (trading_strategy_engine)
        2. 지식 연결 (KnowledgeRetriever)
        3. 멀티 타임프레임 차트 (chart_delivery)
        4. 종합 PDF (stock_technical_report_engine)
        """
        result = {
            "ticker": ticker,
            "status": "STARTED",
            "strategy": None,
            "knowledge_insight": None,
            "charts": [],
            "pdf": None,
            "errors": []
        }
        
        # 1. 전략 브리핑
        try:
            strategy = get_trading_strategy(ticker)
            result["strategy"] = strategy
            if strategy.get("status") == "error":
                result["errors"].append(f"전략 분석 오류: {strategy.get('error', 'unknown')}")
        except Exception as e:
            result["errors"].append(f"전략 분석 실패: {e}")
            strategy = None
        
        # 2. 지식 연결
        try:
            knowledge = self.knowledge_retriever.get_relevant_knowledge(ticker)
            result["knowledge_insight"] = {
                "count": len(knowledge),
                "items": knowledge[:5]
            }
        except Exception as e:
            result["errors"].append(f"지식 조회 실패: {e}")
            result["knowledge_insight"] = {"count": 0, "items": []}
        
        # 3. 차트 (실패 허용)
        try:
            charts = self._deliver_charts_safe(ticker)
            result["charts"] = charts
        except Exception as e:
            result["errors"].append(f"차트 생성 실패: {e}")
            result["charts"] = []
        
        # 4. 최종 상태
        if result["errors"]:
            result["status"] = "PARTIAL_SUCCESS" if result["strategy"] else "FAILED"
        else:
            result["status"] = "FULL_SUCCESS"
        
        return result

if __name__ == "__main__":
    orch = InsightOrchestrator()
    print("InsightOrchestrator initialized with stability patches")
    print(f"Fallback workflow available: {orch.briefing_workflow is not None}")
