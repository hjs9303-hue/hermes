#!/usr/bin/env python3
"""N100 5분 정리 주기용 0토큰 무인 큐 자동 치유 진입점 (261225-P1-BIG-FILES-SSOT-2ND).

로직 본체(SSOT)는 zr_modules/self_heal_core.py 로 분할했다. 이 파일은 CLI·import 진입점만 유지한다.
  - 기존 호출 그대로: `auto_queue_self_heal.py [--once]` · `--help` · `--test-*` · `--byproduct-sync`
  - import 호환: PEP 562(__getattr__)로 self_heal_core 의 모든 이름을 그대로 노출한다.
  - 롤백: BIG_FILES_2ND_V1=0 → 백업 본체(auto_queue_self_heal.py.bak_261225_BIG2)를 그대로 실행한다.
"""
# SHIM: target=zr_modules.self_heal_core since=2026-12-25 ticket=261225-P1-BIG-FILES-SSOT-2ND review=2026-06-25
import importlib
import os
import runpy
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

_LEGACY_CANDIDATES = (
    _HERE / "auto_queue_self_heal.py.bak_261225_BIG2",
    _HERE / "_bak_archive" / "scripts_261225" / "auto_queue_self_heal.py.bak_261225_BIG2",
    _HERE.parent / "_bak_archive" / "scripts_261225" / "auto_queue_self_heal.py.bak_261225_BIG2",
    _HERE / "backups" / "261225-P1-BIG-FILES-SSOT-2ND" / "auto_queue_self_heal.py.orig",
    Path.home() / ".hermes" / "backups" / "261225-P1-BIG-FILES-SSOT-2ND" / "auto_queue_self_heal.py.orig",
)


def _legacy():
    return next((p for p in _LEGACY_CANDIDATES if p.exists()), None)


def _split_enabled():
    return os.environ.get("BIG_FILES_2ND_V1", "1").strip().lower() not in ("0", "false", "no", "off")


def _core():
    return importlib.import_module("zr_modules.self_heal_core")


def __getattr__(name):
    """PEP 562: auto_queue_self_heal.<이름> 조회를 zr_modules/self_heal_core.py 로 그대로 넘긴다."""
    try:
        return getattr(_core(), name)
    except AttributeError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None


def __dir__():
    try:
        return sorted(set(globals()) | set(dir(_core())))
    except Exception:
        return sorted(globals())


if __name__ == "__main__":
    _legacy_path = _legacy()
    if not _split_enabled() and _legacy_path is not None:
        runpy.run_path(str(_legacy_path), run_name="__main__")
    else:
        os.environ["BIG_FILES_2ND_ENTRY"] = "auto_queue_self_heal"
        _core()
