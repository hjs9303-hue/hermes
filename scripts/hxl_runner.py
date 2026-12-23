#!/usr/bin/env python3
"""
HXL Loop Runner — 시스템드 서비스용 단일 실행 진입점.
- 매 실행마다 미처리 이벤트 1건을 끝까지 처리
- 전략 게이트, ApprovalToken, PaperTrader 모두 내장된 경로 사용
- 로그: stdout/stderr → journald
"""

import os
import sys
import logging
from pathlib import Path

# 프로젝트 루트 설정
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "libs") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "libs"))

# DATABASE_URL 설정 (worker.py와 동일하게 5434 operational DB 강제 지정)
from libs.core.db_config import get_operational_database_url
os.environ["DATABASE_URL"] = get_operational_database_url()

from libs.core.hxl_loop import HXLLoop
from libs.core.event_ledger import record_event

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("hxl_runner")


def main() -> int:
    """단일 사이클 실행. 성공=0, 차단/실패=1"""
    # 환경변수에서 발행자 설정 (기본값: fred9303)
    issued_by = os.environ.get("HXL_ISSUED_BY", "fred9303")
    
    loop = HXLLoop(issued_by=issued_by)
    result = loop.run_once()
    
    # 결과 로깅
    steps = result.get("steps_done", [])
    error = result.get("error")
    reflection_id = result.get("reflection_id")
    
    logger.info(f"HXL cycle done: steps={steps} reflection_id={reflection_id} error={error}")
    
    # 이벤트 원장에 기록
    record_event(
        event_type="hxl.cycle.completed" if not error else "hxl.cycle.blocked",
        source="hxl_runner",
        actor=issued_by,
        data={
            "steps_done": steps,
            "reflection_id": reflection_id,
            "error": error,
        }
    )
    
    # 전략 게이트 차단 또는 이벤트 없음은 정상이므로 exit 0
    if error and "strategy_gate_blocked" in str(error):
        logger.info("Strategy gate blocked — no verified strategy selected")
        return 0
    if error and "No unprocessed event" in str(error):
        logger.info("No unprocessed event — idle cycle")
        return 0
    if error and "already_processed" in str(error):
        logger.info("Event already processed — skipping")
        return 0
    if error and "no_tickers" in str(error):
        logger.info("Event has no tickers — skipping")
        return 0
    
    # 기타 에러는 실패로 처리
    if error:
        logger.error(f"HXL cycle error: {error}")
        return 1
    
    return 0


if __name__ == "__main__":
    sys.exit(main())