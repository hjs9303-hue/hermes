import asyncio
import logging
from pathlib import Path
from typing import Optional

VOICE_CACHE = Path("/home/fred9303/.hermes/profiles/hermes_gpt3_bot/audio_cache")

logger = logging.getLogger("chart_voice")


async def deliver_voice_briefing(
    send_voice_fn,
    symbol: str,
    send_message_fn,
    reply_to=None,
    caption: str = "🎙️ AI 음성 브리핑",
) -> None:
    """
    종목의 최신 분석 내용을 요약하여 음성 메시지로 전송함.
    """
    try:
        from scripts.chart.deep_analysis import get_deep_analysis

        analysis_text = get_deep_analysis(symbol)
        if "⚠️" in analysis_text:
            await send_message_fn(
                f"❌ {symbol} 음성 브리핑 생성 실패: {analysis_text}",
                reply_to=reply_to,
            )
            return

        # edge-tts 확인
        try:
            import edge_tts
        except ImportError:
            await send_message_fn(
                "❌ edge-tts가 설치되어 있지 않습니다. `pip install edge-tts` 필요",
                reply_to=reply_to,
            )
            return

        VOICE_CACHE.mkdir(parents=True, exist_ok=True)
        voice_file = (
            VOICE_CACHE / f"voice_{symbol}_{int(asyncio.get_event_loop().time())}.mp3"
        )

        tts_text = analysis_text[:300] + "..." if len(analysis_text) > 300 else analysis_text

        speed = max(0.5, min(2.0, float(os.environ.get("TTS_SPEED", "1.0"))))
        rate = f"{(speed - 1.0) * 100:+.0f}%"
        pitch = f"{int(os.environ.get('TTS_PITCH', '0')):+d}Hz"
        communicate = edge_tts.Communicate(tts_text, "ko-KR-SunHiNeural", rate=rate, pitch=pitch)
        await communicate.save(str(voice_file))

        await send_voice_fn(
            file_path=str(voice_file),
            caption=f"🎙️ [{symbol}] {caption}",
            reply_to=reply_to,
        )

    except Exception as e:
        logger.error(f"Voice briefing failed for {symbol}: {e}")
        await send_message_fn(
            f"❌ {symbol} 음성 브리핑 중 오류 발생: {e}", reply_to=reply_to
        )
