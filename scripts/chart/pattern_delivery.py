import asyncio
import logging
from pathlib import Path
from typing import List, Optional

from scripts.chart_runner import generate_stock_chart
from scripts.chart.patterns import (
    detect_cup_and_handle,
    detect_channel,
    detect_retest,
    detect_hammer,
    detect_rsi_divergence,
    find_trendlines,
)
from scripts.chart.compare_delivery import CHARTS_DIR

logger = logging.getLogger("chart_pattern")


async def deliver_pattern_analysis(
    send_photo_fn, symbol: str, send_message_fn, reply_to=None
) -> None:
    """
    종목의 차트 패턴을 자동 감지하여 분석 결과와 차트를 전송함.
    """
    try:
        # 1. 차트 생성 및 데이터 확보
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(
            None, generate_stock_chart, symbol, str(CHARTS_DIR)
        )

        if not data or data.get("status") != "success":
            await send_message_fn(
                f"❌ {symbol} 패턴 분석 실패: {data.get('error', '데이터 부족')}",
                reply_to=reply_to,
            )
            return

        df = data.get("df")
        if df is None or df.empty:
            await send_message_fn(
                f"❌ {symbol} 분석을 위한 가격 데이터가 없습니다.",
                reply_to=reply_to,
            )
            return

        # 2. 패턴 감지 수행
        findings = []

        cup_handles = detect_cup_and_handle(df)
        for ch in cup_handles:
            findings.append(
                f"🟣 **컵앤핸들**: {ch['type']} 감지 (목표가: {ch['target']:.2f})"
            )

        channel = detect_channel(df)
        if channel:
            findings.append(
                f"📏 **채널**: {channel['type']} 형성 중 (폭: {channel['width']:.2f})"
            )

        retests = detect_retest(df)
        for rt in retests:
            findings.append(
                f"🟠 **재테스트**: {rt['type']} 발생 (가격: {rt['price']:.2f})"
            )

        hammers = detect_hammer(df)
        for hm in hammers:
            findings.append(
                f"🔵 **해머**: {hm['type']} 캔들 발견 (가격: {hm['price']:.2f})"
            )

        divs = detect_rsi_divergence(df)
        for dv in divs:
            div_type = (
                "강세(Bullish)"
                if dv["type"] == "bullish_divergence"
                else "약세(Bearish)"
            )
            findings.append(
                f"📈 **다이버전스**: {div_type} 감지 (RSI: {dv['rsi']:.2f})"
            )

        # 3. 결과 전송
        img_path = CHARTS_DIR / f"{symbol}_daily_chart.png"

        if not findings:
            msg = f"🔍 [{symbol}] 분석 결과, 현재 뚜렷하게 감지된 특이 패턴이 없습니다."
        else:
            msg = (
                f"🎯 [{symbol}] 자동 패턴 감지 결과:\n\n"
                + "\n".join(findings)
            )

        if img_path.exists():
            await send_photo_fn(
                file_path=str(img_path), caption=msg, reply_to=reply_to
            )
        else:
            await send_message_fn(msg, reply_to=reply_to)

    except Exception as e:
        logger.error(f"Pattern analysis failed for {symbol}: {e}")
        await send_message_fn(
            f"❌ {symbol} 패턴 분석 중 오류 발생: {e}", reply_to=reply_to
        )
