#!/usr/bin/env python3
"""
investment_morning_briefing.py — 감시 목록 아침 브리핑.

watchlist 종목의 현재 상태를 한눈에 정리해서 Telegram으로 전송한다.
차트 이미지는 자동 전송하지 않는다. 사용자가 직접 요청하면 별도 경로로 전송한다.
"""
from __future__ import annotations

import sys as _sys

_USAGE = "사용법: investment_morning_briefing.py [--help]\n인자 없이 실행하면 감시 목록 아침 브리핑을 전송합니다."
if any(arg in ("-h", "--help") for arg in _sys.argv[1:]):
    print(_USAGE)
    raise SystemExit(0)
if _sys.argv[1:]:
    print(_USAGE, file=_sys.stderr)
    raise SystemExit(2)

import logging
import sys
from pathlib import Path
import os

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser().resolve()
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from analysis.technical.telegram_chart_handler import (
    _fetch_ohlcv,
    _run_analysis,
    _normalize_date,
    run_asset_analysis,
)
from analysis.technical.data_quality_gate import validate, quality_score
from analysis.technical.telegram_formatter import format_analysis as format_engine_result
from libs.core.notification import send_message_safe, _get_home_chat_id, _get_bot

POLICY_PATH = Path(__file__).resolve().parent.parent / "resources/config/investment/market_watch.yaml"


def _load_policy() -> dict:
    import yaml

    if not POLICY_PATH.exists():
        return {}
    with POLICY_PATH.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
        return data if isinstance(data, dict) else {}


def _brief_for_symbol(symbol: str) -> str:
    df = _fetch_ohlcv(symbol, timeframe="1d", days=60)
    if df is None or df.empty:
        return f"[{symbol}] 시세 데이터 없음"

    q = validate(df)
    if q is False or (isinstance(q, dict) and not q.get("valid")):
        reason = q.get("reason", "알 수 없음") if isinstance(q, dict) else "알 수 없음"
        return f"[{symbol}] 데이터 품질 불량: {reason}"

    # 1. 기존 텔레그램 차트 핸들러 경로 (브리핑용)
    result = _run_analysis(symbol, df, timeframe="1d")
    if not result:
        return f"[{symbol}] 분석 결과 없음"
    if isinstance(result, dict) and result.get("error"):
        return f"[{symbol}] 분석 불가: {result['error']}"

    last_date = _normalize_date(df.index[-1]) if hasattr(df.index[-1], "strftime") else str(df.index[-1])
    report = (result.get("report", "") or result.get("summary", "") or str(result)[:400]) if isinstance(result, dict) else str(result)[:400]

    # 2. 엔진 고급 분석 보강 (가능한 경우)
    try:
        engine_data = run_asset_analysis(symbol, timeframe="1d", days=60)
        if engine_data and not engine_data.get("error"):
            engine_bullet = format_engine_result(engine_data)
            report = report.rstrip() + "\n\n--- 엔진 보강 분석 ---\n" + engine_bullet
    except Exception as e:
        logger = logging.getLogger("morning_briefing")
        logger.warning("Engine enrichment failed for %s: %s", symbol, e)

    return f"[{symbol}] 기준일 {last_date}\n{report}"


TELEGRAM_LIMIT = 4000  # 텔레그램 상한 4096, 여유 96


def _split_for_telegram(text: str, limit: int = TELEGRAM_LIMIT) -> list:
    """긴 브리핑을 텔레그램 상한 안으로 나눈다(2026-12-21 공장점검).

    종목이 늘어 4096자를 넘기면 Telegram 이 400 'message is too long' 으로
    거절해 브리핑이 통째로 실패했다(08:01 크론 실패). 빈 줄 경계로 자르고,
    경계가 없으면 줄 단위, 그것도 안 되면 글자로 자른다.
    """
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    chunks, cur = [], ""
    for block in text.split("\n\n"):
        piece = block if not cur else "\n\n" + block
        if len(cur) + len(piece) <= limit:
            cur += piece
            continue
        if cur:
            chunks.append(cur)
            cur = ""
        if len(block) <= limit:
            cur = block
            continue
        for line in block.split("\n"):
            piece = line if not cur else "\n" + line
            if len(cur) + len(piece) <= limit:
                cur += piece
                continue
            if cur:
                chunks.append(cur)
                cur = ""
            while len(line) > limit:
                chunks.append(line[:limit])
                line = line[limit:]
            cur = line
    if cur:
        chunks.append(cur)
    return chunks


def main() -> int:
    # 261220-1307: 채널 없음·빈 감시목록·전송 실패를 성공으로 숨기지 않는다
    policy = _load_policy()
    notify = policy.get("notify") if isinstance(policy.get("notify"), dict) else {}
    chat_id = notify.get("chat_id") or _get_home_chat_id()
    if not chat_id:
        print("채널 ID가 설정되지 않았습니다.", file=sys.stderr)
        return 1
    watch = policy.get("watchlist") if isinstance(policy.get("watchlist"), dict) else {}
    watchlist = list(dict.fromkeys(s.strip() for s in watch.get("symbols") if isinstance(s, str) and s.strip())) if isinstance(watch.get("symbols"), list) else []
    if not watchlist:
        print("감시 목록이 비어 있어 브리핑을 보내지 않습니다.", file=sys.stderr)
        return 1
    parts = ["=== 감시 목록 아침 브리핑 ==="]
    failures = 0
    for symbol in watchlist:
        # 261220-1850A: 한 종목 예외가 전체 브리핑을 죽이지 않게 종목별로 막는다
        try:
            parts.append(_brief_for_symbol(symbol))
        except Exception as exc:
            failures += 1
            parts.append(f"[{symbol}] 조회 실패: {type(exc).__name__}")
    if failures >= len(watchlist):
        print("모든 종목 조회에 실패해 브리핑을 보내지 않습니다.", file=sys.stderr)
        return 1
    text = "\n\n".join(parts)
    if len(parts) < 2 or not text.strip():
        print("브리핑 내용이 비어 있습니다.", file=sys.stderr)
        return 1
    try:
        bot = _get_bot()
        chunks = _split_for_telegram(text)
        for idx, chunk in enumerate(chunks, 1):
            bot.send_message(chat_id, chunk)
        print("브리핑 전송 완료(%d조각)" % len(chunks))
        return 1 if failures else 0
    except Exception as exc:
        print(f"전송 실패: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
