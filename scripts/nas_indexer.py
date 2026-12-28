#!/usr/bin/env python3
# SHIM: target=fast_nas_index:main, since=2026-12-25, review=2027-01-25
"""nas_indexer.py — compat_shim 래퍼(야간 전체 NAS 인덱스). 실제 구현: fast_nas_index.py

261225-P1-SCRIPT-CONSOL-2ND: 진입점만 남기고 구현 중계로 바꿈.
롤백: backups/consol77_2nd_261225/nas_indexer.py.orig 로 되돌리거나 COMPAT_SHIM_V1=0.
기존 동작 유지: --workers 4 --max-seconds 5400.
261228: 경보 기록은 compat_shim 경보 연결(ALARMED_SHIM_WIRE_V1)로 일원화 — 자체 v1.0 훅 제거.
"""
import sys
sys.path.insert(0, "/home/fred9303/.hermes/shared/lib")
from compat_shim import run_as
try:
    from zr_modules.zr_core import ensure_nas_mounted
    ensure_nas_mounted("/mnt/nas_10tb")
except Exception:
    pass
raise SystemExit(run_as("fast_nas_index:main", legacy=__file__, argv=["--workers", "4", "--max-seconds", "5400"]))
