#!/usr/bin/env python3
"""personalized_briefing.py — 개인화 브리핑 설정 시스템

기능:
- 사용자 선호 종목, 주기, 알림 방식 설정 관리
- 채팅 명령으로 실시간 설정 변경 (/set ticker NVDA, /set days 14)
- 설정 기반 맞춤형 브리핑 자동 생성
- 설정 백업 및 복원

사용법:
    python3 personalized_briefing.py --list    # 현재 설정 확인
    python3 personalized_briefing.py --set ticker NVDA
    python3 personalized_briefing.py --set days 14
    python3 personalized_briefing.py --generate  # 맞춤 브리핑 생성
"""
from __future__ import annotations

import sys
import os
import json
import asyncio
import logging
import tempfile
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

# ── hermes 경로 등록 ──
_HERMES_ROOT = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
if not _HERMES_ROOT.exists():
    _HERMES_ROOT = Path.home() / ".hermes"
sys.path.insert(0, str(_HERMES_ROOT))
sys.path.insert(0, str(_HERMES_ROOT / "scripts"))

# ── 경로 설정 ──
SETTINGS_DIR = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "data"
SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = SETTINGS_DIR / "user_settings.json"
BRIEFING_LOG = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "logs" / "personalized_briefing.log"
BRIEFING_LOG.parent.mkdir(parents=True, exist_ok=True)

# ── 기본 설정 ──
KST = timezone(timedelta(hours=9))
DEFAULT_SETTINGS = {
    "watchlist": ["NVDA", "SPY", "QQQ"],
    "briefing_time": "08:00",
    "days": 7,
    "voice_enabled": True,
    "pdf_enabled": True,
    "risk_alert": True,
    "language": "ko",
    "chart_style": "candle_ma_v3",
}

logger = logging.getLogger("personalized_briefing")
_SETTINGS_WRITE_LOCK = threading.RLock()


def load_settings() -> dict[str, Any]:
    """사용자 설정을 로드합니다. 파일이 없으면 기본값 반환."""
    if not SETTINGS_FILE.exists():
        return dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Missing keys → defaults
        for key, val in DEFAULT_SETTINGS.items():
            data.setdefault(key, val)
        return data
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("설정 파일 읽기 실패: %s", exc)
        return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict[str, Any]) -> None:
    """Persist a complete settings document without exposing a partial file."""
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    with _SETTINGS_WRITE_LOCK:
        fd, temporary_path = tempfile.mkstemp(
            dir=str(SETTINGS_DIR), prefix=".user_settings.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(settings, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary_path, SETTINGS_FILE)
            os.chmod(SETTINGS_FILE, 0o600)
        except BaseException:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
            raise


def get_setting(key: str) -> Any:
    """단일 설정값 반환."""
    return load_settings().get(key, DEFAULT_SETTINGS.get(key))


def set_setting(key: str, value: Any) -> dict[str, Any]:
    """단일 설정값 변경 후 저장."""
    settings = load_settings()
    settings[key] = value
    save_settings(settings)
    return settings


def get_watchlist() -> list[str]:
    """관심 종목 목록."""
    return load_settings().get("watchlist", DEFAULT_SETTINGS["watchlist"])


def get_briefing_time() -> str:
    """브리핑 시간."""
    return load_settings().get("briefing_time", DEFAULT_SETTINGS["briefing_time"])


def get_days() -> int:
    """분석 일수."""
    return load_settings().get("days", DEFAULT_SETTINGS["days"])


def is_voice_enabled() -> bool:
    return load_settings().get("voice_enabled", DEFAULT_SETTINGS["voice_enabled"])


def is_pdf_enabled() -> bool:
    return load_settings().get("pdf_enabled", DEFAULT_SETTINGS["pdf_enabled"])


def is_risk_alert() -> bool:
    return load_settings().get("risk_alert", DEFAULT_SETTINGS["risk_alert"])


def get_language() -> str:
    return load_settings().get("language", DEFAULT_SETTINGS["language"])


def get_chart_style() -> str:
    return load_settings().get("chart_style", DEFAULT_SETTINGS["chart_style"])


async def generate_personalized_briefing() -> dict[str, Any]:
    """설정에 기반한 맞춤형 브리핑 생성.

    Returns:
        {
            "watchlist": [...],
            "briefing_time": "...",
            "days": N,
            "language": "ko",
            "generated_at": "...",
            "status": "ok" | "partial" | "error",
        }
    """
    settings = load_settings()
    watchlist = settings.get("watchlist", DEFAULT_SETTINGS["watchlist"])
    days = settings.get("days", DEFAULT_SETTINGS["days"])
    language = settings.get("language", DEFAULT_SETTINGS["language"])

    result = {
        "watchlist": watchlist,
        "briefing_time": settings.get("briefing_time", DEFAULT_SETTINGS["briefing_time"]),
        "days": days,
        "language": language,
        "generated_at": datetime.now(KST).isoformat(),
        "status": "ok",
    }

    # realtime 데이터 수집 시도
    try:
        from realtime.hub import get_realtime
        realtime_data = {}
        for ticker in watchlist:
            try:
                rt = await asyncio.to_thread(get_realtime, ticker)
                if isinstance(rt, dict) and rt.get("data"):
                    point = rt["data"]
                    price = getattr(point, "price", None) or point.get("price")
                    change = getattr(point, "change_pct", None) or point.get("change_pct")
                    realtime_data[ticker] = {"price": price, "change_pct": change}
            except Exception as exc:
                logger.warning("realtime 실패 [%s]: %s", ticker, exc)
        result["realtime"] = realtime_data
    except Exception as exc:
        logger.warning("realtime 모듈 사용 불가: %s", exc)
        result["realtime"] = {}
        result["status"] = "partial"

    return result


def format_briefing_text(result: dict[str, Any]) -> str:
    """브리핑 결과를 텍스트로 포맷."""
    lines = [f"📊 개인화 브리핑 ({result.get('generated_at', '?')})", ""]
    watchlist = result.get("watchlist", [])
    realtime = result.get("realtime", {})

    for ticker in watchlist:
        rt = realtime.get(ticker, {})
        price = rt.get("price")
        change = rt.get("change_pct")
        if price is not None:
            change_str = f" ({change:+.2f}%)" if change is not None else ""
            lines.append(f"- {ticker}: ${price:,.0f}{change_str}")
        else:
            lines.append(f"- {ticker}: 데이터 없음")

    if not realtime:
        lines.append("\n⚠️ 실시간 데이터 미수집 — 설정 확인 필요")

    lines.append(f"\n관심 종목: {', '.join(watchlist)}")
    lines.append(f"분석 일수: {result.get('days', 7)}일")
    lines.append(f"언어: {result.get('language', 'ko')}")
    return "\n".join(lines)


async def main() -> None:
    """개인화 브리핑 생성 + 텔레그램 전송."""
    result = await generate_personalized_briefing()
    text = format_briefing_text(result)
    print(text)

    try:
        from scripts.telegram_sender import send_message
        send_message(text)
    except Exception as e:
        logger.error("텔레그램 전송 실패: %s", e)


if __name__ == "__main__":
    asyncio.run(main())
