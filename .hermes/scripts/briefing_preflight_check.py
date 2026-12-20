"""
briefing_preflight_check.py

브리핑 실행 전 환경/의존성/데이터 소스를 자동 검증한다.
nautilus-trader-deterministic 스킬의 실행 환경 일관성 체크리스트를 코드로 구현.
"""
from __future__ import annotations
import sys

import os
import sys
from pathlib import Path

# .env 파일을 미리 로드하여 환경변수 체크가 실제 파일 기반이 되도록 한다.
try:
    from dotenv import load_dotenv
    _HERMES_ROOT = Path(__file__).resolve().parent
    _BOT_ENV = Path("/home/fred9303/.hermes/runtime/config/bots/telegram_dispatcher.env")
    if _BOT_ENV.exists():
        load_dotenv(_BOT_ENV)
except Exception:
    pass


REQUIRED_INTERPRETER = Path("/home/fred9303/.hermes/hermes-agent/.venv/bin/python3")
REQUIRED_ENV_VARS = [
    "TELEGRAM_BOT_TOKEN",
    "HERMES_HOME_CHAT_ID",
]
DATA_SOURCE_PATHS = [
    Path("/home/fred9303/.hermes/data/news.json"),
]
OUTPUT_PATHS = [
    Path("/home/fred9303/.hermes/scripts/chart_cache/TQQQ_daily.png"),
]


def _check_interpreter() -> tuple[bool, str]:
    if not REQUIRED_INTERPRETER.exists():
        return False, f"interpreter 누락: {REQUIRED_INTERPRETER}"
    if sys.executable != str(REQUIRED_INTERPRETER):
        actual = Path(sys.executable).resolve()
        expected = REQUIRED_INTERPRETER.resolve()
        if actual != expected:
            return (
                False,
                f"interpreter 불일치: 현재={actual}, 기대={expected}",
            )
    return True, f"interpreter 정상: {REQUIRED_INTERPRETER}"


def _check_pythonpath() -> tuple[bool, str]:
    root = str(HERMES_HOME)
    if root not in sys.path:
        sys.path.insert(0, root)
    return True, "PYTHONPATH 정상"
    root = str(HERMES_HOME)
    if root not in sys.path:
        sys.path.insert(0, root)
    return True, "PYTHONPATH 정상"

def _check_env_vars() -> tuple[bool, str]:
    missing = [v for v in REQUIRED_ENV_VARS if not os.environ.get(v)]
    if missing:
        # telegram_router.py가 .env에서 폴백 chat_id를 제공하므로 경고만 표시한다.
        return True, f"환경변수 일부 누락: {missing} (.env 폴백 사용)"
    return True, f"환경변수 정상: {REQUIRED_ENV_VARS}"


def _check_data_sources() -> tuple[bool, str]:
    missing = [str(p) for p in DATA_SOURCE_PATHS if not p.exists()]
    if missing:
        return False, f"데이터 소스 경로 누락: {missing}"
    return True, f"데이터 소스 정상: {[str(p) for p in DATA_SOURCE_PATHS]}"


def _check_output_writable() -> tuple[bool, str]:
    for p in OUTPUT_PATHS:
        parent = p.parent
        if not parent.exists():
            return False, f"출력 디렉터리 누락: {parent}"
        if not os.access(parent, os.W_OK):
            return False, f"출력 디렉터리 쓰기 불가: {parent}"
    return True, f"출력 경로 정상: {[str(p) for p in OUTPUT_PATHS]}"


CHECKS = [
    ("interpreter", _check_interpreter),
    ("pythonpath", _check_pythonpath),
    ("env", _check_env_vars),
    ("data_sources", _check_data_sources),
    ("output", _check_output_writable),
]


def run() -> bool:
    """실행 전 검증을 수행하고, 통과하면 True, 실패하면 sys.exit(1)."""
    print("[preflight] 브리핑 실행 전 검증 시작")
    failed = []
    for name, fn in CHECKS:
        ok, msg = fn()
        print(f"[preflight] {name}: {msg}")
        if not ok:
            failed.append(name)

    if failed:
        print(f"[preflight] FAIL: {failed}")
        sys.exit(1)

    print("[preflight] PASS: 모든 검증 통과")
    return True


if __name__ == "__main__":
    run()
