import asyncio
import logging
from typing import Any

from scripts.chart.watch_manager import get_watch_list
from scripts.chart_delivery import deliver_chart_multi_timeframe
from scripts.investment.stock_technical_report_engine import (
    fetch_multi_tf_data,
    run_multi_tf_analysis,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("chart_watch_checker")

# Mock send functions for cron context (would be injected by bot)
async def mock_send_message(text, reply_to=None, buttons=None):
    logger.info(f"[MSG] {text}")

async def mock_send_photo(file_path, caption, reply_to=None):
    logger.info(f"[PHOTO] {file_path} - {caption}")

async def mock_send_document(file_path, file_name, caption, reply_to=None):
    logger.info(f"[DOC] {file_path} - {caption}")


def get_canonical_daily_rsi(ticker: str) -> float | None:
    """Return the daily RSI from the same SSOT analysis used by /chart."""
    dfs = fetch_multi_tf_data(ticker)
    analysis = run_multi_tf_analysis(dfs, ticker)
    value = analysis.get("daily", {}).get("rsi")
    return float(value) if value is not None else None


async def check_and_alert():
    """감시 리스트의 종목 지표를 확인하고 조건 충족 시 알림을 보낸다."""
    watch_list = get_watch_list()
    if not watch_list:
        logger.info("No tickers to watch.")
        return

    for ticker, config in watch_list.items():
        try:
            # /chart와 동일한 기술분석 엔진의 일봉 RSI만 사용한다.
            rsi = get_canonical_daily_rsi(ticker)
            if rsi is None:
                logger.warning("Canonical daily RSI unavailable for %s", ticker)
                continue

            # 2. 조건 판정 (RSI 과매수/과매도)
            alert_triggered = False
            reason = ""
            
            if rsi <= config.get("rsi_low", 30.0):
                alert_triggered = True
                reason = f"📉 과매도 구간 진입 (RSI: {rsi} <= {config['rsi_low']})"
            elif rsi >= config.get("rsi_high", 70.0):
                alert_triggered = True
                reason = f"📈 과매수 구간 진입 (RSI: {rsi} >= {config['rsi_high']})"
            
            if alert_triggered:
                logger.info(f"ALERT triggered for {ticker}: {reason}")
                
                # 3. 알림 전송 (실제 봇 환경에서는 적절한 send_fn 사용)
                # 여기서는 예시로 deliver_chart_multi_timeframe을 호출하여 
                # '알림 메시지' + '최신 차트' 세트를 보냄
                await deliver_chart_multi_timeframe(
                    send_message_fn=mock_send_message,
                    send_photo_fn=mock_send_photo,
                    send_document_fn=mock_send_document,
                    sym=ticker
                )
                # 알림 메시지 추가
                await mock_send_message(f"🔔 [차트 알림] {ticker}\n{reason}\n지금 바로 차트를 확인하세요!")

        except Exception as e:
            logger.error(f"Error checking {ticker}: {e}")

if __name__ == "__main__":
    asyncio.run(check_and_alert())
