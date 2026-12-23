#!/usr/bin/env python3
"""
voice_tts_utils.py — TTS 폴백 체인 표준화 유틸리티

에지 TTS → gTTS → espeak 순 폴백 체인을 제공합니다.
voice_briefing.py와 voice_delivery.py에서 공유 사용.

사용법:
    from voice_tts_utils import generate_voice
    generate_voice(text, output_path, speed=1.0, pitch=0)
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

# ── TTS 설정 ──
TTS_PROVIDER = "edge"  # 현재 기본값
VOICE_MODEL = "ko-KR-SunHiNeural"
TTS_SPEED = 1.0
VOICE_PITCH = 0  # Hz

# ── 속도 클램핑 범위 ──
TTS_SPEED_MIN = 0.5
TTS_SPEED_MAX = 2.0


def _clamp_speed(speed: float) -> float:
    """TTS_SPEED를 [0.5, 2.0] 범위로 클램핑"""
    return max(TTS_SPEED_MIN, min(TTS_SPEED_MAX, speed))


def _compute_rate(speed: float) -> str:
    """edge_tts rate 파라미터 계산 (부호 필수 형식)"""
    clamped = _clamp_speed(speed)
    return f"{(clamped - 1.0) * 100:+.0f}%"


def _compute_pitch(pitch: int) -> str:
    """edge_tts pitch 파라미터 계산"""
    return f"{pitch:+d}Hz"


async def _tts_edge(text: str, output_path: Path, speed: float, pitch: int) -> bool:
    """edge_tts로 TTS 변환"""
    import edge_tts

    rate = _compute_rate(speed)
    pitch_str = _compute_pitch(pitch)
    communicate = edge_tts.Communicate(text, VOICE_MODEL, rate=rate, pitch=pitch_str)
    await communicate.save(str(output_path))
    return True


def _tts_gtts(text: str, output_path: Path) -> bool:
    """gTTS로 TTS 변환 (폴백)"""
    from gtts import gTTS
    tts = gTTS(text=text, lang="ko")
    tts.save(str(output_path))
    return True


def _tts_espeak(text: str, output_path: Path) -> bool:
    """espeak로 TTS 변환 (최후 폴백)"""
    subprocess.run(
        ["espeak", "-v", "ko", "-w", str(output_path.with_suffix(".wav")), text],
        timeout=60,
        check=True,
    )
    return True


def generate_voice(
    text: str,
    output_path: Path,
    speed: float = 1.0,
    pitch: int = 0,
) -> bool:
    """
    TTS 변환을 에지 TTS → gTTS → espeak 순으로 시도합니다.

    Args:
        text: 변환할 텍스트
        output_path: 출력 파일 경로 (.ogg 또는 .wav)
        speed: TTS 속도 [0.5, 2.0] 범위 클램핑
        pitch: 음높이 조절 (Hz)

    Returns:
        성공 여부
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. edge_tts 시도
    try:
        asyncio.run(_tts_edge(text, output_path, speed, pitch))
        print(f"[TTS] edge_tts 음성 생성 완료: {output_path}")
        return True
    except ImportError:
        print("[TTS] edge_tts 미설치 — gTTS 시도", file=sys.stderr)
    except Exception as e:
        print(f"[TTS] edge_tts 실패: {e}", file=sys.stderr)

    # 2. gTTS 폴백
    try:
        _tts_gtts(text, output_path)
        print("[TTS] gTTS 음성 생성 완료")
        return True
    except ImportError:
        print("[TTS] gTTS 미설치 — espeak 시도", file=sys.stderr)
    except Exception as e:
        print(f"[TTS] gTTS 실패: {e}", file=sys.stderr)

    # 3. espeak 최후 폴백
    try:
        _tts_espeak(text, output_path)
        print("[TTS] espeak 음성 생성 완료")
        return True
    except Exception as e:
        print(f"[TTS] espeak 실패: {e}", file=sys.stderr)
        return False