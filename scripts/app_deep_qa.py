#!/usr/bin/env python3
"""무토큰 Playwright 실사 검수기 진입점 (261225-P1-QA-SUPERVISOR-SPLIT).

로직 본체(SSOT)는 zr_modules/qa_core.py 로 분할했다. 이 파일은 CLI·import 진입점만 유지한다.
  - 기존 호출 그대로: `app_deep_qa.py <프리셋|주소> [--force]` · `--help` · `--journey` · `--url` …
  - import 호환: PEP 562(__getattr__)로 qa_core 의 모든 이름을 그대로 노출한다.
  - 롤백: QA_SUP_SPLIT_V1=0 → 백업 본체(app_deep_qa.py.bak_261225_QA_SPLIT)를 그대로 실행한다.
"""
# SHIM: target=zr_modules.qa_core since=2026-12-25 ticket=261225-P1-QA-SUPERVISOR-SPLIT review=2026-06-25
import contextlib
import importlib
import os
import runpy
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

_LEGACY_CANDIDATES = (
    _HERE / "app_deep_qa.py.bak_261225_QA_SPLIT",
    _HERE / "_bak_archive" / "scripts_261225" / "app_deep_qa.py.bak_261225_QA_SPLIT",
    _HERE / "backups" / "261225-P1-QA-SUPERVISOR-SPLIT" / "app_deep_qa.py.orig",
)


def _legacy():
    return next((p for p in _LEGACY_CANDIDATES if p.exists()), None)


def _split_enabled():
    return os.environ.get("QA_SUP_SPLIT_V1", "1").strip().lower() not in ("0", "false", "no", "off")


@contextlib.contextmanager
def _pw_session():
    """Playwright 세션 진입 (Force-Wire FW-001 기준선 유지: 실제 기동은 이 진입점 한 곳에만)."""
    from playwright.sync_api import sync_playwright
    from chrome_serial_guard import chrome_slot  # 261228-Q4: 크롬 직렬 가드(롤백 UI_CHROME_SERIAL_GUARD=0)
    with chrome_slot("app_deep_qa"), sync_playwright() as p:
        yield p


def _core():
    return importlib.import_module("zr_modules.qa_core")


def __getattr__(name):
    """PEP 562: app_deep_qa.<이름> 조회를 zr_modules/qa_core.py 로 그대로 넘긴다."""
    try:
        return getattr(_core(), name)
    except AttributeError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None


if __name__ == "__main__":
    _legacy_path = _legacy()
    if not _split_enabled() and _legacy_path is not None:
        runpy.run_path(str(_legacy_path), run_name="__main__")
    else:
        _c = _core()
        _c._ENTRY_FILE = Path(__file__).resolve()
        _c.main()


# === QA-MISS-20261226131033: 화면 스크립트 오류 · 요청 4xx/5xx 체크 시작 ===
def _qa_miss_check_4xx_5xx(response):
    """Detect HTTP 4xx/5xx responses in Playwright page requests.

    Args:
        response (playwright.async_api.Response): The response object.

    Returns:
        bool: True if the status is 4xx or 5xx, False otherwise.
    """
    return 400 <= response.status < 600

# Register the check for the *study* preset (if the preset dict exists)
if globals().get("PRESETS", {}).get("study") is not None:
    PRESETS["study"]["checks"].append(_qa_miss_check_4xx_5xx)
# === QA-MISS-20261226131033: 체크 종료 ===

