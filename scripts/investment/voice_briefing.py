#!/usr/bin/env python3
"""
Voice Briefing — 상세 브리핑 리포트의 핵심 요약을 AI 음성(TTS)으로 변환합니다.
"""
# ── 정본 환경 로드 (최상단에서 가장 먼저) ─────────────────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from load_canonical_env import load_canonical_env
load_canonical_env("jiwoo_investing_bot")
# ──────────────────────────────────────────────────────────────────

import os
import json
import subprocess
from datetime import datetime

_HERMES_ROOT = Path("/home/fred9303/.hermes")
BRIEFING_MD = _HERMES_ROOT / "docs" / "investment" / "detailed_briefing_20260915.md"
VOICE_CACHE = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "audio_cache"

TTS_PROVIDER = os.environ.get("TTS_PROVIDER", "edge")
TTS_SPEED = float(os.environ.get("TTS_SPEED", "1.0"))
TTS_PITCH = int(os.environ.get("TTS_PITCH", "0"))


def _extract_summary(md_path: Path) -> str:
    if not md_path.exists():
        return "브리핑 리포트를 찾을 수 없습니다."

    content = md_path.read_text(encoding="utf-8")
    lines = content.split("\n")

    summary_parts = []

    for line in lines:
        if line.startswith("# "):
            summary_parts.append(line[2:].strip())
            break

    for line in lines:
        if line.startswith("## ") and any(k in line for k in ["요약", "핵심", "결론", "전략"]):
            summary_parts.append(line[3:].strip())

    for line in lines:
        if line.startswith("- ") or line.startswith("• "):
            if any(k in line for k in ["매수", "매도", "손절", "목표", "지지", "저항", "진입", "청산"]):
                summary_parts.append(line[2:].strip())
                if len(summary_parts) >= 8:
                    break

    if len(summary_parts) <= 2:
        for line in lines:
            if line.strip() and not line.startswith("#"):
                summary_parts.append(line.strip())
                if len(summary_parts) >= 8:
                    break

    return " ".join(summary_parts) if summary_parts else "브리핑 내용을 추출할 수 없습니다."


def generate_tts(text: str, output_path: Path) -> bool:
    try:
        if TTS_PROVIDER == "edge":
            import asyncio
            import edge_tts
            
            async def _synthesize():
                communicate = edge_tts.Communicate(text, "ko-KR-SunHiNeural")
                await communicate.save(str(output_path))
            
            asyncio.run(_synthesize())
            return output_path.exists()
        else:
            print(f"미지원 TTS 프로바이더: {TTS_PROVIDER}", file=sys.stderr)
            return False
    except Exception as e:
        print(f"TTS 생성 실패: {e}", file=sys.stderr)
        return False


def send_voice(output_path: Path) -> bool:
    import requests
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "5579592681")
    
    try:
        with open(output_path, "rb") as f:
            files = {"voice": (output_path.name, f, "audio/ogg")}
            data = {"chat_id": chat_id}
            resp = requests.post(f"https://api.telegram.org/bot{bot_token}/sendVoice", files=files, data=data, timeout=30)
        return resp.status_code == 200
    except Exception as e:
        print(f"음성 전송 실패: {e}", file=sys.stderr)
        return False


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="테스트 모드 (캐시에만 저장)")
    parser.add_argument("--send", action="store_true", help="텔레그램으로 전송")
    args = parser.parse_args()

    VOICE_CACHE.mkdir(parents=True, exist_ok=True)
    output_path = VOICE_CACHE / f"voice_briefing_{datetime.now().strftime('%Y%m%d_%H%M%S')}.ogg"

    print("요약 추출 중...")
    summary = _extract_summary(BRIEFING_MD)
    
    if args.test:
        print("=== 요약 텍스트 ===")
        print(summary)
        print("==================")
        return 0

    print("음성 생성 중...")
    if not generate_tts(summary, output_path):
        return 1

    if args.send:
        print("텔레그램 전송 중...")
        if not send_voice(output_path):
            return 1

    print(f"완료: {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
