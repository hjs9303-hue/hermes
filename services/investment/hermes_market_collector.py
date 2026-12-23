#!/usr/bin/env python3
"""
Hermes Market Context Collector
주요 시장 지표 (S&P500, VIX, 금리, 원유 등) 를 수집하여 market_snapshots 에 기록한다.
(Phase 3 원칙: 투자 로직 변경 없음, 오직 환경 데이터 기록만 수행)
"""

import logging
from datetime import datetime
from sqlalchemy import text
from libs.core.database import db_session
import pytz

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("MarketContext")

# 수집할 티커 매핑
TICKERS = {
    "SPY": "^GSPC",      # S&P 500 (대용)
    "QQQ": "^IXIC",      # NASDAQ (대용)
    "VIX": "^VIX",       # 공포지수
    "TNX": "^TNX",       # 미국 10 년물 금리
    "CL": "CL=F",        # 원유 (WTI)
    "DX": "DX-Y.NYB",    # 달러 인덱스
    "KR": "KRW=X"        # 원/달러 환율
}

def collect_market_data():
    """현재 시점의 시장 지표를 수집하여 DB 에 저장한다."""
    now_kst = datetime.now(pytz.timezone('Asia/Seoul'))
    now_utc = now_kst.astimezone(pytz.utc)
    
    logger.info(f"📊 Collecting Market Data at {now_kst.strftime('%Y-%m-%d %H:%M')} KST...")
    
    data = {}
    try:
        for name, ticker in TICKERS.items():
            try:
                from realtime.hub import get_dataframe
                df = get_dataframe(ticker, period="5d", interval="1d")
                if df is not None and not df.empty:
                    price = float(df['close'].iloc[-1])
                    prev_close = float(df['close'].iloc[0]) if len(df) > 1 else price
                    change_pct = ((price - prev_close) / prev_close) * 100
                    
                    data[name] = {"price": price, "change_pct": change_pct}
                    logger.info(f"✅ {name}: {price:.2f} ({change_pct:+.2f}%)")
                else:
                    logger.warning(f"⚠️ {name}: No data found (Market closed?)")
            except Exception as e:
                logger.error(f"❌ {name}: Error - {e}")
                
    except Exception as e:
        logger.error(f"❌ Collection failed: {e}")
        return

    # DB 저장
    with db_session() as sess:
        insert_q = text("""
        INSERT INTO market_snapshots (
            snapshot_time, spx_price, spx_change_pct,
            vix, usd_krw, us_10y_yield,
            sentiment
        ) VALUES (
            :ts,
            :spx_p, :spx_c,
            :vix_p, :usd_p, :tnx_p,
            :sent
        )
        """)
        
        # 시장 감정 점수 (简易程序: VIX 가 20 이상이면 공포, 20 미만이면 중립/탐욕)
        vix_val = data.get("VIX", {}).get("price", 20)
        sentiment = "FEAR" if vix_val > 25 else ("NEUTRAL" if vix_val > 15 else "GREED")
        
        params = {
            "ts": now_utc,
            "spx_p": float(data.get("SPY", {}).get("price", 0)),
            "spx_c": float(data.get("SPY", {}).get("change_pct", 0)),
            "vix_p": float(data.get("VIX", {}).get("price", 0)),
            "usd_p": float(data.get("KR", {}).get("price", 0)),
            "tnx_p": float(data.get("TNX", {}).get("price", 0)),
            "sent": sentiment
        }
        
        # None 값이 들어갈 수 있으므로 필터링 (SQL Null 처리)
        # 여기서는 간단히 전체 insert. 실제론 None 체크 필요할 수 있음.
        # hub가 시장 마감 시 빈 결과를 줄 수 있음.
        if all(v is not None for k, v in params.items() if k not in ['ts', 'sent']):
             sess.execute(insert_q, params)
             sess.commit()
             logger.info(f"💾 Market Snapshot saved. Sentiment: {sentiment}")
        else:
             logger.warning("⚠️ Some data is missing. Snapshot skipped.")

if __name__ == "__main__":
    collect_market_data()