#!/usr/bin/env python3
"""
Hermes Error Taxonomy Classifier
Golden Dataset (False Negatives) 을 분석하여 실패 원인을 자동 분류한다.
(Phase 3 원칙: 투자 로직 변경 없음, 오직 기록 및 분석만 수행)
"""

import logging
from sqlalchemy import text
from libs.core.database import db_session

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("ErrorTaxonomy")

def classify_errors():
    """
    분류되지 않은 False Negative 들을 분석하여 failure_reason 을 태깅한다.
    현재는 휴리스틱 (규칙 기반) 으로 분류하며, Phase 4 에서 LLM 이 재분류한다.
    """
    with db_session() as sess:
        # 1. 분류되지 않은 항목 조회
        query = text("""
        SELECT id, title, missed_category 
        FROM audit_false_negatives 
        WHERE failure_reason IS NULL
        LIMIT 100
        """)
        rows = sess.execute(query).fetchall()
        
        if not rows:
            logger.info("✅ All False Negatives are already classified.")
            return

        logger.info(f"🔍 Classifying {len(rows)} unclassified False Negatives...")
        
        count = 0
        for nid, title, category in rows:
            reason = "UNKNOWN"
            title_lower = title.lower() if title else ""
            
            # --- 휴리스틱 분류 규칙 (임시) ---
            # Phase 4 에서는 LLM 이 본문과 맥락을 분석하여 정밀 분류
            
            # 1. 기업명 인식 실패 (Ticker Mapping Fail)
            if category == 'EARNINGS' and not any(x in title_lower for x in ['beat', 'surge', 'jump', 'rise']):
                 # 실적 관련 키워드가 없는데 놓쳤다면 기업명 인식 실패 가능성
                 reason = "ENTITY_RECOGNITION_FAIL"
            
            # 2. 이벤트 유형 오판 (Event Type Misclassification)
            elif category == 'MACRO' and any(x in title_lower for x in ['fed', 'rate', 'inflation', 'cpi']):
                 # 거시 지표인데 놓졌다면 이벤트 분류 실패
                 reason = "EVENT_TYPE_MISCLASS"
            
            # 3. 중요도 scorer 실패 (Score Threshold Too High)
            elif category in ['IPO', 'M&A', 'CAPEX']:
                 # 명확한 대형 이벤트인데 놓졌다면 점수 기준이 너무 높았음
                 reason = "SCORE_THRESHOLD_TOO_HIGH"
            
            # 4. 기타 (본문 분석 필요)
            else:
                 reason = "CONTEXT_ANALYSIS_REQUIRED"
            
            # DB 업데이트
            update_q = text("""
            UPDATE audit_false_negatives
            SET failure_reason = :reason
            WHERE id = :id
            """)
            sess.execute(update_q, {"reason": reason, "id": nid})
            count += 1
            
        sess.commit()
        logger.info(f"✅ Classified {count} items.")
        logger.info("   - ENTITY_RECOGNITION_FAIL: 기업/티커 인식 실패")
        logger.info("   - EVENT_TYPE_MISCLASS: 이벤트 유형 오판")
        logger.info("   - SCORE_THRESHOLD_TOO_HIGH: 점수 기준 초과 (보수적)")
        logger.info("   - CONTEXT_ANALYSIS_REQUIRED: 문맥 분석 필요 (LLM 투입 구간)")

if __name__ == "__main__":
    classify_errors()