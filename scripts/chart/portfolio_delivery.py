import asyncio
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple

from scripts.chart_runner import generate_stock_chart
from scripts.chart_delivery import CHARTS_DIR, get_indicator_summary

logger = logging.getLogger("chart_portfolio")

def _calc_rsi_score(rsi: Optional[float]) -> Tuple[str, int]:
    if rsi is None:
        return ("-", 0)
    if rsi <= 30:
        return ("강매", -1)
    elif rsi >= 70:
        return ("과매수", 1)
    return ("보합", 0)

def _calc_ma_score(ma_trend: Optional[str]) -> Tuple[str, int]:
    if ma_trend is None:
        return ("-", 0)
    trend = ma_trend.lower()
    if "상승" in trend or "강세" in trend:
        return ("강세", 1)
    elif "하락" in trend or "약세" in trend:
        return ("약세", -1)
    return ("보합", 0)

def score_symbol(sym: str) -> Dict[str, any]:
    try:
        loop = asyncio.get_event_loop()
        data = loop.run_in_executor(None, generate_stock_chart, sym, str(CHARTS_DIR))
        result = {
            "symbol": sym,
            "rsi_score": "보합",
            "ma_score": "보합",
            "trend": "보합",
            "total": 0,
            "status": "ok"
        }
        if data and data.get("status") == "success":
            indicators = data.get("indicators", {})
            rsi = indicators.get("rsi")
            ma_trend = indicators.get("ma_trend")
            rsi_label, rsi_score = _calc_rsi_score(rsi)
            ma_label, ma_score = _calc_ma_score(ma_trend)
            result["rsi_score"] = rsi_label
            result["ma_score"] = ma_label
            result["total"] = rsi_score + ma_score
            result["rsi"] = rsi
        return result
    except Exception as e:
        logger.error(f"Portfolio scoring failed for {sym}: {e}")
        return {"symbol": sym, "error": str(e), "status": "fail"}

async def deliver_portfolio_briefing(
    send_message_fn,
    symbols: List[str],
    reply_to=None
) -> None:
    if not symbols:
        await send_message_fn("점수를 확인할 종목을 지정해주세요.", reply_to=reply_to)
        return

    await send_message_fn(f"📊 {len(symbols)}개 종목 포트폴리오 점수 분석 중...", reply_to=reply_to)
    
    rows = []
    for sym in symbols:
        score = score_symbol(sym)
        total = score.get("total", 0)
        trend = "강세" if total > 0 else "약세" if total < 0 else "보합"
        rows.append(f"{sym} | RSI: {score.get('rsi_score', '-')} | MA: {score.get('ma_score', '-')} | {trend}")
    
    header = "📈 *포트폴리오 한눈점수*\n\n종목 | RSI | MA | 추세\n--- | --- | --- | ---\n"
    table = "\n".join(rows)
    await send_message_fn(header + table, reply_to=reply_to)