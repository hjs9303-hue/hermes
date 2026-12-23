#!/usr/bin/env python3
"""
다중 소스 현재가 조회 (yfinance → pykrx → ccxt 순서로 폴백)
"""

from __future__ import annotations

import os
import logging
from typing import Optional
from functools import lru_cache

logger = logging.getLogger(__name__)

# ── 소스별 조회 함수 ────────────────────────────────────────────────

def _fetch_yfinance(ticker: str) -> Optional[float]:
    """yfinance로 현재가 조회 (1차)"""
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        price = t.info.get('currentPrice') or t.info.get('regularMarketPrice')
        if price:
            logger.debug(f"yfinance {ticker}: {price}")
            return float(price)
    except Exception as e:
        logger.debug(f"yfinance 실패 {ticker}: {e}")
    return None


def _fetch_pykrx(ticker: str) -> Optional[float]:
    """pykrx로 한국 주식 현재가 조회 (2차 - 한국 종목만)"""
    try:
        import pykrx.stock as pk
        # 한국 종목 코드 변환: 005930.KS → 005930
        if ticker.endswith('.KS') or ticker.endswith('.KQ'):
            code = ticker.split('.')[0]
            df = pk.get_market_ohlcv_by_date(
                fromdate=pk.get_nearest_business_day(),
                todate=pk.get_nearest_business_day(),
                ticker=code
            )
            if not df.empty:
                price = df['종가'].iloc[-1]
                logger.debug(f"pykrx {ticker}: {price}")
                return float(price)
    except Exception as e:
        logger.debug(f"pykrx 실패 {ticker}: {e}")
    return None


def _fetch_ccxt(ticker: str) -> Optional[float]:
    """ccxt로 해외/코인 현재가 조회 (3차)"""
    try:
        import ccxt
        # 바이낸스 심볼 변환: BTC-USD → BTC/USDT
        symbol = ticker.replace('-', '/')
        if symbol.endswith('/USD'):
            symbol = symbol.replace('/USD', '/USDT')
        
        exchange = ccxt.binance({'enableRateLimit': True})
        ticker_data = exchange.fetch_ticker(symbol)
        if ticker_data and ticker_data.get('last'):
            price = ticker_data['last']
            logger.debug(f"ccxt {symbol}: {price}")
            return float(price)
    except Exception as e:
        logger.debug(f"ccxt 실패 {ticker}: {e}")
    return None


# ── 통합 조회 함수 ────────────────────────────────────────────────

@lru_cache(maxsize=128)
def fetch_price_multi(ticker: str) -> Optional[float]:
    """
    다중 소스 현재가 조회 (캐시 128개, TTL 없음 - 호출 시마다 갱신 권장)
    
    순서: yfinance → pykrx(한국) → ccxt(해외/코인)
    """
    if not ticker:
        return None
    
    # 1차: yfinance (전체 종목 공통)
    price = _fetch_yfinance(ticker)
    if price:
        return price
    
    # 2차: 한국 종목이면 pykrx
    if ticker.endswith('.KS') or ticker.endswith('.KQ'):
        price = _fetch_pykrx(ticker)
        if price:
            return price
    
    # 3차: 해외/코인이면 ccxt
    if '-' in ticker or '/' in ticker:
        price = _fetch_ccxt(ticker)
        if price:
            return price
    
    logger.warning(f"모든 소스 실패: {ticker}")
    return None


def invalidate_cache(ticker: str = None):
    """특정 티커 또는 전체 캐시 무효화"""
    if ticker:
        # lru_cache는 개별 키 삭제 불가하므로 전체 클리어
        fetch_price_multi.cache_clear()
    else:
        fetch_price_multi.cache_clear()


# ── 테스트 ────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.DEBUG)
    
    test_tickers = [
        "005930.KS",  # 삼성전자
        "AAPL",       # 애플
        "NVDA",       # 엔비디아
        "BTC-USD",    # 비트코인
    ]
    
    for t in test_tickers:
        print(f"\n=== {t} ===")
        price = fetch_price_multi(t)
        print(f"결과: {price}")