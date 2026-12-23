"""scripts/investment — 투자 시스템 공통 모듈.

모든 봇이 동일하게 사용하는 공통 레이어입니다.
개별 봇 bot.py는 이 패키지만 import 합니다.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from invest_config import load_invest_settings, save_invest_settings, PAPER_DB, DEFAULT_CONFIG
from invest_db import get_db, get_lessons_db
from invest_portfolio import get_portfolio_summary, get_positions_detail, get_position_detail
from invest_opportunities import get_active_opportunities, get_opportunity_detail
from invest_market import get_market_state, get_hermes_judgment
from invest_lessons import get_5435_lessons, get_review_lessons
from invest_trade_log import get_trade_log, get_paper_trade_log, execute_paper_trade
from invest_telegram_adapter import (
    get_portfolio_summary_async, get_active_opportunities_async,
    get_opportunity_detail_async, get_market_state_async,
    get_hermes_judgment_async, get_review_lessons_async,
    get_settings_async, get_positions_detail_async,
    get_position_detail_async, get_trade_log_async, get_settings,
)