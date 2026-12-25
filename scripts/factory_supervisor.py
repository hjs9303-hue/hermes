#!/usr/bin/env python3
"""협업 큐 감독관 진입점 (261225-P1-QA-SUPERVISOR-SPLIT).

로직 본체(SSOT)는 zr_modules/supervisor_core.py 로 분할했다. 이 파일은 진입점만 유지한다.
  - factory-supervisor.timer 가 매분 실행하는 명령 그대로 동작한다(단일 인스턴스 flock 포함).
  - import 호환: PEP 562(__getattr__)로 supervisor_core 의 이름을 그대로 노출한다(지연 import).
  - 롤백: QA_SUP_SPLIT_V1=0 → 백업 본체(factory_supervisor.py.bak_261225_QA_SPLIT)를 그대로 실행한다.
"""
# SHIM: target=zr_modules.supervisor_core since=2026-12-25 ticket=261225-P1-QA-SUPERVISOR-SPLIT review=2026-06-25
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

_LEGACY_CANDIDATES = (
    _HERE / "factory_supervisor.py.bak_261225_QA_SPLIT",
    _HERE / "_bak_archive" / "scripts_261225" / "factory_supervisor.py.bak_261225_QA_SPLIT",
    _HERE / "backups" / "261225-P1-QA-SUPERVISOR-SPLIT" / "factory_supervisor.py.orig",
)


def _legacy():
    return next((p for p in _LEGACY_CANDIDATES if p.exists()), None)


def _split_enabled():
    return os.environ.get("QA_SUP_SPLIT_V1", "1").strip().lower() not in ("0", "false", "no", "off")


def __getattr__(name):
    """PEP 562: factory_supervisor.<이름> 조회를 zr_modules/supervisor_core.py 로 넘긴다."""
    import importlib
    try:
        return getattr(importlib.import_module("zr_modules.supervisor_core"), name)
    except AttributeError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None


if __name__ == "__main__":
    _legacy_path = _legacy()
    if not _split_enabled() and _legacy_path is not None:
        import runpy
        runpy.run_path(str(_legacy_path), run_name="__main__")
    else:
        from zr_modules import supervisor_core as _core
        _core.main()
