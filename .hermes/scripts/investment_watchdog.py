#!/usr/bin/env python3
"""investment_watchdog.py — 투자 감시 목록 상태 확인."""
from __future__ import annotations
import sys as _sys
if _sys.argv[1:]:
    if _sys.argv[1:] in (["-h"],["--help"]):
        print("사용법: investment_watchdog.py (인자 없음, 타이머 실행)"+chr(10)+"  -h, --help  이 도움말"); raise SystemExit(0)
    print(f"모르는 인자: {chr(32).join(_sys.argv[1:])}", file=_sys.stderr); raise SystemExit(2)
# [keyring-fix2] 크론 파이썬(3.12)에 pandas 없음 -> chart-env로 재실행
# [keyring-yaml-fallback] chart-env에는 yaml 없음 -> yaml도 있으면 재실행 (둘 다 있을 때만 통과)
try:
    import yaml  # noqa: F401
except Exception:
    import os as _os2, sys as _sys2
    if not _os2.environ.get('_KEYRING_YAML_REEXEC'):
        # venv python으로 재실행 (pandas는 거기 있음 실측 05:06)
        _os2.environ['_KEYRING_YAML_REEXEC']='1'
        _os2.execv('/home/fred9303/.hermes/hermes-agent/.venv/bin/python', ['/home/fred9303/.hermes/hermes-agent/.venv/bin/python']+_sys2.argv)

try:
    import pandas  # noqa: F401
except Exception:
    import os as _os, sys as _sys
    if not _os.environ.get('_KEYRING_WATCHDOG_REEXEC'):
        _os.environ['_KEYRING_WATCHDOG_REEXEC']='1'
        _os.execv('/home/fred9303/.hermes/venvs/chart-env/bin/python', ['/home/fred9303/.hermes/venvs/chart-env/bin/python']+_sys.argv)


import sys
sys.path.insert(0, '/home/fred9303/.hermes')

from pathlib import Path

from analysis.technical.telegram_chart_handler import (
    _fetch_ohlcv,
    _run_analysis,
    _normalize_date,
)
from libs.core.notification import send_message_safe, _get_home_chat_id, _get_bot

POLICY_PATH = Path(__file__).resolve().parent.parent / "resources/config/investment/market_watch.yaml"


def _load_policy() -> dict:
    import yaml
    if not POLICY_PATH.exists():
        return {}
    with POLICY_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def main() -> int:
    if not POLICY_PATH.exists():
        print(f"정책 파일 없음: {POLICY_PATH}")
        return 1
    try:
        policy = _load_policy()
    except Exception as exc:
        print(f"정책 파일 읽기 실패: {exc}")
        return 1
    if not isinstance(policy, dict):
        print("정책 파일 형식이 올바르지 않습니다.")
        return 1
    notify = policy.get("notify")
    if notify is not None and not isinstance(notify, dict):
        print("정책 파일 notify 모양이 올바르지 않습니다.")
        return 1
    chat_id = (notify or {}).get("chat_id") or _get_home_chat_id()
    if not isinstance(chat_id, (str, int)) or isinstance(chat_id, bool) or not str(chat_id).strip():
        print("채널 ID가 설정되지 않았습니다.")
        return 1

    watch = policy.get("watchlist")
    if watch is not None and not isinstance(watch, dict):
        print("정책 파일 watchlist 모양이 올바르지 않습니다.")
        return 1
    symbols = (watch or {}).get("symbols")
    if not isinstance(symbols, list) or not symbols or any(
            not isinstance(s, str) or not s.strip() for s in symbols):
        print("감시 목록이 비었거나 모양이 올바르지 않습니다.")
        return 1
    watchlist = list(dict.fromkeys(s.strip() for s in symbols))
    alerts = []
    failures = 0
    for symbol in watchlist:
        try:
            df = _fetch_ohlcv(symbol, timeframe="1d", days=60)
            if df is None or df.empty:
                failures += 1
                alerts.append(f"[{symbol}] 데이터 없음")
                continue
            result = _run_analysis(symbol, df, timeframe="1d")
        except Exception as exc:
            failures += 1
            alerts.append(f"[{symbol}] 조회 실패: {type(exc).__name__}")
            continue
        if isinstance(result, dict) and result.get("alert"):
            alerts.append(f"[{symbol}] {result['alert']}")

    if alerts:
        text = "\n".join(alerts)
        try:
            bot = _get_bot()
            bot.send_message(chat_id, text)
            print("알림 전송 완료")
        except Exception as exc:
            print(f"전송 실패: {exc}")
            return 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
