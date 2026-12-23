"""invest_telegram_adapter.py — Telegram /invest 앱을 위한 어댑터 레이어 (모듈형 재구성).

기존 오케스트레이션(PaperTrader, PaperExecutor, ValidationLoop)을 경유하여
어댑터가 직접 DB/전략 엔진을 호출하지 않도록 합니다.

모듈 분해:
  invest_config     — 설정/상수
  invest_db         — DB 연결
  invest_portfolio  — 포트폴리오/포지션
  invest_opportunities — 매매 기회
  invest_market     — 시장 상태/판단
  invest_performance — 전략 성과
  invest_lessons    — 복기/교훈
  invest_trade_log  — 거래 기록/체결
"""
from __future__ import annotations

import asyncio
from typing import Optional

from invest_config import load_invest_settings, save_invest_settings
from invest_db import get_db, get_lessons_db
from invest_portfolio import get_portfolio_summary, get_positions_detail, get_position_detail, get_portfolio_sparkline
from invest_opportunities import get_active_opportunities, get_opportunity_detail
from invest_market import get_market_state, get_hermes_judgment
# from invest_performance import get_strategy_performance  # 제거됨
from invest_lessons import get_review_lessons, get_5435_lessons
from invest_trade_log import get_trade_log, get_paper_trade_log, execute_paper_trade


# ── Async wrappers ──────────────────────────────────────────
def _async_wrapper(sync_fn, *args, **kwargs):
    """동기 함수를 비동기로 래핑."""
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(None, lambda: sync_fn(*args, **kwargs))


# Public async wrappers (어댑터에서 await 사용 가능)
async def get_portfolio_summary_async() -> dict:
    return await _async_wrapper(get_portfolio_summary)


async def get_active_opportunities_async(min_importance: int = 2) -> list[dict]:
    return await _async_wrapper(get_active_opportunities, min_importance)


async def get_opportunity_detail_async(ticker: str) -> Optional[dict]:
    return await _async_wrapper(get_opportunity_detail, ticker)


async def get_market_state_async() -> dict:
    return await _async_wrapper(get_market_state)


async def get_hermes_judgment_async() -> dict:
    return await _async_wrapper(get_hermes_judgment)



async def get_review_lessons_async() -> dict:
    return await _async_wrapper(get_review_lessons)


async def get_settings_async() -> dict:
    return await _async_wrapper(load_invest_settings)


async def get_positions_detail_async() -> list[dict]:
    return await _async_wrapper(get_positions_detail)


async def get_position_detail_async(ticker: str) -> Optional[dict]:
    return await _async_wrapper(get_position_detail, ticker)


async def get_trade_log_async(filter_param: str = "") -> list[dict]:
    return await _async_wrapper(get_trade_log, filter_param)


# ── Settings ────────────────────────────────────────────────
def get_settings() -> dict:
    """모의투자 설정 (파일에서 로드)."""
    return load_invest_settings()


def update_settings(settings: dict) -> None:
    """모의투자 설정 업데이트."""
    save_invest_settings(settings)


# ── Backward-compatible exports ─────────────────────────────
__all__ = [
    # sync
    "get_portfolio_summary",
    "get_positions_detail",
    "get_position_detail",
    "get_active_opportunities",
    "get_opportunity_detail",
    "get_market_state",
    "get_hermes_judgment",
    "get_strategy_performance",
    "get_review_lessons",
    "get_settings",
    "update_settings",
    "load_invest_settings",
    "save_invest_settings",
    "get_trade_log",
    "get_paper_trade_log",
    "execute_paper_trade",
    "get_5435_lessons",
    # async
    "get_portfolio_summary_async",
    "get_active_opportunities_async",
    "get_opportunity_detail_async",
    "get_market_state_async",
    "get_hermes_judgment_async",
    "get_strategy_performance_async",
    "get_review_lessons_async",
    "get_settings_async",
    "get_positions_detail_async",
    "get_position_detail_async",
    "get_trade_log_async",
]


if __name__ == "__main__":
    import asyncio
    async def test():
        print("=== Full Integration Test ===")
        p = get_portfolio_summary()
        print(f"Portfolio: Total={p['total_value']:,} Cash={p['cash']:,} PnL={p['pnl_pct']}% Positions={len(p['positions'])}")
        opps = get_active_opportunities()
        print(f"Opportunities: {len(opps)}")
        for o in opps[:3]:
            print(f"  {o['signal']} {o['ticker']} entry={o.get('entry_price', o.get('price', 0))} conf={o['confidence']}")
        m = get_market_state()
        print(f"Market: NASDAQ={m['nasdaq_state']} BTC={m['btc_state']} Risk={m['risk_score']}")
        j = get_hermes_judgment()
        print(f"Judgment: {j['recommended_strategy']} Fav={j['favorable_strategies']}")
        perf = get_strategy_performance()
        print(f"Performance: {perf}")
        trades = get_trade_log()
        print(f"Trade Log: {len(trades)} trades")
        lessons = get_review_lessons()
        print(f"Review: {lessons}")
    asyncio.run(test())